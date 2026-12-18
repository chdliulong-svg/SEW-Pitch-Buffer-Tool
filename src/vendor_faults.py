# -*- coding: utf-8 -*-
"""
vendor_faults.py —— 各供应商驱动器 32 位故障字解析表与解码器

当前支持的供应商协议：
1. 电力电子 2.5 代（SEPE25，协议附录 A.3）
2. SSB（协议附录 A.1）
3. 阳光电源 SPD（外发故障对应表 20261125）
4. 国能信控 / 电气风电（支持通过配置页面自定义故障字位表）
"""

import json
import logging
import os
import re
import threading

import paths

# ============================================================
# 标识位帧类型定义（Bit31, Bit30）
# ============================================================
PFU_FRAME_TYPE = {
    (0, 0): 'Rsv',
    (1, 0): 'L',
    (0, 1): 'H',
    (1, 1): 'Num',
}

PFU_FRAME_LABEL = {
    'L':   'L段故障位',
    'H':   'H段故障位',
    'Rsv': '备用帧',
    'Num': '数值帧(容量/湿度)',
}

# ============================================================
# 1. 电力电子 2.5 代 驱动器故障字（协议附录 A.3）
# ============================================================
# L 段故障位（bit0..bit15）
PFU_L_BITS = {
    0:  ('L0001', '过载报警',              'alarm'),
    1:  ('L0002', '母线电压过压故障',        'trip'),
    2:  ('L0004', '母线电压欠压',           'trip'),
    3:  ('L0008', '外部24V电源异常',        'trip'),
    4:  ('L0010', '电机位置码异常',         'trip'),
    5:  ('L0020', 'CANOPEN通讯故障',       'trip'),
    6:  ('L0040', 'IGBT过热',             'trip'),
    7:  ('L0080', 'SSI异常故障',           'trip'),
    8:  ('L0100', '预留',                 'reserved'),
    9:  ('L0200', '驱动器过流',             'trip'),
    10: ('L0400', '预留',                 'reserved'),
    11: ('L0800', '电流超差',              'trip'),
    12: ('L1000', '96度限位禁止运行',       'trip'),
    13: ('L2000', '预留',                 'reserved'),
    14: ('L4000', '速度超差',              'trip'),
    15: ('L8000', '预留',                 'reserved'),
}

# H 段故障位（bit16..bit29）
PFU_H_BITS = {
    16: ('H0001', '抱闸24V电源异常',        'trip'),
    17: ('H0002', '内部24V电源异常',        'trip'),
    18: ('H0004', '预留',                 'reserved'),
    19: ('H0008', '电网过压',              'trip'),
    20: ('H0010', '位置超差',              'trip'),
    21: ('H0020', '桨叶位置超限',           'trip'),
    22: ('H0040', 'IGBT温度断线故障',       'trip'),
    23: ('H0080', '电机温度断线故障',        'trip'),
    24: ('H0100', '充电器通信故障',          'trip'),
    25: ('H0200', '底座风机故障',           'trip'),
    26: ('H0400', '内腔风机故障',           'trip'),
    27: ('H0800', 'IGBT过流',              'trip'),
    28: ('H1000', '抱闸线圈过流/断线故障',   'trip'),
    29: ('H2000', '预留',                 'reserved'),
}

PFU_ALL = {}
PFU_ALL.update(PFU_L_BITS)
PFU_ALL.update(PFU_H_BITS)
PFU_VALID_BITS = {b: v for b, v in PFU_ALL.items() if v[2] != 'reserved'}

# ============================================================
# 2. SSB 驱动器故障字（协议附录 A.1）
# ============================================================
# L 帧 (Bit31=1, Bit30=0): 故障位 bit0..bit24 + bit29（协议表 A.1）
SSB_L_BITS = {
    0:  ('NH',      '电机过速',             'trip'),
    1:  ('UP',      '电网缺相',             'trip'),
    2:  ('VH',      '母线电压高',           'trip'),
    3:  ('VL',      '母线电压低',           'trip'),
    4:  ('UV',      '母线电压不一致',       'trip'),
    5:  ('OO',      '电机开路故障',         'trip'),
    6:  ('OF',      '输出过流',             'trip'),
    7:  ('CP',      '逻辑芯片异常复位报警', 'alarm'),
    8:  ('PS',      '24V主电源报警',        'alarm'),
    9:  ('EE',      'EEPROM故障报警',       'alarm'),
    10: ('CN',      '与主站通讯故障',       'trip'),
    11: ('IC',      '内部通讯故障报警',     'alarm'),
    12: ('E1',      '电机旋变故障',         'trip'),
    13: ('PF',      '变桨位置跟随故障',     'trip'),
    14: ('BL',      '电机抱闸电流低报警',   'alarm'),
    15: ('BH',      '电机抱闸电流高报警',   'alarm'),
    16: ('BE',      '电机抱闸漏电流报警',   'alarm'),
    17: ('MT',      '电机高温报警',         'alarm'),
    18: ('HT',      '散热槽高温报警',       'alarm'),
    19: ('TL',      '逻辑板低温报警',       'alarm'),
    20: ('TH',      '逻辑板高温报警',       'alarm'),
    21: ('TT',      'IGBT高温报警',         'alarm'),
    22: ('CR',      '软起单元故障报警',     'alarm'),
    23: ('CE',      '充电单元故障报警',     'alarm'),
    24: ('OL',      '过载故障',             'trip'),
    29: ('SSB_B29', '后备24V故障',          'trip'),
}

# H 帧 (Bit31=0, Bit30=1): 故障位落在帧内 bit0..bit3（协议表 A.1 的 H 帧列）
# 注意：这 4 位与 L 帧的 bit0..bit3 是同一批记录位，靠 B31/B30 帧类型区分，
# 因此不能并入 SSB_ALL（否则会覆盖 L 帧同名位），单独作为 h_map 使用。
SSB_H_BITS = {
    0: ('SSB_H0',  '软起通讯故障',         'trip'),
    1: ('SSB_H1',  '充电单元通讯故障',     'trip'),
    2: ('SSB_H2',  '驱动单元通讯故障',     'trip'),
    3: ('SSB_H3',  '电机高温报警2',        'alarm'),
}

# H 帧 4 位与 L 帧 bit0~3 复用同一记录位，故不并入 SSB_ALL，单独作为 h_map
SSB_ALL = dict(SSB_L_BITS)
SSB_VALID_BITS = {b: v for b, v in SSB_ALL.items() if v[2] != 'reserved'}

# ============================================================
# 3. 阳光电源 SPD 驱动器故障字（外发故障对应表 20261125）
# ============================================================
# L 帧 (Bit31=1, Bit30=0): bit0..bit29
SUNGROW_L_BITS = {
    0:  ('SPD_B00', '电机 IIT 限流故障', 'trip'),
    1:  ('SPD_B01', '电机母线过压/母线过压二段保护故障', 'trip'),
    2:  ('SPD_B02', '电机母线欠压/母线欠压二段保护故障', 'trip'),
    3:  ('SPD_B03', '电机堵转故障', 'trip'),
    4:  ('SPD_B04', '电机旋变故障', 'trip'),
    5:  ('SPD_B05', 'CAN 通讯故障', 'trip'),
    6:  ('SPD_B06', '电机 IGBT 高温/二段保护', 'trip'),
    7:  ('SPD_B07', '电机开路故障', 'trip'),
    8:  ('SPD_B08', '电机传感器故障', 'trip'),
    9:  ('SPD_B09', '电机逐波限流/IGBT 过流故障', 'trip'),
    10: ('SPD_B10', '刹车电阻开路/短路故障', 'trip'),
    11: ('SPD_B11', '电机 IGBT 对地短路故障', 'trip'),
    12: ('SPD_B12', '使能丢失故障', 'trip'),
    13: ('SPD_B13', '散热片高温故障', 'trip'),
    14: ('SPD_B14', '电机超速故障', 'trip'),
    15: ('SPD_B15', 'EE 或参数初始化故障(逻辑板/ARM/充电器/电机)', 'trip'),
    16: ('SPD_B16', '桨叶位置超限故障', 'trip'),
    17: ('SPD_B17', '电机/逻辑控制板 24V 电源故障', 'trip'),
    18: ('SPD_B18', '制动电阻 IIT 超限故障', 'trip'),
    19: ('SPD_B19', '逻辑控制板 RTC 故障', 'trip'),
    20: ('SPD_B20', '电机过流二段保护故障', 'trip'),
    21: ('SPD_B21', '电机超速二段保护', 'trip'),
    22: ('SPD_B22', '软启继电器故障', 'trip'),
    23: ('SPD_B23', '电机 pt100 温度过高故障', 'trip'),
    24: ('SPD_B24', '芯片间通信故障(SPI/SCI)', 'trip'),
    25: ('SPD_B25', '电机转速偏差故障', 'trip'),
    26: ('SPD_B26', 'DO 输出故障', 'trip'),
    27: ('SPD_B27', '电机 IGBT 直通故障', 'trip'),
    28: ('SPD_B28', '24V 抱闸电流低/高/漏电流故障', 'trip'),
    29: ('SPD_B29', 'DSP 异常复位故障', 'trip'),
}
SUNGROW_ALL = dict(SUNGROW_L_BITS)
SUNGROW_VALID_BITS = {b: v for b, v in SUNGROW_ALL.items() if v[2] != 'reserved'}

PENDING_BIT_MAP = {b: ('Bit%02d' % b, '', 'bit') for b in range(30)}

# ============================================================
# L/H 段判定：段是主控记录格式，不是供应商协议差异
# ============================================================
# buffer 把故障字拆成 _L / _H 两个 16 位通道，
# 32 位字 = (H << 16) | L，因此：
#   bit0..bit15  → 恒来自 _L 通道 → L 段
#   bit16..bit31 → 恒来自 _H 通道 → H 段
# 所有供应商共用这套布局，配置表里只需定义 bit → 代码/名称。
BIT_MIN = 0
BIT_MAX = 31
FAULT_BIT_MAX = 29          # bit30/bit31 是帧标识位，不承载故障
SEG_FLAG_CODES = {30: 'B30', 31: 'B31'}


def bit_segment(bit):
    """返回 bit 位所属的段：bit<16 → L，bit>=16 → H（与供应商无关）。"""
    try:
        b = int(bit)
    except (TypeError, ValueError):
        return 'L'
    return 'H' if b >= 16 else 'L'


def _fill_all_bits(bits):
    """把位表补齐到 bit0..bit31，未定义位写「预留」，bit30/31 写帧标识位。

    已存在的 0..31 之外的位置（如 SSB 的 32/33）原样保留，不静默丢弃。
    """
    full = {int(b): tuple(v) for b, v in (bits or {}).items()}
    for b in range(BIT_MIN, BIT_MAX + 1):
        if b in full:
            continue
        if b in SEG_FLAG_CODES:
            full[b] = (SEG_FLAG_CODES[b], '帧标识位', 'reserved')
        else:
            full[b] = ('Bit%02d' % b, '预留', 'reserved')
    return full

# ============================================================
# 供应商注册表（支持内置默认 + resources/vendor_faults.json 持久化覆盖）
# ============================================================
_VENDOR_LOCK = threading.RLock()
_CUSTOM_OVERRIDES = {}


def _build_spec(name, frame_mode, all_map, pending=None, h_map=None, frames=None):
    all_clean = {}
    for b, tup in (all_map or {}).items():
        bit = int(b)
        if bit > FAULT_BIT_MAX:
            continue            # bit30/31 是帧标识位，不承载故障
        code, desc, level = str(tup[0]), str(tup[1]), str(tup[2])
        all_clean[bit] = (code, desc, level)
    if h_map is not None:
        # 协议里独立 H 帧承载的位（如 SSB 的 bit0~3），与 L 帧同位号复用
        h_bits = {int(b): (str(t[0]), str(t[1]), str(t[2])) for b, t in h_map.items()}
        l_bits = dict(all_clean)
    else:
        l_bits = dict(all_clean)
        h_bits = {}             # 无独立 H 帧：H 帧不承载故障位（协议表 A.2/A.3）
    frames_clean = {
        '00': {},
        '01': dict(all_clean),
        '10': dict(h_bits),
        '11': {},
    }
    if isinstance(frames, dict):
        for fk in ('00', '01', '10', '11'):
            fmap = frames.get(fk)
            if isinstance(fmap, dict):
                frames_clean[fk] = {
                    int(b): (str(t[0]), str(t[1]), str(t[2]))
                    for b, t in fmap.items()
                    if 0 <= int(b) <= FAULT_BIT_MAX
                }
        if frames_clean['10']:
            h_bits = dict(frames_clean['10'])
    valid = {b: v for b, v in all_clean.items() if v[2] != 'reserved'}
    if pending is None:
        has_named = any(v[2] in ('trip', 'alarm') and v[1].strip() for v in valid.values())
        pending = not has_named
    return {
        'name': name,
        'frame_mode': frame_mode,
        'pending': bool(pending),
        'all': all_clean,
        'valid': valid,
        'l_bits': l_bits,
        'h_bits': h_bits,
        'h_map_sep': (h_map is not None) or bool(frames_clean['10']),
        'frames': frames_clean,
    }


_BUILTIN_VENDOR_FAULT_SPECS = {
    'sepe25': _build_spec('电力电子2.5代', 'l16h14', PFU_ALL, pending=False),
    'sungrow': _build_spec('阳光电源', 'l30', SUNGROW_ALL, pending=False),
    'ssb': _build_spec('SSB', 'ssb', SSB_ALL, pending=False, h_map=SSB_H_BITS),
    'gnxk': _build_spec('国能信控', 'l30', PENDING_BIT_MAP, pending=False),
    'dqfd': _build_spec('电气风电', 'l30', PENDING_BIT_MAP, pending=False),
}

VENDOR_FAULT_SPECS = {}


def _reload_vendor_specs():
    """从内置默认与 resources/vendor_faults.json 重建 VENDOR_FAULT_SPECS。"""
    VENDOR_FAULT_SPECS.clear()
    for k, sp in _BUILTIN_VENDOR_FAULT_SPECS.items():
        VENDOR_FAULT_SPECS[k] = _build_spec(
            sp['name'], sp['frame_mode'], sp['all'], pending=sp['pending'],
            h_map=sp['h_bits'] if sp.get('h_map_sep') else None,
        )
    _CUSTOM_OVERRIDES.clear()
    p = paths.VENDOR_FAULTS_FILE
    if os.path.isfile(p):
        try:
            with open(p, 'r', encoding='utf-8') as f:
                raw = json.load(f)
            if isinstance(raw, dict):
                for k, item in raw.items():
                    if not isinstance(item, dict):
                        continue
                    fm = item.get('frame_mode') or 'l30'
                    if fm not in ('l16h14', 'l30', 'ssb'):
                        fm = 'l30'
                    nm = str(item.get('name') or k).strip() or k
                    all_map = {}
                    for row in (item.get('bits') or []):
                        try:
                            b = int(row['bit'])
                        except (KeyError, TypeError, ValueError):
                            continue
                        code = str(row.get('code') or ('Bit%02d' % b)).strip() or ('Bit%02d' % b)
                        desc = str(row.get('desc') or '').strip()
                        level = str(row.get('level') or 'trip').strip()
                        if level not in ('trip', 'alarm', 'bit', 'reserved'):
                            level = 'trip'
                        all_map[b] = (code, desc, level)
                    _CUSTOM_OVERRIDES[k] = True
                    _bh = _BUILTIN_VENDOR_FAULT_SPECS.get(k)
                    _hm = _bh['h_bits'] if (_bh and _bh.get('h_map_sep')) else None
                    _frames = None
                    if isinstance(item.get('frames'), dict):
                        _frames = {}
                        for fk in ('00', '01', '10', '11'):
                            frows = item['frames'].get(fk)
                            if not isinstance(frows, list):
                                continue
                            fmap = {}
                            for row in frows:
                                try:
                                    b = int(row['bit'])
                                except (KeyError, TypeError, ValueError):
                                    continue
                                if b < 0 or b > FAULT_BIT_MAX:
                                    continue
                                fcode = str(row.get('code') or '').strip()
                                fdesc = str(row.get('desc') or '').strip()
                                flevel = str(row.get('level') or ('reserved' if not fcode and not fdesc else 'trip')).strip()
                                if flevel not in ('trip', 'alarm', 'bit', 'reserved'):
                                    flevel = 'trip'
                                if fcode or fdesc:
                                    fmap[b] = (fcode, fdesc, flevel)
                            _frames[fk] = fmap
                        if _frames.get('10'):
                            _hm = _frames['10']
                    VENDOR_FAULT_SPECS[k] = _build_spec(nm, fm, all_map, h_map=_hm, frames=_frames)
        except Exception as exc:
            logging.warning('加载供应商故障字配置失败 (%s): %s', p, exc)


_reload_vendor_specs()


def export_vendor_spec(key):
    """导出单个供应商故障字配置供前端编辑。"""
    with _VENDOR_LOCK:
        sp = VENDOR_FAULT_SPECS.get(key)
        if sp is None:
            return None
        fm = sp.get('frame_mode', 'l30')
        bits = []
        for b, (code, desc, level) in sorted(_fill_all_bits(sp['all']).items()):
            bits.append({
                'bit': int(b),
                'segment': bit_segment(b),
                'code': code,
                'desc': desc,
                'level': level,
            })
        # 独立 H 帧承载的位（SSB）：与 L 帧同位号复用，兼容旧字段
        h_bits = []
        if sp.get('h_map_sep'):
            for b, (code, desc, level) in sorted(sp.get('h_bits', {}).items()):
                h_bits.append({'bit': int(b), 'code': code, 'desc': desc, 'level': level})
        frames_out = {}
        sp_frames = sp.get('frames') or {}
        for fk in ('00', '01', '10', '11'):
            fmap = sp_frames.get(fk) or {}
            flist = []
            for b in range(BIT_MIN, FAULT_BIT_MAX + 1):
                if b in fmap:
                    fc, fd, fl = fmap[b]
                elif fk == '01':
                    fc, fd, fl = ('Bit%02d' % b, '预留', 'reserved')
                else:
                    fc, fd, fl = ('', '', 'reserved')
                flist.append({'bit': b, 'code': fc, 'desc': fd, 'level': fl})
            frames_out[fk] = flist
        return {
            'key': key,
            'name': sp['name'],
            'frame_mode': fm,
            'pending': bool(sp.get('pending')),
            'is_builtin': key in _BUILTIN_VENDOR_FAULT_SPECS,
            'is_customized': key in _CUSTOM_OVERRIDES,
            'bits': bits,
            'h_bits': h_bits,
            'frames': frames_out,
        }


def list_vendor_specs():
    """列出所有供应商故障字配置摘要。"""
    with _VENDOR_LOCK:
        out = []
        for k, sp in VENDOR_FAULT_SPECS.items():
            out.append({
                'key': k,
                'name': sp['name'],
                'frame_mode': sp.get('frame_mode', 'l30'),
                'pending': bool(sp.get('pending')),
                'valid_count': len(sp.get('valid', {})),
                'is_builtin': k in _BUILTIN_VENDOR_FAULT_SPECS,
                'is_customized': k in _CUSTOM_OVERRIDES,
            })
        return out


def _write_overrides_file(data):
    os.makedirs(os.path.dirname(paths.VENDOR_FAULTS_FILE), exist_ok=True)
    if not data:
        if os.path.isfile(paths.VENDOR_FAULTS_FILE):
            os.remove(paths.VENDOR_FAULTS_FILE)
        return
    tmp = paths.VENDOR_FAULTS_FILE + '.tmp'
    with open(tmp, 'w', encoding='utf-8') as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    os.replace(tmp, paths.VENDOR_FAULTS_FILE)


def _read_overrides_file():
    if os.path.isfile(paths.VENDOR_FAULTS_FILE):
        try:
            with open(paths.VENDOR_FAULTS_FILE, 'r', encoding='utf-8') as f:
                raw = json.load(f)
            if isinstance(raw, dict):
                return raw
        except Exception as exc:
            logging.warning('加载供应商故障字配置失败 (%s): %s', p, exc)
    return {}


def save_vendor_spec(key, name, frame_mode, bits, frames=None):
    """保存或更新供应商故障字解析表，并持久化到 resources/vendor_faults.json。"""
    clean_key = (key or '').strip()
    if not re.fullmatch(r'[A-Za-z0-9_-]{1,32}', clean_key):
        raise ValueError('供应商代号仅允许字母、数字、下划线和短横线（1~32字符）')
    fm = frame_mode if frame_mode in ('l16h14', 'l30', 'ssb') else 'l30'
    clean_name = (name or '').strip() or clean_key
    norm_bits = []
    seen_bits = set()
    # SSB 现有位表含 32/33，暂允许以兼容存量配置；其余供应商上限 31
    max_bit = 33 if fm == 'ssb' else BIT_MAX
    for row in (bits or []):
        b = int(row['bit'])
        if b < 0 or b > max_bit:
            raise ValueError('Bit 位超出范围 (0~%d): %d' % (max_bit, b))
        if b in seen_bits:
            raise ValueError('存在重复的 Bit 位: %d' % b)
        seen_bits.add(b)
        code = str(row.get('code') or ('Bit%02d' % b)).strip() or ('Bit%02d' % b)
        desc = str(row.get('desc') or '').strip()
        level = str(row.get('level') or 'trip').strip()
        if level not in ('trip', 'alarm', 'bit', 'reserved'):
            level = 'trip'
        norm_bits.append({'bit': b, 'code': code, 'desc': desc, 'level': level})
    norm_bits.sort(key=lambda r: r['bit'])

    norm_frames = None
    if isinstance(frames, dict):
        norm_frames = {}
        for fk in ('00', '01', '10', '11'):
            flist = []
            fseen = set()
            for row in (frames.get(fk) or []):
                b = int(row['bit'])
                if b < 0 or b > FAULT_BIT_MAX or b in fseen:
                    continue
                fseen.add(b)
                fc = str(row.get('code') or '').strip()
                fd = str(row.get('desc') or '').strip()
                fl = str(row.get('level') or ('reserved' if not fc and not fd else 'trip')).strip()
                if fl not in ('trip', 'alarm', 'bit', 'reserved'):
                    fl = 'trip'
                if fc or fd:
                    flist.append({'bit': b, 'code': fc, 'desc': fd, 'level': fl})
            flist.sort(key=lambda r: r['bit'])
            norm_frames[fk] = flist

    with _VENDOR_LOCK:
        data = _read_overrides_file()
        entry = {
            'name': clean_name,
            'frame_mode': fm,
            'bits': norm_bits,
        }
        if norm_frames is not None:
            entry['frames'] = norm_frames
        data[clean_key] = entry
        _write_overrides_file(data)
        _reload_vendor_specs()
    return export_vendor_spec(clean_key)


def reset_vendor_spec(key):
    """恢复内置供应商的默认故障字解析表，或删除自定义供应商。"""
    with _VENDOR_LOCK:
        data = _read_overrides_file()
        if key in data:
            del data[key]
            _write_overrides_file(data)
        _reload_vendor_specs()
    return export_vendor_spec(key)


# ============================================================
# 32 位故障字单帧与跨帧解码
# ============================================================
def decode_pfu32(word, vendor='sepe25'):
    """解码 32 位驱动器故障字（单帧，动态读取 VENDOR_FAULT_SPECS）。"""
    word = int(word) & 0xFFFFFFFF
    b31 = (word >> 31) & 1
    b30 = (word >> 30) & 1
    ftype = PFU_FRAME_TYPE.get((b31, b30), 'Rsv')
    lo16 = word & 0xFFFF
    hi16 = (word >> 16) & 0xFFFF

    vspec = VENDOR_FAULT_SPECS.get(vendor, VENDOR_FAULT_SPECS['sepe25'])
    fm = vspec.get('frame_mode', 'l30')
    l_map = vspec.get('l_bits', {})
    h_map = vspec.get('h_bits', {})
    all_map = vspec.get('all', {})
    is_pending = bool(vspec.get('pending'))

    faults = []
    batt_cap = None
    cabinet_hum = None

    if ftype == 'L':
        # L 帧一次带全故障位（电力电子 2.5 代：低16=L段、高14=H段；SSB：bit0~24+29）
        for bit in range(30):
            if (word >> bit) & 1:
                default_tup = ('Bit%02d' % bit, '', 'bit') if is_pending else ('B%02d' % bit, '未定义', 'reserved')
                code, desc, level = all_map.get(bit, default_tup)
                faults.append((bit, code, desc, level))
    elif ftype == 'H':
        # H 帧只承载 h_map 里的位（SSB 的 bit0~3）；其余协议 H 帧为空
        for bit in sorted(h_map):
            if (word >> bit) & 1:
                code, desc, level = h_map[bit]
                faults.append((bit, code, desc, level))
    elif ftype == 'Num':
        batt_cap = lo16
        cabinet_hum = hi16 & 0x3FFF

    return {
        'word': word,
        'frame_type': ftype,
        'frame_label': PFU_FRAME_LABEL.get(ftype, '未知'),
        'faults': faults,
        'batt_cap': batt_cap,
        'cabinet_hum': cabinet_hum,
        'raw_num': batt_cap,
    }


def _step_pfu_bits(bit_iter, present_fn, i, active, fault_state, bit_observed, min_miss):
    """更新一组故障位的连续区间与观测状态"""
    for bit in bit_iter:
        bit_observed[bit] = True
        if present_fn(bit):
            st = active.get(bit)
            if st is None:
                active[bit] = {'start': i, 'last': i, 'miss': 0}
            else:
                st['last'] = i
                st['miss'] = 0
        else:
            st = active.get(bit)
            if st is not None:
                st['miss'] += 1
                if st['miss'] >= min_miss:
                    fault_state.setdefault(bit, []).append((st['start'], st['last']))
                    del active[bit]


def decode_pfu_series(words, min_miss=2, vendor='sepe25'):
    """解码一串连续的 32 位故障字（跨帧还原）。"""
    words = [int(w) & 0xFFFFFFFF for w in words]
    n = len(words)

    frame_types = []
    fault_state = {}
    batt_cap = []
    cabinet_hum = []
    active = {}
    bit_observed = {}
    seen_frame_types = set()

    vspec = VENDOR_FAULT_SPECS.get(vendor, VENDOR_FAULT_SPECS['sepe25'])
    h_bits = vspec.get('h_bits', {})

    for i, w in enumerate(words):
        b31 = (w >> 31) & 1
        b30 = (w >> 30) & 1
        ftype = PFU_FRAME_TYPE.get((b31, b30), 'Rsv')
        frame_types.append(ftype)
        seen_frame_types.add(ftype)

        if ftype == 'L':
            _step_pfu_bits(
                range(30), lambda b: bool((w >> b) & 1),
                i, active, fault_state, bit_observed, min_miss)
        elif ftype == 'H':
            if h_bits:
                _step_pfu_bits(
                    sorted(h_bits), lambda b: bool((w >> b) & 1),
                    i, active, fault_state, bit_observed, min_miss)
        elif ftype == 'Num':
            batt_cap.append((i, w & 0xFFFF))
            cabinet_hum.append((i, (w >> 16) & 0x3FFF))
        else:
            continue

    for bit, st in active.items():
        fault_state.setdefault(bit, []).append((st['start'], n - 1))

    return {
        'fault_state': fault_state,
        'frame_types': frame_types,
        'batt_cap': batt_cap,
        'cabinet_hum': cabinet_hum,
        'bit_observed': bit_observed,
        'seen_frame_types': seen_frame_types,
    }


def pfu_summary(words, at_index=None, vendor='sepe25'):
    """汇总到某一帧为止仍然生效的故障。"""
    words = [int(w) & 0xFFFFFFFF for w in words]
    if at_index is None:
        at_index = len(words) - 1

    vspec = VENDOR_FAULT_SPECS.get(vendor, VENDOR_FAULT_SPECS['sepe25'])
    all_bits = vspec['all']
    h_bits = vspec.get('h_bits', {})
    active = {}
    batt_cap = None
    cabinet_hum = None

    for w in words[:at_index + 1]:
        b31 = (w >> 31) & 1
        b30 = (w >> 30) & 1
        ftype = PFU_FRAME_TYPE.get((b31, b30), 'Rsv')

        if ftype == 'L':
            for bit in range(30):
                k = ('L', bit)
                if (w >> bit) & 1:
                    code, desc, level = all_bits.get(bit, ('?', '未定义', 'reserved'))
                    active[k] = (bit, code, desc, level)
                else:
                    active.pop(k, None)
        elif ftype == 'H':
            # H 帧的位与 L 帧同位号复用，用独立命名空间区分
            for bit in sorted(h_bits):
                k = ('H', bit)
                if (w >> bit) & 1:
                    code, desc, level = h_bits[bit]
                    active[k] = (bit, code, desc, level)
                else:
                    active.pop(k, None)
        elif ftype == 'Num':
            batt_cap = w & 0xFFFF
            cabinet_hum = (w >> 16) & 0x3FFF

    items = sorted(active.values(), key=lambda x: (x[0], x[1]))
    return {
        'active': items,
        'tripped': any(x[3] == 'trip' for x in items),
        'batt_cap': batt_cap,
        'cabinet_hum': cabinet_hum,
    }
