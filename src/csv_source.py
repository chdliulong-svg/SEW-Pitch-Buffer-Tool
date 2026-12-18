# -*- coding: utf-8 -*-
"""
csv_source.py —— 主控 buffer「解密宽表 CSV」读取

支持形如：
    V1.0.98.3,WTC-Para:...,BufConfig:...,StaCodConfig:...,InitPara:...,SafeChain:...
    Timestamp,gSafetyIn1,gSafetyIn2,...,gDriverErrorWord1,...
    2026-12-13/01:59:47.960,495,1817,...,3221225551,...

第一行是版本/配置指纹（可缺省），第二行是通道表，之后每行一个采样点。
通道名与 .sec 解密后的一致（gPitPosEnc1[0]、gDriverErrorWord1 …），
因此可以直接复用 buffer_map.build_catalog 与 BufferDecoder 的后续全部逻辑。

read_buffer_csv() 返回 (columns, meta)，结构与 buffer_decoder.read_sec_raw 完全一致：
    columns: {通道名: np.float64 ndarray}（含由 Timestamp 拆出的 Year…Millisecond）
    meta:    文件头/行数/通道数等
"""

import csv
import datetime as dt
import os

import numpy as np

# 由 Timestamp 拆出的时间分量列（BufferDecoder._build_time 依赖这七列）
TIME_KEYS = ('Year', 'Month', 'Day', 'Hour', 'Minute', 'Second', 'Millisecond')

_TS_FORMATS = ('%Y-%m-%d/%H:%M:%S.%f', '%Y-%m-%d %H:%M:%S.%f',
               '%Y-%m-%d/%H:%M:%S', '%Y-%m-%d %H:%M:%S')

_TRUE_TOKENS = {'true', 'yes', 'on'}
_FALSE_TOKENS = {'false', 'no', 'off'}


def _split_line(line):
    return next(csv.reader([line]), [])


def _is_header(fields):
    return bool(fields) and fields[0].strip().strip('"').lower() == 'timestamp'


def _looks_like_version_line(line):
    """V1.0.98.3,WTC-Para:... 这类指纹行"""
    up = line[:400]
    return ('WTC-Para' in up) or ('BufConfig' in up) or up.startswith('V1.')


def sniff(path, head_bytes=4096):
    """
    判断文件是否为「主控 buffer 解密宽表 CSV」。
    只读文件头，不解析全表，供打开文件时快速分流。
    """
    try:
        with open(path, 'r', encoding='utf-8-sig', errors='ignore', newline='') as f:
            first = f.readline()
            if not first:
                return False
            if _is_header(_split_line(first)):
                return True
            if _looks_like_version_line(first):
                return _is_header(_split_line(f.readline()))
            return False
    except Exception:
        return False


def is_buffer_csv(path):
    low = (path or '').lower()
    if not low.endswith(('.csv', '.txt')):
        return False
    return sniff(path)


def _parse_timestamp(text):
    s = (text or '').strip().strip('"')
    if not s:
        return None
    # 快速通道：YYYY-MM-DD/HH:MM:SS(.mmm) 或空格分隔，避免大量 strptime 开销
    if len(s) >= 19 and s[4] == '-' and s[7] == '-' and s[10] in ('/', ' ') and s[13] == ':' and s[16] == ':':
        try:
            us = 0
            if len(s) > 20 and s[19] == '.':
                frac = s[20:26]
                us = int(frac.ljust(6, '0'))
            return dt.datetime(
                int(s[0:4]), int(s[5:7]), int(s[8:10]),
                int(s[11:13]), int(s[14:16]), int(s[17:19]), us,
            )
        except ValueError:
            pass
    for fmt in _TS_FORMATS:
        try:
            return dt.datetime.strptime(s, fmt)
        except ValueError:
            continue
    return None


def _to_float_array(values):
    """列转 float64：支持 1/0、True/False、空值→NaN"""
    try:
        return np.asarray(values, dtype=np.float64)
    except (TypeError, ValueError):
        pass
    arr = np.full(len(values), np.nan, dtype=np.float64)
    for i, raw in enumerate(values):
        s = (raw or '').strip().strip('"')
        if not s:
            continue
        low = s.lower()
        if low in _TRUE_TOKENS:
            arr[i] = 1.0
        elif low in _FALSE_TOKENS:
            arr[i] = 0.0
        else:
            try:
                arr[i] = float(s)
            except ValueError:
                arr[i] = np.nan
    return arr


def read_buffer_csv(path):
    """
    读取解密宽表 CSV，返回 (columns, meta)。

    columns 中的时间分量列由 Timestamp 列拆出，原始 Timestamp 文本不再保留
    （导出时再由这七列合成，与 .sec 路径一致）。
    """
    with open(path, 'r', encoding='utf-8-sig', errors='replace', newline='') as f:
        first = f.readline()
        if not first:
            raise ValueError('文件为空: %s' % os.path.basename(path))
        if _is_header(_split_line(first)):
            version_line, header_line = '', first
        else:
            version_line, header_line = first.rstrip('\r\n'), f.readline()

        header = [h.strip().strip('"') for h in _split_line(header_line)]
        if not _is_header(header):
            raise ValueError('不是主控 buffer 解密 CSV：首列应为 Timestamp')

        rows = [r for r in csv.reader(f) if r]
        if not rows:
            raise ValueError('CSV 没有数据行')

    n_rows = len(rows)
    n_cols = len(header)

    # ---- 时间列 ----
    stamps = [_parse_timestamp(r[0] if r else '') for r in rows]
    comp = {k: np.zeros(n_rows, dtype=np.float64) for k in TIME_KEYS}
    for i, dto in enumerate(stamps):
        if dto is None:
            continue
        comp['Year'][i] = dto.year
        comp['Month'][i] = dto.month
        comp['Day'][i] = dto.day
        comp['Hour'][i] = dto.hour
        comp['Minute'][i] = dto.minute
        comp['Second'][i] = dto.second
        comp['Millisecond'][i] = dto.microsecond // 1000

    # ---- 数据列 ----
    columns = {}
    seen = {}
    for j in range(1, n_cols):
        name = header[j]
        if not name:
            continue
        values = [(r[j] if j < len(r) else '') for r in rows]
        if name in seen:
            seen[name] += 1
            key = '%s#%d' % (name, seen[name])
        else:
            seen[name] = 0
            key = name
        columns[key] = _to_float_array(values)

    columns.update(comp)

    meta = {
        'path': os.path.basename(path),
        'size': os.path.getsize(path),
        'header': (version_line or header_line).strip(),
        'trigger': '',
        'error_point': None,
        'total_lines': n_rows,
        'row_bytes': 0,
        'n_channels': max(n_cols - 1, 0),
        'data_offset': 0,
        'codes': {},
        'source': 'csv',
        'time_format': 'Timestamp',
    }
    return columns, meta


if __name__ == '__main__':
    import sys
    p = sys.argv[1]
    print('is_buffer_csv =', is_buffer_csv(p))
    cols, m = read_buffer_csv(p)
    print('行数=%d 通道=%d 时长=%.1fs' % (
        m['total_lines'], len(cols) - len(TIME_KEYS),
        cols['Second'][-1] - cols['Second'][0]))
    for k in ('gPitHubTemp', 'gDriverErrorWord1', 'gPitch_StatWord'):
        if k in cols:
            print('%-20s %s' % (k, cols[k][:5]))
