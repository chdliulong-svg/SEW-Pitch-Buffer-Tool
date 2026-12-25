# -*- coding: utf-8 -*-
"""
buffer_decoder.py —— Buffer(.sec) 变桨信号解码引擎

职责
====
1. 读 .sec 文件（复用 sec_reader 的二进制解析）
2. 按 buffer_map 识别变桨相关通道
3. 区分三类数据流：
     ① 主控已解析的物理量 → 直接取值
     ② 原始状态字/控制字   → 按协议位定义拆位
     ③ 故障字 _L/_H        → 组合 32 位 + 2.5 代循环解码
4. 输出按轴(1/2/3)组织的信号集合，供 GUI 绘图
"""

import os
import sys
import numpy as np

# 允许作为包或独立脚本运行
_HERE = os.path.dirname(os.path.abspath(__file__))
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)

import buffer_map as BM
import vendor_faults as VF
import paths

try:
    from sec_reader import read_sec, MAP as _MAP
except ImportError:
    # 兜底：本模块自带完整解析逻辑，不依赖外部 sec_reader
    read_sec = None


# ============================================================
# .sec 文件读取（自带实现，避免外部依赖）
# ============================================================
# decode.txt 路径由 paths 统一解析（环境变量 → 项目 resources → 旧安装目录）
# 注意：此处不做模块级求值，避免导入时就固定路径；
# 实际路径在 load_substitution_map() 调用时解析。

_STRUCT_NBY = {1: 1, 2: 2, 4: 4, 8: 8}
_SUB_MAP_CACHE = {}


def load_substitution_map(path=None):
    """加载单字节替换表（decode.txt，128 项置换），按 (path, mtime) 缓存。"""
    p = path or paths.decode_txt_path()
    if not os.path.exists(p):
        raise FileNotFoundError(
            '找不到 decode.txt: %s\n'
            '请用环境变量 SEC_MAP 指定，或放到 %s'
            % (p, os.path.join(paths.RESOURCES_DIR, 'decode.txt')))
    ap = os.path.abspath(p)
    mtime = os.path.getmtime(ap)
    cached = _SUB_MAP_CACHE.get(ap)
    if cached is not None and cached[0] == mtime:
        return cached[1]
    with open(ap, 'r', encoding='utf-8') as f:
        tbl = [int(x) for x in f.read().strip().split(',')]
    if len(tbl) != 128:
        raise ValueError('decode.txt 应为 128 项，实际 %d' % len(tbl))
    _SUB_MAP_CACHE[ap] = (mtime, tbl)
    return tbl


def read_sec_raw(path, map_path=None):
    """
    读取 .sec 文件。
    返回 (columns, meta)
        columns: {通道名: np.ndarray}
        meta:    dict(文件头/触发信息/行数/行宽...)
    """
    table = load_substitution_map(map_path)
    with open(path, 'rb') as f:
        raw = f.read()

    # ---- 解密前三行（兼容 \r\n 与 \n）----
    lines, pos = [], 0
    for line_no in range(3):
        end = raw.find(b'\n', pos)
        if end < 0:
            raise ValueError('.sec 文件头不完整（缺少第 %d 行分隔符）' % (line_no + 1))
        seg = raw[pos:end - 1] if (end > pos and raw[end - 1] == 13) else raw[pos:end]
        try:
            lines.append(''.join(chr(table[b]) for b in seg))
        except IndexError as exc:
            raise ValueError('.sec 文件头包含非法字节，可能文件已损坏或解密表不匹配') from exc
        pos = end + 1

    meta_line, trig_line, chan_line = lines

    # ---- 通道表 ----
    layout, off = [], 0
    for ch in chan_line.split(','):
        if not ch:
            continue
        name, code = ch.rsplit('|', 1)
        nbytes = int(code.split('_')[2])
        layout.append((name, code, nbytes, off))
        off += nbytes
    row_bytes = off

    body = memoryview(raw)[pos:]
    if len(body) % row_bytes:
        raise ValueError('数据区 %d 字节不能被行宽 %d 整除'
                         % (len(body), row_bytes))
    n_rows = len(body) // row_bytes
    arr = np.frombuffer(body, dtype=np.uint8).reshape(n_rows, row_bytes)

    # 类型判定规则（实测）：
    #   宽度 1  -> uint8
    #   宽度 2  -> uint16
    #   宽度 4  -> 1_8_4 为 float32；1_4_4 / 1_7_4 / 1_19_4 为 uint32
    #   宽度 8  -> float64
    INT32_CODES = {'1_4_4', '1_7_4', '1_19_4'}
    INT16_CODES = {'1_3_2', '1_6_2', '1_5_1', '1_1_1'}
    FLOAT32_CODES = {'1_8_4'}

    channels = {}
    codes = {}
    seen = {}
    for name, code, nbytes, o in layout:
        col = arr[:, o:o + nbytes]
        if nbytes == 1:
            v = col[:, 0].astype(np.float64)
        elif nbytes == 2:
            if code in INT16_CODES or code not in FLOAT32_CODES:
                v = np.frombuffer(col.tobytes(), dtype='<u2').astype(np.float64)
            else:
                v = np.frombuffer(col.tobytes(), dtype='<f4').astype(np.float64)
        elif nbytes == 4:
            if code in INT32_CODES:
                v = np.frombuffer(col.tobytes(), dtype='<u4').astype(np.float64)
            else:
                # 1_8_4 及其它 4 字节类型一律按 float32
                v = np.frombuffer(col.tobytes(), dtype='<f4').astype(np.float64)
        else:
            v = np.frombuffer(col.tobytes(), dtype='<f8').astype(np.float64)

        if name in seen:
            seen[name] += 1
            key = '%s#%d' % (name, seen[name])
        else:
            seen[name] = 0
            key = name
        channels[key] = v
        codes[key] = code

    columns = channels
    meta_codes = codes

    ep = None
    if 'ErrorPoint:' in trig_line:
        try:
            ep = int(trig_line.split('ErrorPoint:')[1].split(',')[0])
        except Exception:
            ep = None

    meta = {
        'path': os.path.basename(path),
        'size': len(raw),
        'header': meta_line,
        'trigger': trig_line,
        'error_point': ep,
        'total_lines': n_rows,
        'row_bytes': row_bytes,
        'n_channels': len(layout),
        'data_offset': pos,
        'codes': meta_codes,
    }
    return columns, meta


def read_raw_table(path, map_path=None, mapping_config=None, all_columns=False):
    """
    统一的「原始宽表」读取入口：
      .sec      → read_sec_raw（解密 + 二进制解析）
      *.csv     → csv_source.read_buffer_csv（主控 buffer 解密宽表）
      *.parquet → parquet_source.read_parquet_table（高频 HF Parquet）
    返回结构一致：(columns, meta)
    """
    import csv_source
    import parquet_source
    if parquet_source.is_parquet_file(path):
        return parquet_source.read_parquet_table(
            path, mapping_config=mapping_config, all_columns=all_columns)
    if csv_source.is_buffer_csv(path):
        return csv_source.read_buffer_csv(path)
    return read_sec_raw(path, map_path)


def resolve_trigger_index(meta, n_rows):
    """
    将 meta['error_point'] 解析为真实有效的触发行索引（0-based）。

    .sec 文件会在 ErrorPoint 索引位置写入一行全零占位分隔行，
    其上一行（ep - 1）才是触发前的最后一拍故障触发数据；若命中占位行则回退到前一行有效数据。
    """
    if not n_rows or not isinstance(meta, dict):
        return None
    ep = meta.get('error_point')
    if ep is None:
        return None
    try:
        ti = int(ep)
    except (TypeError, ValueError):
        return None
    ti = min(max(ti, 0), n_rows - 1)
    ph = set(meta.get('placeholder_rows') or ())
    if ti in ph:
        ti = max(0, ti - 1)
        while ti > 0 and ti in ph:
            ti -= 1
    return ti


# ============================================================
# 信号容器
# ============================================================
class Sig(object):
    __slots__ = ('key', 'label', 'unit', 'group', 'source',
                 't', 'v', 'meta')

    def __init__(self, key, label, unit, group, source, meta=None):
        self.key = key
        self.label = label
        self.unit = unit
        self.group = group
        self.source = source
        self.meta = meta or {}
        self.t = None
        self.v = None

    def arrays(self):
        return self.t, self.v

    def __len__(self):
        return 0 if self.v is None else len(self.v)


class BufferResult(object):
    """解码结果"""

    def __init__(self):
        self.axes = {1: {}, 2: {}, 3: {}, 0: {}}
        self.meta = {}
        self.t = None            # 时间轴（相对秒）
        self.time_strings = None
        self.warnings = []
        self.catalog = []
        self.frame_index = None  # 时间戳索引（秒）
        self.events = []         # 关键事件（故障位跳变等）
        self.mode_segments = {}  # 各轴运行模式区间（供图形时间线色带绘制）
        self.checks = []         # 三轴一致性检查（变桨版本号、机型代号等）
        self.check_summary = []  # 各检查项汇总（含一致时的具体取值）
        self.comm_quality = None # 三轴通讯质量自动分析结果

    def add(self, axis, sig):
        self.axes.setdefault(axis, {})[sig.key] = sig

    def get(self, axis, key):
        return self.axes.get(axis, {}).get(key)

    def all_sigs(self, axis):
        return self.axes.get(axis, {})


# ============================================================
# 解码器
# ============================================================
class BufferDecoder(object):

    def __init__(self, map_path=None, mapping_config=None):
        self.map_path = map_path
        self.mapping_config = mapping_config

    # ---------- 时间轴 ----------
    def _build_time(self, columns, n_rows):
        """由 Year/Month/Day/Hour/Minute/Second/Millisecond 构造相对秒"""
        need = ['Year', 'Month', 'Day', 'Hour', 'Minute', 'Second',
                'Millisecond']
        for k in need:
            if k not in columns:
                return np.arange(n_rows, dtype=np.float64), None
        y = columns['Year']
        mo = columns['Month']
        d = columns['Day']
        hh = columns['Hour']
        mi = columns['Minute']
        ss = columns['Second']
        ms = columns['Millisecond']

        import datetime as dt
        base = None
        t = np.full(n_rows, np.nan, dtype=np.float64)
        strs = []
        for i in range(n_rows):
            if int(y[i]) == 0:
                strs.append('')
                continue
            try:
                dto = dt.datetime(int(y[i]), int(mo[i]), int(d[i]),
                                  int(hh[i]), int(mi[i]), int(ss[i]))
            except Exception:
                strs.append('')
                continue
            sec = dto.timestamp() + int(ms[i]) / 1000.0
            if base is None:
                base = sec
            t[i] = sec - base
            strs.append('%04d-%02d-%02d %02d:%02d:%02d.%03d'
                        % (int(y[i]), int(mo[i]), int(d[i]), int(hh[i]),
                           int(mi[i]), int(ss[i]), int(ms[i])))
        # 全零占位行用前一个有效值填补，保证绘图连续
        valid = ~np.isnan(t)
        if valid.any():
            idx = np.arange(n_rows)
            # 用最近有效值前向填充
            first = np.argmax(valid)
            t[:first] = t[first]
            for i in range(first + 1, n_rows):
                if np.isnan(t[i]):
                    t[i] = t[i - 1]
        else:
            t = np.arange(n_rows, dtype=np.float64)
        return t, strs

    # ---------- 占位行遮罩 ----------
    def _placeholder_mask(self, columns, n_rows):
        """
        识别全零占位行（Year==0 且各时间字段为 0）。

        buffer 在 ErrorPoint 行会写入一行全零占位（实测 idx=1541），
        该行所有通道都是 0。若直接参与绘图/统计，会导致：
          - 曲线垂直跳落到 0
          - min/mean 被拉偏
          - CSV 出现脏行
        时间轴此前已做前向填充，这里把数值一并置 NaN，保持"有行但无值"。
        """
        for k in ('Year', 'Month', 'Day'):
            if k not in columns:
                return np.zeros(n_rows, dtype=bool)
        bad = ((columns['Year'] == 0)
               & (columns['Month'] == 0)
               & (columns['Day'] == 0))
        return bad

    # ---------- 主流程 ----------
    def decode(self, path, map_path=None, mapping_config=None, vendor=None):
        cfg_arg = mapping_config if mapping_config is not None else self.mapping_config
        cfg = BM.load_mapping_config(cfg_arg)
        columns, meta = read_raw_table(path, map_path or self.map_path, mapping_config=cfg)
        names = list(columns.keys())
        n_rows = meta['total_lines']
        meta['mapping_config'] = cfg.get('name', 'X3')

        res = BufferResult()
        res.meta = meta
        res.time_strings = None

        prebuilt_t = meta.pop('_prebuilt_t', None)
        prebuilt_strs = meta.pop('_prebuilt_time_strings', None)
        if prebuilt_t is not None:
            t, strs = prebuilt_t, prebuilt_strs
        else:
            t, strs = self._build_time(columns, n_rows)
        res.t = t
        res.time_strings = strs
        res.frame_index = t

        catalog = BM.build_catalog(names, cfg)
        res.catalog = catalog

        def getcol(k):
            return columns.get(k)

        # 全零占位行：数值置为 NaN（时间轴已前向填充，行结构保持不变）
        ph_mask = self._placeholder_mask(columns, n_rows)
        n_placeholder = int(ph_mask.sum())
        if n_placeholder:
            res.warnings.append(
                '检测到 %d 个全零占位行（索引 %s），其数值已置为无效(NaN)'
                % (n_placeholder,
                   ','.join(str(int(i)) for i in np.flatnonzero(ph_mask)[:10])))
        meta['placeholder_rows'] = [int(i) for i in np.flatnonzero(ph_mask)]
        meta['n_placeholder'] = n_placeholder

        def numerize(col):
            """转 float64，占位行置 NaN"""
            v = np.asarray(col).astype(np.float64).copy()
            if n_placeholder:
                v[ph_mask] = np.nan
            return v

        def _mask_ph(arr):
            """将全零占位行索引处的派生/拆位信号同样置为 NaN，避免假 0 尖峰"""
            if n_placeholder:
                out = np.asarray(arr, dtype=np.float64).copy()
                out[ph_mask] = np.nan
                return out
            return arr

        # ---- 第一类：主控已解析的模拟量 ----
        for item in catalog:
            if item['source'] != 'parsed':
                continue
            key = item['key']
            col = getcol(key)
            if col is None:
                continue
            v = numerize(col)
            if meta.get('source') == 'parquet' and 'hf_scale' in item:
                scale = item.get('hf_scale', 1.0)
            else:
                scale = item.get('scale', 1.0)
            if scale and scale != 1.0:
                v = v * scale
            sig = Sig(key, item['label'], item['unit'],
                      item['group'], 'parsed')
            if item.get('note'):
                sig.meta['note'] = item['note']
            sig.t = t
            sig.v = v
            res.add(item['axis'], sig)

        # ---- 第二类：协议状态字/控制字 拆位 ----
        for item in catalog:
            if item['source'] != 'proto':
                continue
            key = item['key']
            tbl_name = item.get('bit_table')
            col = getcol(key)
            if col is None or not tbl_name:
                continue
            with np.errstate(invalid='ignore'):
                v = col.astype(np.int64) & 0xFFFF

            # 整字全零：本机型程序版本可能没写这个通道（如 F325b2 的 guPit_StatWord[0/1/2]）
            if tbl_name == 'STATWORD_BITS' and not np.any(np.nan_to_num(v) != 0):
                res.warnings.append(
                    '轴%d 状态字 %s 整字全为 0（本机型程序版本未写入该通道），'
                    '运行模式/心跳无法判定；若另有 gPitch_StatWord 有数据，'
                    '说明本机型把运行状态字放在该通道' % (item['axis'], key))

            # 原始整字
            sig = Sig(key + '_raw', item['label'] + '(原始)',
                      '', item['group'], 'parsed')
            sig.t = t
            sig.v = _mask_ph(v.astype(np.float64))
            res.add(item['axis'], sig)

            # 逐位
            tbl = BM.BIT_TABLES.get(tbl_name, {})
            for bit in sorted(tbl):
                sym, desc = tbl[bit]
                if sym == 'Reserved':
                    continue
                bits = (v >> bit) & 1
                bkey = '%s.bit%d_%s' % (key, bit, sym)
                bsig = Sig(bkey, 'bit%d %s' % (bit, desc), '',
                           item['group'], 'proto',
                           {'bit': bit, 'parent': key})
                bsig.t = t
                bsig.v = _mask_ph(bits.astype(np.float64))
                res.add(item['axis'], bsig)

            # Manufacture 编码
            if tbl_name == 'STATUS3_BITS':
                manu = (v >> 13) & 0x7
                msig = Sig(key + '_manufacture', '供应商代号', '',
                           'device', 'derived')
                msig.t = t
                msig.v = _mask_ph(manu.astype(np.float64))
                msig.meta['enum_map'] = dict(BM.ENUM_TABLES.get('STATUS3_MANUFACTURE', BM.MANUFACTURE_ENUM))
                res.add(item['axis'], msig)

        # ---- 第三类：故障字组合 + 2.5 代循环解码 ----
        for item in catalog:
            if item['source'] != 'derived':
                continue
            if item['group'] != 'fault':
                continue
            axis = item['axis']
            lch = item.get('l')
            hch = item.get('h')
            lv = getcol(lch)
            hv = getcol(hch)
            fch = (item.get('full_key') or item.get('w32')
                   or ('gDriverErrorWord%d' % axis))
            fv = getcol(fch)

            # 优先用 _L/_H 两半组合；但部分机型的 _L/_H 通道恒为 0（程序版本未写入），
            # 而 32 位整字有数据 —— 此时以整字为准，否则会把整段记录误判成「无故障位帧」。
            use_lh = lv is not None and hv is not None
            if use_lh:
                lh_zero = (not np.any(np.nan_to_num(lv) != 0)
                           and not np.any(np.nan_to_num(hv) != 0))
                if lh_zero and fv is not None and np.any(np.nan_to_num(fv) != 0):
                    use_lh = False

            with np.errstate(invalid='ignore'):
                if use_lh:
                    # 组合 32 位：高16 = _H，低16 = _L
                    w32 = ((hv.astype(np.int64) & 0xFFFF) << 16 |
                           (lv.astype(np.int64) & 0xFFFF)) & 0xFFFFFFFF
                else:
                    if fv is None:
                        continue
                    w32 = fv.astype(np.int64) & 0xFFFFFFFF
            words = [int(x) for x in w32]

            # ---- (1) 供应商识别（支持全局或分轴 dict 指定，或按 Manufacture 0/1/2/3/4 自动识别）----
            manu_names = BM.ENUM_TABLES.get('STATUS3_MANUFACTURE', BM.MANUFACTURE_ENUM)
            manu_val = None
            msig = res.axes.get(axis, {}).get('gPitch%dStatus3_manufacture' % axis)
            if msig is not None and msig.v is not None:
                valid_m = msig.v[np.isfinite(msig.v)]
                if len(valid_m):
                    manu_val = int(round(float(np.median(valid_m))))
            ax_override = (
                (vendor.get(axis) or vendor.get(str(axis)))
                if isinstance(vendor, dict) else vendor
            )
            if ax_override and ax_override in VF.VENDOR_FAULT_SPECS:
                ax_vendor = ax_override
                vspec = VF.VENDOR_FAULT_SPECS[ax_vendor]
                vendor_display = vspec['name']
            else:
                ax_override = ''
                ax_vendor = {
                    0: 'sepe25',
                    1: 'sungrow',
                    2: 'ssb',
                    3: 'gnxk',
                    4: 'dqfd',
                }.get(manu_val, 'sepe25')
                vspec = VF.VENDOR_FAULT_SPECS[ax_vendor]
                vendor_display = manu_names.get(manu_val, vspec['name']) if manu_val is not None else vspec['name']

            # ---- (1b) 原始 32 位字（分轴保存，便于绘图）----
            sig = Sig('%s_raw' % item['key'], '驱动器故障字(%s,32位原始)' % vspec['name'],
                      '', 'fault', 'derived')
            sig.t = t
            sig.v = _mask_ph(w32.astype(np.float64))
            res.add(axis, sig)

            # ---- (2) 故障字循环解码与段覆盖情况 ----
            series = VF.decode_pfu_series(words, min_miss=2, vendor=ax_vendor)

            # 记录本轴的段覆盖情况，供界面区分「无数据」与「无故障」
            fm = vspec.get('frame_mode', 'l30')
            has_l = 'L' in series['seen_frame_types']
            has_h = ('H' in series['seen_frame_types']) if fm == 'ssb' else has_l
            seg_cover = {
                'L': has_l,
                'H': has_h,
                'Num': 'Num' in series['seen_frame_types'],
            }
            res.meta.setdefault('pfu_coverage', {})[axis] = {
                'vendor': vendor_display,
                'vendorKey': ax_vendor,
                'overrideVendor': ax_override,
                'pending': bool(vspec.get('pending')),
                'seen': sorted(series['seen_frame_types']),
                'hasL': seg_cover['L'],
                'hasH': seg_cover['H'],
                'hasNum': seg_cover['Num'],
            }
            if not seg_cover['L']:
                res.warnings.append(
                    '轴%d 记录期内未出现故障位帧(Bit31=1,Bit30=0)，相关信号恒为0属无数据' % axis)

            # ---- (3) 全量故障位信号（含未发生过的，便于对照）----
            valid_map = vspec['valid']
            all_map = vspec['all']
            for bit in sorted(valid_map):
                code, desc, level = valid_map[bit]
                arr = np.zeros(n_rows, dtype=np.float64)
                for (s_i, e_i) in series['fault_state'].get(bit, []):
                    arr[s_i:e_i + 1] = 1.0
                observed = bool(series['bit_observed'].get(bit))
                bsig = Sig('%s_bit%02d_%s' % (item['key'], bit, code),
                           ('%s %s' % (code, desc)).strip(), '', 'fault', 'derived',
                           {'bit': bit, 'code': code, 'level': level,
                            'segment': 'H' if (fm == 'ssb' and bit >= 30) or (fm == 'l16h14' and bit >= 16) else 'L',
                            'observed': observed})
                bsig.t = t
                bsig.v = _mask_ph(arr)
                res.add(axis, bsig)

            # ---- (4) 故障事件（按出现区间首帧记录）----
            for bit, spans in sorted(series['fault_state'].items()):
                code, desc, level = all_map.get(
                    bit, ('?', '未定义', 'reserved'))
                sig_key = ('%s_bit%02d_%s' % (item['key'], bit, code)
                           if bit in valid_map else '%s_raw' % item['key'])
                for (s_i, e_i) in spans:
                    res.events.append(dict(
                        axis=axis, kind='fault', code=code,
                        signal=sig_key, desc=desc,
                        t=float(t[s_i]), idx=int(s_i),
                        end_idx=int(e_i), end_t=float(t[e_i]),
                        level=level,
                        text=strs[s_i] if strs else ''))

            # ---- (5) 数值帧：备电容量 / 轴柜湿度（分开两条）----
            if series['batt_cap']:
                cap = np.full(n_rows, np.nan)
                for i, v in series['batt_cap']:
                    cap[i] = v
                csig = Sig('%s_battCap' % item['key'],
                           '备电容量(故障字数值帧)', '%', 'fault', 'derived')
                csig.t = t
                csig.v = cap
                res.add(axis, csig)

            if series['cabinet_hum']:
                hum = np.full(n_rows, np.nan)
                for i, v in series['cabinet_hum']:
                    hum[i] = v
                hsig = Sig('%s_cabinetHum' % item['key'],
                           '轴柜湿度(故障字数值帧)', '%', 'fault', 'derived')
                hsig.t = t
                hsig.v = hum
                res.add(axis, hsig)

            # ---- (6) 停机级故障计数（0/1/2…）----
            trip_cnt = np.zeros(n_rows, dtype=np.float64)
            for bit, spans in series['fault_state'].items():
                _, _, level = all_map.get(bit, ('?', '?', 'reserved'))
                if level != 'trip':
                    continue
                for (s_i, e_i) in spans:
                    trip_cnt[s_i:e_i + 1] += 1
            max_trip = int(np.nanmax(trip_cnt)) if len(trip_cnt) else 0
            tsig = Sig('%s_tripCount' % item['key'],
                       '生效停机级故障数', '个', 'fault', 'derived',
                       {'tripMax': max_trip})
            tsig.t = t
            tsig.v = _mask_ph(trip_cnt)
            res.add(axis, tsig)

        # ---- 事件：所有状态量与控制量跳变（跳过占位行，屏蔽心跳位） ----
        valid_rows = np.flatnonzero(~ph_mask)

        # 1) Pitch_StatWord 模式与非心跳状态位跳变
        # 状态字里仅屏蔽 bit7(Heartbeat) 心跳翻转，保留其余全部位变化
        STATWORD_MASK = 0xFFFF & ~(1 << 7)

        def _statword_mode(w):
            for b, nm in BM.STATWORD_MODE_BITS:
                if (w >> b) & 1:
                    return nm
            return '未知'

        mode_bit_set = {b for b, _ in BM.STATWORD_MODE_BITS}

        def _collect_word_diff(tbl, bits_iter, pw, cw, t_cur, rise_t):
            """解析字跳变位，更新置位时刻并返回 (描述列表, 变化位列表, 方向标签)"""
            diff = pw ^ cw
            parts = []
            changed_bits = []
            dirs = set()
            for b in bits_iter:
                if not ((diff >> b) & 1):
                    continue
                sym, bdesc = tbl[b]
                ov = (pw >> b) & 1
                nv = (cw >> b) & 1
                dirs.add(nv)
                dur = None
                from_s = False
                if nv == 1:
                    rise_t[b] = (t_cur, False)
                elif b in rise_t:
                    t0, from_s = rise_t.pop(b)
                    dur = max(0.0, t_cur - t0)
                parts.append(BM.describe_bit_transition(
                    sym, bdesc, ov, nv, bit_idx=b,
                    duration=dur, dur_from_start=from_s))
                changed_bits.append((b, sym))
            edge = 'rise' if dirs == {1} else ('fall' if dirs == {0} else ('mixed' if dirs else ''))
            return parts, changed_bits, edge

        for axis in (1, 2, 3):
            ch = BM.STATWORD_CHANNEL.get(axis)
            col = getcol(ch) if ch else None
            if col is None or len(valid_rows) < 1:
                continue
            with np.errstate(invalid='ignore'):
                v = col.astype(np.int64) & 0xFFFF
            vm = v & STATWORD_MASK
            prev_i = int(valid_rows[0])
            init_w = int(vm[prev_i])
            init_t = float(t[prev_i])
            cur_mode = _statword_mode(init_w)
            seg_start = init_t
            mode_segs = []
            sw_all_bits = sorted(
                b for b, (sym, bdesc) in BM.STATWORD_BITS.items()
                if b != 7 and sym != 'Reserved' and bdesc != '预留'
            )
            rise_t = {b: (init_t, True) for b in sw_all_bits if (init_w >> b) & 1}
            for idx_pos in valid_rows[1:]:
                i = int(idx_pos)
                prev_w = int(vm[prev_i])
                cur_w = int(vm[i])
                if cur_w != prev_w:
                    t_cur = float(t[i])
                    pm, cm = _statword_mode(prev_w), _statword_mode(cur_w)
                    if pm != cm:
                        mode_segs.append({
                            's': seg_start,
                            'e': t_cur,
                            'mode': cur_mode,
                            'signal': ch + '_raw',
                        })
                        seg_start = t_cur
                        cur_mode = cm
                    # 先为被跳过的模式位也维护置位时刻，确保后续 1→0 时长准确
                    if pm != cm:
                        for b in mode_bit_set:
                            if ((prev_w ^ cur_w) >> b) & 1:
                                if (cur_w >> b) & 1:
                                    rise_t[b] = (t_cur, False)
                                else:
                                    rise_t.pop(b, None)
                    skip_bits = (mode_bit_set | {7}) if pm != cm else {7}
                    check_bits = [b for b in sw_all_bits if b not in skip_bits]
                    extra, changed_bits, edge = _collect_word_diff(
                        BM.STATWORD_BITS, check_bits, prev_w, cur_w, t_cur, rise_t)
                    non_rsv = [(b, s) for b, s in changed_bits if s != 'Reserved']
                    if pm != cm:
                        dtxt = '%s → %s  (0x%04X→0x%04X)' % (pm, cm, prev_w, cur_w)
                        if extra:
                            dtxt += ' [' + '；'.join(extra) + ']'
                        ekind = 'mode'
                        ev_edge = 'mode'
                        ev_sig = ch + '_raw'
                        ev_sigs = None
                    else:
                        if not extra:
                            prev_i = i
                            continue
                        dtxt = '；'.join(extra) + ('  (0x%04X→0x%04X)' % (prev_w, cur_w))
                        ekind = 'state'
                        ev_edge = edge
                        if len(non_rsv) == 1:
                            ev_sig = '%s.bit%d_%s' % (ch, non_rsv[0][0], non_rsv[0][1])
                            ev_sigs = None
                        elif len(non_rsv) > 1:
                            ev_sig = '%s.bit%d_%s' % (ch, non_rsv[0][0], non_rsv[0][1])
                            ev_sigs = [{'axis': axis, 'key': '%s.bit%d_%s' % (ch, b, sym)} for b, sym in non_rsv]
                        else:
                            ev_sig = ch + '_raw'
                            ev_sigs = None
                    ev_obj = dict(
                        axis=axis, kind=ekind,
                        code='Pitch_StatWord',
                        signal=ev_sig,
                        edge=ev_edge,
                        desc=dtxt,
                        t=t_cur, idx=i,
                        text=strs[i] if strs else '')
                    if ev_sigs:
                        ev_obj['signals'] = ev_sigs
                    res.events.append(ev_obj)
                prev_i = i
            end_t = float(t[int(valid_rows[-1])])
            mode_segs.append({
                's': seg_start,
                'e': end_t,
                'mode': cur_mode,
                'signal': ch + '_raw',
            })
            res.mode_segments[axis] = mode_segs

        # 2) PitchStatus2 / PitchStatus3 / ControlWord 1/2/3 全部非心跳位跳变
        proto_code_names = {
            'STATUS1_BITS': 'PitchStatus1',
            'STATUS2_BITS': 'PitchStatus2',
            'STATUS3_BITS': 'PitchStatus3',
            'SWITCH_DEVICE_BITS': 'SwitchDeviceState',
            'CTRLWORD1_BITS': 'PitchCtrlWord1',
            'CTRLWORD2_BITS': 'PitchCtrlWord2',
            'CTRLWORD3_BITS': 'PitchCtrlWord3',
        }
        for item in catalog:
            if item['source'] != 'proto':
                continue
            tbl_name = item.get('bit_table')
            if tbl_name == 'STATWORD_BITS' or not tbl_name:
                continue
            ch = item['key']
            col = getcol(ch)
            if col is None or len(valid_rows) < 2:
                continue
            tbl = BM.BIT_TABLES.get(tbl_name, {})
            valid_bits = [
                b for b, (sym, bdesc) in sorted(tbl.items())
                if not sym.startswith('Heartbeat') and sym != 'Reserved' and bdesc != '预留'
            ]
            mask = 0
            for b in valid_bits:
                mask |= (1 << b)
            if not mask:
                continue
            with np.errstate(invalid='ignore'):
                v = (col.astype(np.int64) & 0xFFFF) & mask
            ekind = 'ctrl' if item['group'] == 'ctrl' else 'state'
            ecode = proto_code_names.get(tbl_name, ch)
            prev_i = int(valid_rows[0])
            init_w = int(v[prev_i])
            init_t = float(t[prev_i])
            rise_t = {b: (init_t, True) for b in valid_bits if (init_w >> b) & 1}
            for idx_pos in valid_rows[1:]:
                i = int(idx_pos)
                pw = int(v[prev_i])
                cw = int(v[i])
                if cw != pw:
                    t_cur = float(t[i])
                    parts, changed_bits, edge = _collect_word_diff(
                        tbl, valid_bits, pw, cw, t_cur, rise_t)
                    if parts:
                        non_rsv = [(b, s) for b, s in changed_bits if s != 'Reserved']
                        ev_sigs = None
                        if len(changed_bits) == 1 and changed_bits[0][1] != 'Reserved':
                            ev_sig = '%s.bit%d_%s' % (ch, changed_bits[0][0], changed_bits[0][1])
                        elif non_rsv:
                            ev_sig = '%s.bit%d_%s' % (ch, non_rsv[0][0], non_rsv[0][1])
                            ev_sigs = [{'axis': item['axis'], 'key': '%s.bit%d_%s' % (ch, b, s)} for b, s in non_rsv]
                        else:
                            ev_sig = ch + '_raw'
                        ev_obj = dict(
                            axis=item['axis'], kind=ekind,
                            code=ecode, signal=ev_sig,
                            edge=edge,
                            desc='；'.join(parts) + ('  (0x%04X→0x%04X)' % (pw, cw)),
                            t=t_cur, idx=i,
                            text=strs[i] if strs else '')
                        if ev_sigs:
                            ev_obj['signals'] = ev_sigs
                        res.events.append(ev_obj)
                prev_i = i

        # 3) 开关量 / CANopen 通讯等已解析状态信号跳变
        sw_keys = set(BM.SWITCH_DEVICE_CHANNEL.values())
        can_keys = set(BM.CANOPEN_OK_CHANNEL.values())
        for item in catalog:
            if item['source'] != 'parsed' or item['group'] != 'state':
                continue
            ch = item['key']
            col = getcol(ch)
            if col is None or len(valid_rows) < 2:
                continue
            vf = np.asarray(col, dtype=np.float64)
            is_can = ch in can_keys
            is_sw = ch in sw_keys
            prev_i = None
            for idx_pos in valid_rows:
                i = int(idx_pos)
                if not np.isfinite(vf[i]):
                    continue
                if prev_i is None:
                    prev_i = i
                    continue
                pv, cv = int(round(vf[prev_i])), int(round(vf[i]))
                if cv != pv:
                    if is_can:
                        dtxt = 'CANopen 通讯: %s → %s  (%d→%d)' % (
                            '正常' if pv else '异常', '正常' if cv else '异常', pv, cv)
                        ecode = 'CANopenOK'
                    elif is_sw:
                        dtxt = '%s: 0x%X → 0x%X (%d→%d)' % (item['label'], pv, cv, pv, cv)
                        ecode = 'SwitchState'
                    else:
                        dtxt = '%s: %d → %d' % (item['label'], pv, cv)
                        ecode = ch
                    res.events.append(dict(
                        axis=item['axis'], kind='state',
                        code=ecode, signal=ch,
                        desc=dtxt,
                        t=float(t[i]), idx=i,
                        text=strs[i] if strs else ''))
                prev_i = i

        # 5) 三轴设备信息一致性检查（变桨版本号、机型代号）
        def _find_axis_sig(axis, label_text, fallback_keys):
            ax_sigs = res.axes.get(axis, {})
            for sg in ax_sigs.values():
                if sg.label == label_text:
                    return sg
            for fk in fallback_keys:
                if fk in ax_sigs:
                    return ax_sigs[fk]
            return None

        consistency_checks = [
            ('变桨版本号', '变桨版本', (
                'gsPitchVersion', 'gsPitchVersion2', 'gsPitchVersion3')),
            ('机型代号', '机型代号', (
                'AI_Pitch_Pit1TypeCode', 'AI_Pitch_Pit2TypeCode', 'AI_Pitch_Pit3TypeCode')),
        ]
        for code_name, lbl_name, fb_keys in consistency_checks:
            s_axes = [
                _find_axis_sig(ax, lbl_name, (fb_keys[ax - 1],))
                for ax in (1, 2, 3)
            ]
            if any(sg is None for sg in s_axes) or len(valid_rows) < 1:
                continue
            v1, v2, v3 = s_axes[0].v, s_axes[1].v, s_axes[2].v
            sig_refs = [{'axis': ax, 'key': s_axes[ax - 1].key} for ax in (1, 2, 3)]
            in_inc = False
            start_i = 0
            end_i = 0
            start_vals = (0, 0, 0)
            inc_cnt = 0
            eq_vals = set()
            valid_cmp_cnt = 0
            for idx_pos in valid_rows:
                i = int(idx_pos)
                a1, a2, a3 = v1[i], v2[i], v3[i]
                if not (np.isfinite(a1) and np.isfinite(a2) and np.isfinite(a3)):
                    continue
                valid_cmp_cnt += 1
                i1, i2, i3 = int(round(float(a1))), int(round(float(a2))), int(round(float(a3)))
                is_diff = (i1 != i2) or (i2 != i3) or (i1 != i3)
                if not is_diff:
                    eq_vals.add(i1)
                if is_diff and not in_inc:
                    in_inc = True
                    start_i = i
                    end_i = i
                    start_vals = (i1, i2, i3)
                elif is_diff and in_inc:
                    end_i = i
                elif not is_diff and in_inc:
                    in_inc = False
                    inc_cnt += 1
                    res.checks.append(dict(
                        axis=-1, kind='check',
                        code=code_name, signal=s_axes[0].key,
                        signals=sig_refs,
                        desc='三轴不一致: 轴1=%d, 轴2=%d, 轴3=%d' % start_vals,
                        t=float(t[start_i]), idx=start_i,
                        end_idx=end_i, end_t=float(t[end_i]),
                        text=strs[start_i] if strs else ''))
            if in_inc:
                inc_cnt += 1
                res.checks.append(dict(
                    axis=-1, kind='check',
                    code=code_name, signal=s_axes[0].key,
                    signals=sig_refs,
                    desc='三轴不一致: 轴1=%d, 轴2=%d, 轴3=%d' % start_vals,
                    t=float(t[start_i]), idx=start_i,
                    end_idx=end_i, end_t=float(t[end_i]),
                    text=strs[start_i] if strs else ''))

            sorted_eq = sorted(eq_vals)
            if valid_cmp_cnt == 0:
                res.check_summary.append(dict(
                    code=code_name, consistent=True, incCount=0,
                    values=[], valueText='—',
                    signals=sig_refs,
                    detail='无有效对比采样点',
                ))
            elif inc_cnt == 0:
                if len(sorted_eq) == 1:
                    val_txt = str(sorted_eq[0])
                    detail_txt = '三轴全程一致: 轴1=%d, 轴2=%d, 轴3=%d' % (
                        sorted_eq[0], sorted_eq[0], sorted_eq[0])
                else:
                    val_txt = ', '.join(str(x) for x in sorted_eq[:5]) + ('…' if len(sorted_eq) > 5 else '')
                    detail_txt = '三轴全程一致 (取值范围: %s)' % val_txt
                res.check_summary.append(dict(
                    code=code_name, consistent=True, incCount=0,
                    values=sorted_eq[:10], valueText=val_txt,
                    signals=sig_refs,
                    detail=detail_txt,
                ))
            else:
                res.check_summary.append(dict(
                    code=code_name, consistent=False, incCount=inc_cnt,
                    values=sorted_eq[:10], valueText='',
                    signals=sig_refs,
                    detail='检测到 %d 处不一致' % inc_cnt,
                ))

        res.events.sort(key=lambda e: (e['t'], 0 if e['kind'] == 'fault' else 1))
        res.comm_quality = self._analyze_comm_quality(res, t, strs, valid_rows)
        return res

    def _analyze_comm_quality(self, res, t, strs, valid_rows):
        """基于三轴 20ms 采样区段的心跳翻转间隔与 CANopen 状态自动分析通讯质量（仅分析 20ms 区段，其余区段忽略）"""
        axes_summary = []
        incidents = []
        has_alert = False

        if len(valid_rows) < 2:
            return {
                'overallGrade': '未知',
                'overallText': '有效采样点数不足，无法评估三轴通讯质量。',
                'hasAlert': False,
                'totalDuration': 0.0,
                'axes': [],
                'incidents': [],
            }

        t_valid = t[valid_rows]
        step_dt = np.diff(t_valid)
        # 仅提取采样间隔约为 20ms 的连续区段（<=45ms 可容忍轻微抖动及单行触发占位点跨行，严格排除 100ms/1s 区段）
        is_hf20 = (step_dt > 0) & (step_dt <= 0.045)
        hf_segments = []  # [(pos_start, pos_end), ...] 在 valid_rows 中的起止下标（闭区间）
        in_seg = False
        seg_s = 0
        for j, flag in enumerate(is_hf20):
            if flag and not in_seg:
                in_seg = True
                seg_s = j
            elif not flag and in_seg:
                in_seg = False
                hf_segments.append((seg_s, j))
        if in_seg:
            hf_segments.append((seg_s, len(valid_rows) - 1))

        if not hf_segments:
            return {
                'overallGrade': '未知',
                'overallText': '当前记录未包含 20ms 采样区段，不进行三轴通讯质量分析。',
                'hasAlert': False,
                'totalDuration': 0.0,
                'axes': [],
                'incidents': [],
            }

        hf_total_dur = sum(max(float(t_valid[e] - t_valid[s]), 0.0) for s, e in hf_segments)

        def _append_drop_incident(local_incs, axis, sig, sig_refs, source_label, i_s, i_e, dur, n_pts, note):
            local_incs.append({
                'axis': axis, 'severity': 'bad',
                'kindLabel': '%s中断' % source_label,
                'code': sig.key,
                'signal': sig.key,
                'signals': sig_refs,
                't': float(t[i_s]), 'endT': float(t[i_e]),
                'duration': dur, 'samples': n_pts,
                'text': strs[i_s] if strs else '',
                'desc': note,
            })

        def _scan_hb_series(axis, sig, sig_refs, source_label, allow_flat=False):
            """仅在 20ms 采样区段内统计心跳翻转、周期与中断区间"""
            if sig is None:
                return None

            flips = 0
            drop_cnt = 0
            drop_dur = 0.0
            all_gaps = []
            max_gap = None
            local_incs = []
            const_val = None
            valid_pts = 0

            for s0, s1 in hf_segments:
                seg_rows = valid_rows[s0:s1 + 1]
                pv = sig.v[seg_rows]
                pm = np.isfinite(pv)
                p_idx = seg_rows[pm]
                if len(p_idx) < 2:
                    continue
                valid_pts += len(p_idx)
                vv = np.round(sig.v[p_idx]).astype(np.int64)
                tt = t[p_idx]
                seg_dur = max(float(tt[-1] - tt[0]), 0.0)
                if const_val is None:
                    const_val = int(vv[0])

                chg = np.flatnonzero(np.diff(vv) != 0)
                flips += int(len(chg))

                if len(chg) == 0:
                    if not allow_flat and seg_dur >= 1.5 and len(p_idx) >= 5:
                        drop_cnt += 1
                        drop_dur += seg_dur
                        all_gaps.append(seg_dur)
                        _append_drop_incident(
                            local_incs, axis, sig, sig_refs, source_label,
                            int(p_idx[0]), int(p_idx[-1]), seg_dur, int(len(p_idx)),
                            '%s在20ms区段无翻转 (恒为 %d，持续 %.2fs)' % (source_label, int(vv[0]), seg_dur))
                    continue

                # 区段起始前缘停滞
                lead_gap = float(tt[chg[0]] - tt[0])
                lead_n = int(chg[0])
                if lead_gap >= 1.5 and lead_n >= 5:
                    drop_cnt += 1
                    drop_dur += lead_gap
                    all_gaps.append(lead_gap)
                    _append_drop_incident(
                        local_incs, axis, sig, sig_refs, source_label,
                        int(p_idx[0]), int(p_idx[chg[0]]), lead_gap, lead_n,
                        '%s在20ms区段起始停滞 %.2fs (%d 个采样点不变)' % (source_label, lead_gap, lead_n))

                gaps = np.diff(tt[chg])
                dn = np.diff(chg)
                for k_i in range(len(gaps)):
                    gap = float(gaps[k_i])
                    n_same = int(dn[k_i])
                    all_gaps.append(gap)
                    if gap >= 1.5 and n_same >= 5:
                        i_s = int(p_idx[chg[k_i]])
                        i_e = int(p_idx[chg[k_i + 1]])
                        drop_cnt += 1
                        drop_dur += gap
                        _append_drop_incident(
                            local_incs, axis, sig, sig_refs, source_label,
                            i_s, i_e, gap, n_same,
                            '%s在20ms区段停滞 %.2fs (%d 个采样点不变)' % (source_label, gap, n_same))

                # 区段末尾停滞
                tail_gap = float(tt[-1] - tt[chg[-1]])
                tail_n = int(len(p_idx) - 1 - chg[-1])
                if tail_gap >= 1.5 and tail_n >= 5:
                    drop_cnt += 1
                    drop_dur += tail_gap
                    all_gaps.append(tail_gap)
                    _append_drop_incident(
                        local_incs, axis, sig, sig_refs, source_label,
                        int(p_idx[chg[-1]]), int(p_idx[-1]), tail_gap, tail_n,
                        '%s在20ms区段末尾停滞 %.2fs (%d 个采样点不变)' % (source_label, tail_gap, tail_n))

            if valid_pts < 2:
                return None

            if flips == 0:
                if not allow_flat and drop_cnt == 0:
                    drop_cnt = 1
                    drop_dur = hf_total_dur
                    max_gap = hf_total_dur
                    s0, s1 = hf_segments[0][0], hf_segments[-1][1]
                    i_s = int(valid_rows[s0])
                    i_e = int(valid_rows[s1])
                    local_incs.append({
                        'axis': axis, 'severity': 'bad',
                        'kindLabel': '%s无变化' % source_label,
                        'code': sig.key,
                        'signal': sig.key,
                        'signals': sig_refs,
                        't': float(t[i_s]), 'endT': float(t[i_e]),
                        'duration': hf_total_dur, 'samples': valid_pts,
                        'text': strs[i_s] if strs else '',
                        'desc': '%s在全部20ms区段无翻转 (恒为 %d，累计 %.2fs)' % (
                            source_label, const_val if const_val is not None else 0, hf_total_dur),
                    })
                elif all_gaps:
                    max_gap = float(np.max(all_gaps))
                return {
                    'flips': 0, 'constVal': const_val if const_val is not None else 0,
                    'medianPeriod': None, 'maxGap': max_gap,
                    'dropCount': drop_cnt, 'dropDuration': drop_dur,
                    'suspectCount': 0, 'incidents': local_incs,
                }

            med_period = float(np.median(all_gaps)) if all_gaps else None
            max_gap = float(np.max(all_gaps)) if all_gaps else None

            return {
                'flips': flips, 'constVal': None,
                'medianPeriod': med_period, 'maxGap': max_gap,
                'dropCount': drop_cnt, 'dropDuration': drop_dur,
                'suspectCount': 0, 'incidents': local_incs,
            }

        for axis in (1, 2, 3):
            ax_sigs = res.axes.get(axis, {})
            stat_ch = BM.STATWORD_CHANNEL.get(axis)
            hb_sig = ax_sigs.get('%s.bit7_Heartbeat' % stat_ch) if stat_ch else None
            c_ch, c_bit, c_sym = BM.CTRLWORD1_HEARTBEAT[axis]
            ctrl_sig = ax_sigs.get('%s.bit%d_%s' % (c_ch, c_bit, c_sym))
            can_ch = BM.CANOPEN_OK_CHANNEL.get(axis)
            can_sig = ax_sigs.get(can_ch) if can_ch else None

            sig_refs = []
            if hb_sig is not None:
                sig_refs.append({'axis': axis, 'key': hb_sig.key})
            if ctrl_sig is not None:
                sig_refs.append({'axis': axis, 'key': ctrl_sig.key})

            # CANopen 异常统计（仅在 20ms 区段内统计）
            can_drop_cnt = 0
            can_drop_dur = 0.0
            if can_sig is not None:
                for s0, s1 in hf_segments:
                    seg_rows = valid_rows[s0:s1 + 1]
                    cv = can_sig.v[seg_rows]
                    cm = np.isfinite(cv)
                    if not np.any(cm):
                        continue
                    c_idx = seg_rows[cm]
                    c_vals = np.round(can_sig.v[c_idx]).astype(np.int64)
                    in_drop = False
                    ds = 0
                    for k_pos, val in enumerate(c_vals):
                        if val == 0 and not in_drop:
                            in_drop = True
                            ds = int(c_idx[k_pos])
                        elif val != 0 and in_drop:
                            in_drop = False
                            de = int(c_idx[k_pos])
                            dur = max(float(t[de] - t[ds]), 0.0)
                            can_drop_cnt += 1
                            can_drop_dur += dur
                            incidents.append({
                                'axis': axis, 'severity': 'bad',
                                'kindLabel': 'CANopen断线',
                                'code': 'CANopenOK',
                                'signal': can_sig.key,
                                'signals': [{'axis': axis, 'key': can_sig.key}],
                                't': float(t[ds]), 'endT': float(t[de]),
                                'duration': dur, 'samples': de - ds,
                                'text': strs[ds] if strs else '',
                                'desc': '20ms区段 CANopen 通讯异常 (值=0，持续 %.2fs)' % dur,
                            })
                    if in_drop:
                        de = int(c_idx[-1])
                        dur = max(float(t[de] - t[ds]), 0.0)
                        can_drop_cnt += 1
                        can_drop_dur += dur
                        incidents.append({
                            'axis': axis, 'severity': 'bad',
                            'kindLabel': 'CANopen断线',
                            'code': 'CANopenOK',
                            'signal': can_sig.key,
                            'signals': [{'axis': axis, 'key': can_sig.key}],
                            't': float(t[ds]), 'endT': float(t[de]),
                            'duration': dur, 'samples': de - ds,
                            'text': strs[ds] if strs else '',
                            'desc': '20ms区段 CANopen 通讯异常至区段末尾 (持续 %.2fs)' % dur,
                        })

            hb_stat = _scan_hb_series(axis, hb_sig, sig_refs, '变桨心跳(bit7)', allow_flat=False)
            ctrl_stat = _scan_hb_series(axis, ctrl_sig, sig_refs, '控制字1心跳', allow_flat=True)

            if hb_stat is None:
                axes_summary.append({
                    'axis': axis, 'grade': '未知', 'onlinePct': None,
                    'flips': 0, 'medianPeriod': None, 'maxGap': None,
                    'dropCount': 0, 'dropDuration': 0.0, 'suspectCount': 0,
                    'ctrlFlips': ctrl_stat['flips'] if ctrl_stat else 0,
                    'ctrlStatus': '未启用' if (ctrl_stat and ctrl_stat['flips'] == 0) else '—',
                    'canDropCount': can_drop_cnt, 'canDropDuration': can_drop_dur,
                    'signals': sig_refs,
                    'note': '未找到 bit7 心跳信号',
                })
                continue

            incidents.extend(hb_stat['incidents'])
            if ctrl_stat:
                incidents.extend(ctrl_stat['incidents'])

            flips = hb_stat['flips']
            drop_cnt = hb_stat['dropCount'] + (ctrl_stat['dropCount'] if ctrl_stat else 0)
            drop_dur = hb_stat['dropDuration'] + (ctrl_stat['dropDuration'] if ctrl_stat else 0.0)
            hf20_over_100ms = (
                (hb_stat['maxGap'] is not None and hb_stat['maxGap'] > 0.10)
                or (ctrl_stat is not None and ctrl_stat['maxGap'] is not None and ctrl_stat['maxGap'] > 0.10)
            )
            if drop_cnt > 0 or can_drop_cnt > 0 or hf20_over_100ms:
                has_alert = True

            if ctrl_stat is None:
                ctrl_flips = 0
                ctrl_status = '缺失'
            elif ctrl_stat['flips'] == 0:
                ctrl_flips = 0
                ctrl_status = '全程恒%d(未启用)' % ctrl_stat['constVal']
            elif ctrl_stat['dropCount'] > 0:
                ctrl_flips = ctrl_stat['flips']
                ctrl_status = '%d次 (中断%d次)' % (ctrl_flips, ctrl_stat['dropCount'])
            else:
                ctrl_flips = ctrl_stat['flips']
                ctrl_status = '%d次 (正常)' % ctrl_flips

            bad_dur = max(drop_dur, can_drop_dur)
            online_pct = 100.0 if hf_total_dur <= 0 else max(0.0, (hf_total_dur - bad_dur) / hf_total_dur * 100.0)

            if flips == 0 or online_pct < 95.0 or can_drop_cnt > 0:
                grade = '较差'
            elif drop_cnt > 0 and online_pct < 99.0:
                grade = '一般'
            elif drop_cnt > 0 or hf20_over_100ms:
                grade = '良好'
            else:
                grade = '优秀'

            axes_summary.append({
                'axis': axis,
                'grade': grade,
                'onlinePct': round(online_pct, 2),
                'flips': flips,
                'medianPeriod': round(hb_stat['medianPeriod'], 3) if hb_stat['medianPeriod'] is not None else None,
                'maxGap': round(hb_stat['maxGap'], 3) if hb_stat['maxGap'] is not None else None,
                'dropCount': drop_cnt,
                'dropDuration': round(drop_dur, 3),
                'suspectCount': 0,
                'ctrlFlips': ctrl_flips,
                'ctrlStatus': ctrl_status,
                'canDropCount': can_drop_cnt,
                'canDropDuration': round(can_drop_dur, 3),
                'signals': sig_refs,
            })

        incidents.sort(key=lambda x: x['t'])
        grades = [a['grade'] for a in axes_summary]
        if '较差' in grades:
            overall_grade = '较差'
        elif '一般' in grades:
            overall_grade = '一般'
        elif '良好' in grades:
            overall_grade = '良好'
        elif grades and all(g == '优秀' for g in grades):
            overall_grade = '优秀'
        else:
            overall_grade = '未知'

        total_drops = sum(a['dropCount'] for a in axes_summary)
        total_can = sum(a['canDropCount'] for a in axes_summary)
        max_hf20_ms = max(
            [a['maxGap'] * 1000.0 for a in axes_summary if a.get('maxGap') is not None] or [0.0]
        )
        if total_drops == 0 and total_can == 0:
            if max_hf20_ms > 100.0:
                overall_text = '20ms 采样区段（共 %.1fs）检测到超过 100ms 的心跳间隔（最大 %.0fms），请核查对应轴心跳波形。' % (
                    hf_total_dur, max_hf20_ms)
            else:
                overall_text = '20ms 采样区段（共 %.1fs）三轴心跳翻转连续稳定，CANopen 通讯正常，未检测到心跳中断（其余采样区段已忽略）。' % hf_total_dur
        else:
            overall_text = '20ms 采样区段（共 %.1fs）检测到心跳确认中断 %d 次、CANopen 异常 %d 次，可点击对应轴「显示详细」查看时段波形。' % (
                hf_total_dur, total_drops, total_can)

        return {
            'overallGrade': overall_grade,
            'overallText': overall_text,
            'hasAlert': has_alert,
            'totalDuration': round(hf_total_dur, 2),
            'axes': axes_summary,
            'incidents': incidents,
        }


# ============================================================
# 便捷函数
# ============================================================
def decode_sec(path, map_path=None, mapping_config=None, vendor=None):
    return BufferDecoder(map_path, mapping_config).decode(path, vendor=vendor)


# ============================================================
# 命令行自检
# ============================================================
if __name__ == '__main__':
    if len(sys.argv) < 2:
        print(__doc__)
        sys.exit(0)
    r = decode_sec(sys.argv[1])
    m = r.meta
    print('=' * 72)
    print('文件:', m['path'])
    print('  文件头 :', m['header'][:80])
    print('  触发点 :', m['error_point'])
    print('  行数   :', m['total_lines'], ' 行宽:', m['row_bytes'])
    print('  通道数 :', m['n_channels'])
    print('  时长   : %.3f s' % (r.t[-1] - r.t[0]))

    print('\n变桨信号清单 (%d 项):' % len(r.catalog))
    for item in r.catalog:
        ax = item['axis']
        print('  [轴%d] %-14s %-22s %-6s %s'
              % (ax, item['group'], item['label'], item['unit'],
                 item['source']))

    for axis in (1, 2, 3):
        sigs = r.axes.get(axis, {})
        print('\n' + '=' * 72)
        print('轴%d  信号数=%d' % (axis, len(sigs)))
        groups = {}
        for k, s in sigs.items():
            groups.setdefault(s.group, []).append(s)
        for g in ('analog', 'setpoint', 'temp', 'imu', 'state', 'fault', 'ctrl'):
            lst = groups.get(g, [])
            if not lst:
                continue
            print('  --- %s (%d) ---' % (BM.GROUP_LABEL.get(g, g), len(lst)))
            for s in lst[:20]:
                if isinstance(s.v, np.ndarray):
                    tail = s.v[-1]
                    if isinstance(tail, str):
                        tv = tail
                    else:
                        tv = ('%.3f' % tail) if s.v.dtype.kind == 'f' else str(int(tail))
                else:
                    tv = '?'
                print('     %-46s 末值=%-12s %s' % (s.key, tv, s.unit))

    print('\n' + '=' * 72)
    print('关键事件 (%d 条):' % len(r.events))
    for e in r.events[:30]:
        print('  [轴%d] %s  %s  %s'
              % (e['axis'], e['text'] or ('%.3fs' % e['t']),
                 e['kind'], e['desc']))
