# -*- coding: utf-8 -*-
"""
test_csv.py —— 「主控 buffer 解密宽表 CSV」支持回归测试（零额外依赖）

覆盖:
    1. csv_source.sniff / is_buffer_csv 分流（真宽表 / 普通 CSV / 空文件）
    2. read_buffer_csv 解析（通道数、行数、True→1、空值→NaN、Timestamp 拆列）
    3. read_raw_table 分派：.sec → source='sec'，.csv → source='csv'
    4. 两条读取路径解码结果等价（同一份数据，事件/信号数一致）
    5. 故障字 _L/_H 全零时自动回退到 32 位 gDriverErrorWord{n}
       （F325b2 实测文件的根因，用 .sec 派生 CSV 复现）

用法:
    python src/test_csv.py [样本.sec]
"""

import io
import os
import sys
import tempfile
import time

SRC_DIR = os.path.dirname(os.path.abspath(__file__))
if SRC_DIR not in sys.path:
    sys.path.insert(0, SRC_DIR)

import numpy as np

import buffer_decoder as BD
import csv_source
import paths

TIME_KEYS = csv_source.TIME_KEYS
_TS_FMT = '%Y-%m-%d/%H:%M:%S.%f'

_n_pass = 0


def ok(msg):
    global _n_pass
    _n_pass += 1
    print('  [ok] %s' % msg)


def find_sample():
    if len(sys.argv) > 1 and os.path.isfile(sys.argv[1]):
        return os.path.abspath(sys.argv[1])
    for d in (paths.SAMPLES_DIR, os.path.join(os.path.expanduser('~'), 'Desktop')):
        if not os.path.isdir(d):
            continue
        cands = [f for f in os.listdir(d) if f.lower().endswith('.sec')]
        if cands:
            cands.sort(key=lambda f: os.path.getsize(os.path.join(d, f)), reverse=True)
            return os.path.join(d, cands[0])
    return None


def _fmt_ts(cols, i):
    return '%04d-%02d-%02d/%02d:%02d:%02d.%03d' % (
        int(cols['Year'][i]), int(cols['Month'][i]), int(cols['Day'][i]),
        int(cols['Hour'][i]), int(cols['Minute'][i]), int(cols['Second'][i]),
        int(cols['Millisecond'][i]))


def _cell(v):
    if v is None or not np.isfinite(v):
        return ''
    if v == int(v) and abs(v) < 1e15:
        return str(int(v))
    return '%.9g' % v


def write_buffer_csv(path, cols, n_rows, version_line='V1.0.98.3,WTC-Para:test',
                     zero_keys=(), drop_version=False):
    """
    把 read_sec_raw() 的 (columns) 反向写成解密宽表 CSV。
    zero_keys: 需要整列置 0 的通道名（用于复现 _L/_H 全零场景）
    """
    names = [k for k in cols.keys() if k not in TIME_KEYS]
    zero = set(zero_keys)
    with io.open(path, 'w', encoding='utf-8', newline='') as f:
        if not drop_version:
            f.write(version_line + '\n')
        f.write('Timestamp,' + ','.join(names) + '\n')
        for i in range(n_rows):
            cells = [_fmt_ts(cols, i)]
            for k in names:
                if k in zero:
                    cells.append('0')
                else:
                    cells.append(_cell(cols[k][i]))
            f.write(','.join(cells) + '\n')
    return names


def main():
    sec_path = find_sample()
    if not sec_path:
        print('!! 找不到 .sec 样本，跳过测试')
        return 2
    print('样本: %s' % sec_path)

    t0 = time.time()
    cols_sec, meta_sec = BD.read_sec_raw(sec_path)
    n_rows = int(meta_sec['total_lines'])
    sec_names = [k for k in cols_sec.keys() if k not in TIME_KEYS]
    print('  .sec: %d 行 / %d 通道 (%.2fs)' % (n_rows, len(sec_names), time.time() - t0))

    tmpdir = tempfile.mkdtemp(prefix='spot_csv_test_')
    csv_path = os.path.join(tmpdir, 'derived_buffer.csv')
    write_buffer_csv(csv_path, cols_sec, n_rows)

    # ---------------- 1. 分流 ----------------
    print('\n[1] sniff / is_buffer_csv 分流')
    assert csv_source.sniff(csv_path) is True
    assert csv_source.is_buffer_csv(csv_path) is True
    ok('真宽表 → True')

    # 无版本行（首行就是 Timestamp）也要认
    nv_path = os.path.join(tmpdir, 'no_version.csv')
    write_buffer_csv(nv_path, cols_sec, min(n_rows, 20), drop_version=True)
    assert csv_source.sniff(nv_path) is True
    ok('缺版本行 → True')

    plain = os.path.join(tmpdir, 'plain.csv')
    with io.open(plain, 'w', encoding='utf-8') as f:
        f.write('a,b\n1,2\n')
    assert csv_source.is_buffer_csv(plain) is False
    ok('普通 CSV → False')

    empty = os.path.join(tmpdir, 'empty.csv')
    open(empty, 'w').close()
    assert csv_source.is_buffer_csv(empty) is False
    ok('空文件 → False')

    assert csv_source.is_buffer_csv(os.path.join(tmpdir, 'x.sec')) is False
    ok('非 .csv 后缀 → False（走 .sec 路径）')

    # ---------------- 2. read_buffer_csv 解析 ----------------
    print('\n[2] read_buffer_csv 解析')
    t0 = time.time()
    cols, meta = csv_source.read_buffer_csv(csv_path)
    dt_parse = time.time() - t0
    assert meta['source'] == 'csv'
    assert meta['total_lines'] == n_rows, '%s != %s' % (meta['total_lines'], n_rows)
    assert meta['n_channels'] == len(sec_names), '%s != %s' % (meta['n_channels'], len(sec_names))
    for k in TIME_KEYS:
        assert k in cols, 'missing time column %s' % k
    ok('%d 行 / %d 通道 / 时间列齐全 (%.2fs)' % (n_rows, meta['n_channels'], dt_parse))

    # 数值一致（抽前 200 行 × 前 20 通道逐点比对）
    bad = 0
    for k in sec_names[:20]:
        a = np.asarray(cols[k][:200], dtype=float)
        b = np.asarray(cols_sec[k][:200], dtype=float)
        m = np.isfinite(a) & np.isfinite(b)
        if not np.allclose(a[m], b[m], rtol=1e-6, atol=1e-6):
            bad += 1
    assert bad == 0, '%d 个通道数值不一致' % bad
    ok('抽样数值与 .sec 一致')

    # 空值 → NaN、True/False → 1/0
    tok = os.path.join(tmpdir, 'tokens.csv')
    with io.open(tok, 'w', encoding='utf-8') as f:
        f.write('Timestamp,gA,gB,gC\n')
        f.write('2026-01-02/03:04:05.678,1,,True\n')
        f.write('2026-01-02/03:04:05.698,0,2.5,False\n')
    tc, tm = csv_source.read_buffer_csv(tok)
    assert tc['Year'][0] == 2026 and tc['Month'][0] == 1 and tc['Day'][0] == 2
    assert tc['Hour'][0] == 3 and tc['Minute'][0] == 4 and tc['Second'][0] == 5
    assert tc['Millisecond'][0] == 678
    assert np.isnan(tc['gB'][0]) and tc['gB'][1] == 2.5
    assert tc['gC'][0] == 1.0 and tc['gC'][1] == 0.0
    ok('Timestamp 拆列 / 空值→NaN / True-False→1-0')

    # ---------------- 3. read_raw_table 分派 ----------------
    print('\n[3] read_raw_table 分派')
    c2, m2 = BD.read_raw_table(sec_path)
    assert m2.get('source') != 'csv' and int(m2['total_lines']) == n_rows
    ok('.sec → read_sec_raw')
    c3, m3 = BD.read_raw_table(csv_path)
    assert m3.get('source') == 'csv'
    ok('.csv → read_buffer_csv')

    # ---------------- 4. 两条路径解码等价 ----------------
    print('\n[4] 解码等价性')
    t0 = time.time()
    r_sec = BD.decode_sec(sec_path)
    r_csv = BD.decode_sec(csv_path)
    assert len(r_csv.catalog) == len(r_sec.catalog), \
        '%d != %d' % (len(r_csv.catalog), len(r_sec.catalog))
    assert len(r_csv.events) == len(r_sec.events), \
        'events %d != %d' % (len(r_csv.events), len(r_sec.events))
    ok('信号 %d 项、事件 %d 条，两条路径一致 (%.2fs)' %
       (len(r_csv.catalog), len(r_csv.events), time.time() - t0))

    # ---------------- 5. _L/_H 全零回退 ----------------
    print('\n[5] 故障字 _L/_H 全零 → 回退 32 位通道')
    zero_keys = [k for k in sec_names
                 if k.startswith('gDriverErrWord') and k.endswith(('_L', '_H'))]
    if not zero_keys:
        print('  (样本无 _L/_H 通道，跳过)')
    else:
        z_path = os.path.join(tmpdir, 'lh_zero.csv')
        write_buffer_csv(z_path, cols_sec, n_rows, zero_keys=zero_keys)
        r_z = BD.decode_sec(z_path)
        cov = r_z.meta.get('pfu_coverage') or {}
        assert cov, 'pfu_coverage 缺失'
        for ax in ('1', '2', '3'):
            c = cov.get(ax) or {}
            if not c.get('hasL') and not c.get('hasH'):
                continue
            assert c.get('hasL') or c.get('hasNum'), \
                '轴%s 仍读 _L/_H（未回退）：%s' % (ax, c)
        nz = sum(1 for w in (r_z.warnings or []) if '未出现故障位帧' in w)
        assert nz == 0, '仍误报「未出现故障位帧」: %s' % r_z.warnings
        ok('_L/_H 置零后仍能解码故障位帧（%d 个 _L/_H 通道被忽略）' % len(zero_keys))

        # 对照组：不置零时结果应与原文件一致
        assert len(r_z.events) == len(r_sec.events), \
            'events %d != %d' % (len(r_z.events), len(r_sec.events))
        ok('事件数与原件一致（%d 条）' % len(r_z.events))

    print('\n[PASS] CSV 支持回归测试全部通过（%d 项）' % _n_pass)
    return 0


if __name__ == '__main__':
    sys.exit(main())
