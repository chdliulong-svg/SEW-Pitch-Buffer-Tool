# -*- coding: utf-8 -*-
"""
parquet_source.py —— 高频数据 (HF .parquet) 读取与按映射按需取列模块

设计要点：
1. 遵循 HF_获取说明.md：先读 schema 再按需取列，避免 1,184+ 列跨机组列名差异或全量加载爆内存。
2. 根据映射配置（如 X3.json）中的 hf_key_template / hf_key / hf_l / hf_h / hf_w32，
   仅读取「时间列 + 已映射变桨通道」（约 50 列），并将其映射为标准 Buffer 通道键名，
   直接复用 BufferDecoder 的全部解码、事件、三轴一致性与通讯质量分析流水线。
3. 未映射原始通道列表直接读取 Parquet RowGroup 元数据统计（毫秒级、零全表扫描）；
   查看缩略预览或绘制单个未映射通道时，按列单读（read_parquet_single_column）。
"""

import datetime as dt
import math
import os

import numpy as np

import buffer_map as BM

_TIME_CANDIDATES = ('time', 'Timestamp', 'TimeStamp', 'TIME', '时间')


def is_parquet_file(path):
    return str(path or '').lower().endswith('.parquet')


def _require_pyarrow():
    try:
        import pyarrow as pa
        import pyarrow.parquet as pq
        return pa, pq
    except ImportError as exc:
        raise RuntimeError(
            '当前 Python 环境未安装 pyarrow，无法解析 .parquet 高频文件（请执行 pip install pyarrow）'
        ) from exc


def _find_time_column(col_names):
    if not col_names:
        return None
    for cand in _TIME_CANDIDATES:
        if cand in col_names:
            return cand
    low_map = {str(c).lower(): c for c in col_names}
    for cand in ('time', 'timestamp', 'datetime'):
        if cand in low_map:
            return low_map[cand]
    return col_names[0]


def _arrow_col_to_float64(pa, col):
    """将 Arrow ChunkedArray / Array 转为 float64 numpy 数组，空值置 NaN。"""
    t = col.type
    if pa.types.is_floating(t):
        return col.to_numpy(zero_copy_only=False).astype(np.float64, copy=False)
    if pa.types.is_integer(t) or pa.types.is_boolean(t):
        if col.null_count == 0:
            return col.to_numpy(zero_copy_only=False).astype(np.float64, copy=False)
        return col.cast(pa.float64()).to_numpy(zero_copy_only=False).astype(np.float64, copy=False)
    # 字符串或混合类型兜底
    vals = col.to_pylist()
    out = np.full(len(vals), np.nan, dtype=np.float64)
    for i, v in enumerate(vals):
        if v is None:
            continue
        if isinstance(v, bool):
            out[i] = 1.0 if v else 0.0
        else:
            try:
                out[i] = float(v)
            except (TypeError, ValueError):
                pass
    return out


class _LazyTimeStrings:
    """按需格式化 datetime64[ms] 时间字符串，避免加载 18 万行高频文件时预分配大量 Python str。"""
    __slots__ = ('_dt64', '_valid')

    def __init__(self, dt64, valid):
        self._dt64 = dt64
        self._valid = valid

    def __len__(self):
        return int(len(self._dt64))

    def __bool__(self):
        return bool(len(self._dt64) > 0)

    def __getitem__(self, idx):
        if isinstance(idx, slice):
            r = range(*idx.indices(len(self._dt64)))
            return [self[i] for i in r]
        i = int(idx)
        if not self._valid[i]:
            return ''
        return str(self._dt64[i]).replace('T', ' ')

    def __iter__(self):
        for i in range(len(self._dt64)):
            yield self[i]


def _parse_time_column(pa, col, n_rows):
    """快速将 Parquet 时间列解析为 (rel_seconds: float64[n], time_strings: Sequence[str])。"""
    if col is None or n_rows <= 0:
        return np.arange(n_rows, dtype=np.float64), None

    t = col.type
    # 1) Arrow 原生 Timestamp 类型
    if pa.types.is_timestamp(t):
        try:
            ms_col = col.cast(pa.timestamp('ms'))
            dt64 = ms_col.to_numpy(zero_copy_only=False).astype('datetime64[ms]')
            valid = ~np.isnat(dt64)
            if np.any(valid):
                ms_i64 = dt64.view('int64')
                first_idx = int(np.argmax(valid))
                base_ms = int(ms_i64[first_idx])
                rel = np.where(valid, (ms_i64 - base_ms) / 1000.0, np.nan).astype(np.float64)
                _ffill_nan(rel)
                return rel, _LazyTimeStrings(dt64, valid)
        except Exception:
            pass

    # 2) 字符串时间戳（如 "2026-05-15 12:30:00.000"）
    if pa.types.is_string(t) or pa.types.is_large_string(t):
        raw_list = col.to_pylist()
        norm_list = []
        for x in raw_list:
            if not x:
                norm_list.append('')
            else:
                s = str(x).strip()
                if len(s) >= 19 and s[10] == '/':
                    s = s[:10] + ' ' + s[11:]
                norm_list.append(s)
        try:
            dt_in = [s if s else 'NaT' for s in norm_list]
            dt64 = np.array(dt_in, dtype='datetime64[ms]')
            valid = ~np.isnat(dt64)
            if np.any(valid):
                ms_i64 = dt64.view('int64')
                first_idx = int(np.argmax(valid))
                base_ms = int(ms_i64[first_idx])
                rel = np.where(valid, (ms_i64 - base_ms) / 1000.0, np.nan).astype(np.float64)
                _ffill_nan(rel)
                return rel, norm_list
        except Exception:
            # 兜底逐行解析常见格式
            rel = np.full(n_rows, np.nan, dtype=np.float64)
            base = None
            fmts = ('%Y-%m-%d %H:%M:%S.%f', '%Y-%m-%d %H:%M:%S', '%Y/%m/%d %H:%M:%S.%f')
            for i, s in enumerate(norm_list):
                if not s:
                    continue
                dto = None
                for fmt in fmts:
                    try:
                        dto = dt.datetime.strptime(s, fmt)
                        break
                    except ValueError:
                        continue
                if dto is not None:
                    sec = dto.timestamp()
                    if base is None:
                        base = sec
                    rel[i] = sec - base
            if np.any(np.isfinite(rel)):
                _ffill_nan(rel)
                return rel, norm_list

    # 3) 数值型时间戳（秒或毫秒）
    if pa.types.is_floating(t) or pa.types.is_integer(t):
        arr = _arrow_col_to_float64(pa, col)
        fin = np.isfinite(arr)
        if np.any(fin):
            first = float(arr[int(np.argmax(fin))])
            # 大于 1e11 视为毫秒时间戳
            scale = 0.001 if abs(first) > 1e11 else 1.0
            rel = (arr - first) * scale
            _ffill_nan(rel)
            return rel, None

    return np.arange(n_rows, dtype=np.float64), None


def _ffill_nan(arr):
    valid = np.isfinite(arr)
    if not np.any(valid):
        arr[:] = np.arange(len(arr), dtype=np.float64)
        return
    if np.all(valid):
        return
    first = int(np.argmax(valid))
    idx = np.where(valid, np.arange(len(arr), dtype=np.int64), 0)
    np.maximum.accumulate(idx, out=idx)
    if first > 0:
        idx[:first] = first
    arr[:] = arr[idx]


def _collect_hf_mapping(cfg, schema_set):
    """
    依据映射配置收集 (needed_parquet_cols, canonical_to_hf)。
    优先使用 hf_key_template / hf_key / hf_l / hf_h / hf_w32；
    若高频文件中已直接存在标准 Buffer 键名，同样兼容匹配。
    """
    needed = set()
    alias_map = {}  # canonical_buf_key -> parquet_col_name

    def _pick(buf_key, hf_key):
        if hf_key and hf_key in schema_set:
            needed.add(hf_key)
            alias_map[buf_key] = hf_key
        elif buf_key and buf_key in schema_set:
            needed.add(buf_key)
            alias_map[buf_key] = buf_key

    for axis in (1, 2, 3):
        ai = axis - 1
        axis_suffix = '' if axis == 1 else str(axis)
        for spec in cfg.get('axis_signals', []):
            tmpl = (spec.get('key_template') or '').strip()
            if not tmpl:
                continue
            try:
                buf_key = tmpl.format(axis=axis, ai=ai, axis_suffix=axis_suffix)
            except Exception:
                continue
            hf_tmpl = (spec.get('hf_key_template') or '').strip()
            hf_key = ''
            if hf_tmpl:
                try:
                    hf_key = hf_tmpl.format(axis=axis, ai=ai, axis_suffix=axis_suffix)
                except Exception:
                    hf_key = ''
            _pick(buf_key, hf_key)

        fw = (cfg.get('fault_word_channels') or {}).get(str(axis)) or (cfg.get('fault_word_channels') or {}).get(axis)
        if isinstance(fw, dict):
            _pick(fw.get('l') or '', fw.get('hf_l') or '')
            _pick(fw.get('h') or '', fw.get('hf_h') or '')
            w32_buf = fw.get('full_key') or fw.get('w32') or ('gDriverErrorWord%d' % axis)
            w32_hf = fw.get('hf_full_key') or fw.get('hf_w32') or ''
            _pick(w32_buf, w32_hf)

    for spec in cfg.get('global_signals', []):
        buf_key = (spec.get('key') or '').strip()
        if not buf_key:
            continue
        hf_key = (spec.get('hf_key') or '').strip()
        _pick(buf_key, hf_key)

    return needed, alias_map


def read_parquet_table(path, mapping_config=None, all_columns=False):
    """
    读取高频 .parquet 文件，返回与 read_sec_raw 兼容的 (columns, meta)。
    默认按需只读「时间列 + 映射变桨列」，大幅降低内存与加载耗时。
    """
    pa, pq = _require_pyarrow()
    pf = pq.ParquetFile(path)
    schema_names = list(pf.schema_arrow.names)
    schema_set = set(schema_names)
    n_rows = int(pf.metadata.num_rows) if pf.metadata else 0
    if n_rows <= 0:
        raise ValueError('高频 Parquet 文件无数据行: %s' % os.path.basename(path))

    time_col = _find_time_column(schema_names)
    cfg = BM.load_mapping_config(mapping_config)
    needed_hf, alias_map = _collect_hf_mapping(cfg, schema_set)

    if all_columns:
        read_cols = schema_names
    else:
        read_set = set(needed_hf)
        if time_col:
            read_set.add(time_col)
        read_cols = [c for c in schema_names if c in read_set]

    table = pf.read(columns=read_cols)

    # 时间轴
    t_col_arr = table.column(time_col) if (time_col and time_col in table.column_names) else None
    t_rel, time_strs = _parse_time_column(pa, t_col_arr, n_rows)

    # 数据列
    columns = {}
    if all_columns:
        for cname in table.column_names:
            if cname == time_col:
                continue
            columns[cname] = _arrow_col_to_float64(pa, table.column(cname))
    else:
        cache_arr = {}
        for src_col in needed_hf:
            if src_col in table.column_names:
                cache_arr[src_col] = _arrow_col_to_float64(pa, table.column(src_col))
        for buf_key, src_col in alias_map.items():
            if src_col in cache_arr:
                columns[buf_key] = cache_arr[src_col]

    n_data_cols = max(len(schema_names) - (1 if time_col else 0), 0)
    meta = {
        'path': os.path.basename(path),
        'size': os.path.getsize(path),
        'header': 'HF Parquet (%d 列, %d 行, 已映射 %d 通道)' % (n_data_cols, n_rows, len(alias_map)),
        'trigger': '',
        'error_point': None,
        'total_lines': n_rows,
        'row_bytes': 0,
        'n_channels': n_data_cols,
        'data_offset': 0,
        'codes': {},
        'source': 'parquet',
        'time_column': time_col,
        'hf_mapped_columns': sorted(needed_hf),
        'hf_channel_map': dict(alias_map),
        'all_parquet_columns': schema_names,
        '_prebuilt_t': t_rel,
        '_prebuilt_time_strings': time_strs,
    }
    return columns, meta


def read_parquet_single_column(path, col_name):
    """按列名快速单列读取 Parquet 数值列为 float64 数组。"""
    pa, pq = _require_pyarrow()
    pf = pq.ParquetFile(path)
    if col_name not in pf.schema_arrow.names:
        return None
    tbl = pf.read(columns=[col_name])
    return _arrow_col_to_float64(pa, tbl.column(0))


def list_parquet_unmapped(path, mapped_parquet_cols=None, time_column=None):
    """
    利用 Parquet 元数据统计极速列出未映射的数值通道（无需全表读盘）。
    返回与 /api/unmapped/{sid} 兼容的列表。
    """
    pa, pq = _require_pyarrow()
    pf = pq.ParquetFile(path)
    schema = pf.schema_arrow
    names = list(schema.names)
    meta_pq = pf.metadata
    n_rows = int(meta_pq.num_rows) if meta_pq else 0
    n_rgs = int(meta_pq.num_row_groups) if meta_pq else 0

    skip = set(mapped_parquet_cols or ())
    tcol = time_column or _find_time_column(names)
    if tcol:
        skip.add(tcol)

    out = []
    for idx, name in enumerate(names):
        if name in skip:
            continue
        ftype = schema.field(idx).type
        if not (pa.types.is_floating(ftype) or pa.types.is_integer(ftype) or pa.types.is_boolean(ftype)):
            continue
        v_min = None
        v_max = None
        has_stats = False
        for rg_i in range(n_rgs):
            col_meta = meta_pq.row_group(rg_i).column(idx)
            if col_meta.is_stats_set and col_meta.statistics is not None:
                st = col_meta.statistics
                if st.has_min_max:
                    try:
                        cmin = float(st.min)
                        cmax = float(st.max)
                        if math.isfinite(cmin) and math.isfinite(cmax):
                            has_stats = True
                            v_min = cmin if v_min is None else min(v_min, cmin)
                            v_max = cmax if v_max is None else max(v_max, cmax)
                    except (TypeError, ValueError):
                        pass
        if has_stats and v_min is not None and v_max is not None:
            changed = bool((v_max - v_min) > 1e-12)
        else:
            changed = True
        out.append({
            'name': name,
            'key': '__raw__:' + name,
            'changed': changed,
            'min': v_min,
            'max': v_max,
            'mean': None,
            'nTotal': n_rows,
        })
    out.sort(key=lambda x: (not x['changed'], x['name'].lower()))
    return out


def iter_parquet_csv_chunks(path, batch_size=512):
    """流式分批导出 Parquet 全量宽表为 CSV 文本块，避免高列数文件占用过大内存。"""
    _pa, pq = _require_pyarrow()
    pf = pq.ParquetFile(path)
    names = list(pf.schema_arrow.names)

    def _csv_cell(txt):
        s = '' if txt is None else str(txt)
        if any(ch in s for ch in (',', '"', '\n', '\r')):
            return '"' + s.replace('"', '""') + '"'
        return s

    yield '\ufeff' + ','.join(_csv_cell(c) for c in names) + '\n'
    isfinite = math.isfinite
    for batch in pf.iter_batches(batch_size=batch_size):
        cols = []
        for idx in range(batch.num_columns):
            arr = batch.column(idx).to_pylist()
            formatted = []
            for v in arr:
                if v is None:
                    formatted.append('')
                elif isinstance(v, float):
                    formatted.append('%.6g' % v if isfinite(v) else '')
                else:
                    formatted.append(_csv_cell(v))
            cols.append(formatted)
        if cols:
            yield '\n'.join(','.join(row) for row in zip(*cols)) + '\n'
