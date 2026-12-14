# -*- coding: utf-8 -*-
"""
bit_tables_io.py —— 状态字 / 控制字位表与枚举表的可编辑存储

设计要点
--------
1. 内置定义仍写在 buffer_map.py（STATWORD_BITS / STATUS1_BITS / ...），
   本模块只在启动时把 resources/bit_tables.json 里的用户修改 **原地叠加** 到
   这些 dict 对象上。因为 BM.BIT_TABLES 与各常量指向同一对象，解码器
   （buffer_decoder / buffer_map.decode_word_bits）无需任何改动即可生效。
2. 「恢复默认」= 删除该表的覆盖记录，再写回内置快照，不会污染源码。
3. 位表按 bit0~bit15 全量编辑，但只有填了符号或含义的位才落库 ——
   解码器对未定义的位不做任何展开，与现状完全一致。

文件格式（resources/bit_tables.json）
------------------------------------
    {
      "version": 1,
      "bit_tables": {
        "STATUS1_BITS": {"0": ["STAT_Enpo", "驱动器正常工作使能信号"], ...}
      },
      "enum_tables": {}
    }
"""

import json
import os
import sys
import threading

import buffer_map as BM
import paths

_LOCK = threading.RLock()

# 位表/枚举表的中文标题与宽度（bit 数），仅用于前端展示
TABLE_META = {
    'STATWORD_BITS':      ('Pitch_StatWord',  '状态字（协议表12）',            16),
    'STATUS1_BITS':       ('PitchStatus1',    '状态字1（协议表13）',           16),
    'STATUS2_BITS':       ('PitchStatus2',    '状态字2（协议表15）',           16),
    'STATUS3_BITS':        ('PitchStatus3',    '状态字3（协议表17）',           16),
    'STATUS3_MANUFACTURE': ('PitchStatus3.Manufacture', '制造商编码 (bit13~15)', None),
    'SWITCH_DEVICE_BITS':  ('guPitSwitchDeviceState', '开关量设备状态（协议未定义具体位）', 16),
    'CTRLWORD1_BITS':      ('PitchCtrlWord1',  '控制字1（协议表5，主控→变桨）', 16),
    'CTRLWORD2_BITS':      ('gPitchCtrlWord2', '控制字2（协议表6）',            16),
    'CTRLWORD3_BITS':      ('PitchCtrlWord3',  '控制字3（协议表8）',            16),
}

# 侧栏展示顺序：状态字 → 控制字
TABLE_ORDER = [
    'STATWORD_BITS', 'STATUS1_BITS', 'STATUS2_BITS', 'STATUS3_BITS',
    'STATUS3_MANUFACTURE',
    'SWITCH_DEVICE_BITS',
    'CTRLWORD1_BITS', 'CTRLWORD2_BITS', 'CTRLWORD3_BITS',
]

# 内置快照（导入时抓取，供「恢复默认」使用）
_BUILTIN_BITS = {}
_BUILTIN_ENUMS = {}


def _snapshot_builtin():
    _BUILTIN_BITS.clear()
    _BUILTIN_ENUMS.clear()
    for name, tbl in BM.BIT_TABLES.items():
        _BUILTIN_BITS[name] = {
            int(b): (str(v[0]), str(v[1])) for b, v in tbl.items()
        }
    for name, tbl in BM.ENUM_TABLES.items():
        _BUILTIN_ENUMS[name] = {int(k): str(v) for k, v in tbl.items()}


def is_bit_table(name):
    return name in BM.BIT_TABLES


def is_enum_table(name):
    return name in BM.ENUM_TABLES


def table_kind(name):
    if is_bit_table(name):
        return 'bit'
    if is_enum_table(name):
        return 'enum'
    return None


# ---------------------------------------------------------------- 覆盖文件

def _read_file():
    p = paths.BIT_TABLES_FILE
    if not os.path.isfile(p):
        return {}
    try:
        with open(p, 'r', encoding='utf-8') as f:
            raw = json.load(f)
    except Exception as exc:
        print('[WARN] failed to parse %s: %s' % (p, exc), file=sys.stderr)
        return {}
    return raw if isinstance(raw, dict) else {}


def _write_file(data):
    p = paths.BIT_TABLES_FILE
    os.makedirs(os.path.dirname(p), exist_ok=True)
    empty = not (data.get('bit_tables') or data.get('enum_tables'))
    if empty:
        if os.path.isfile(p):
            os.remove(p)
        return
    data = dict(data)
    data['version'] = 1
    tmp = p + '.tmp'
    with open(tmp, 'w', encoding='utf-8') as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    os.replace(tmp, p)


def _normalize_bit_rows(raw):
    """把文件里的一条位表记录规整成 {bit: (sym, desc)}，非法项静默丢弃。"""
    out = {}
    if not isinstance(raw, dict):
        return out
    for k, v in raw.items():
        try:
            bit = int(k)
        except (TypeError, ValueError):
            continue
        if bit < 0 or bit > 15:
            continue
        if isinstance(v, (list, tuple)) and len(v) >= 2:
            sym, desc = str(v[0] or ''), str(v[1] or '')
        elif isinstance(v, dict):
            sym = str(v.get('sym') or '')
            desc = str(v.get('desc') or '')
        else:
            sym, desc = '', str(v or '')
        if not sym.strip() and not desc.strip():
            continue
        out[bit] = (sym.strip() or ('Bit%d' % bit), desc.strip())
    return out


def _normalize_enum_rows(raw):
    out = {}
    if not isinstance(raw, dict):
        return out
    for k, v in raw.items():
        try:
            val = int(k)
        except (TypeError, ValueError):
            continue
        label = str(v or '').strip()
        if label:
            out[val] = label
    return out


def _restore_builtin(name):
    """把某张表恢复为内置定义（原地 mutate，保持对象同一性）。"""
    if name in BM.BIT_TABLES:
        tbl = BM.BIT_TABLES[name]
        tbl.clear()
        tbl.update(dict(_BUILTIN_BITS.get(name, {})))
        return True
    if name in BM.ENUM_TABLES:
        tbl = BM.ENUM_TABLES[name]
        tbl.clear()
        tbl.update(dict(_BUILTIN_ENUMS.get(name, {})))
        return True
    return False


def _apply_overrides():
    """先全部还原为内置定义，再按覆盖文件逐表叠加。"""
    for name in BM.BIT_TABLES:
        _restore_builtin(name)
    for name in BM.ENUM_TABLES:
        _restore_builtin(name)

    raw = _read_file()
    for name, rows in (raw.get('bit_tables') or {}).items():
        if name not in BM.BIT_TABLES:
            continue
        clean = _normalize_bit_rows(rows)
        if clean:
            BM.BIT_TABLES[name].clear()
            BM.BIT_TABLES[name].update(clean)
    for name, rows in (raw.get('enum_tables') or {}).items():
        if name not in BM.ENUM_TABLES:
            continue
        clean = _normalize_enum_rows(rows)
        if clean:
            BM.ENUM_TABLES[name].clear()
            BM.ENUM_TABLES[name].update(clean)


# ---------------------------------------------------------------- 引用统计

def _usage_map():
    """统计每张位表/枚举表被哪些映射配置引用。"""
    out = {}
    for nm in paths.list_mapping_configs():
        p = os.path.join(paths.MAPPINGS_DIR, nm + '.json')
        try:
            with open(p, 'r', encoding='utf-8') as f:
                data = json.load(f)
        except Exception:
            continue
        if not isinstance(data, dict):
            continue
        for sec in ('axis_signals', 'global_signals', '其他', 'other'):
            for spec in (data.get(sec) or []):
                if not isinstance(spec, dict):
                    continue
                for field in ('bit_table', 'enum'):
                    ref = spec.get(field)
                    if ref:
                        out.setdefault(str(ref), set()).add(nm)
    return {k: sorted(v) for k, v in out.items()}


def _customized_set():
    raw = _read_file()
    keys = set((raw.get('bit_tables') or {}).keys())
    keys |= set((raw.get('enum_tables') or {}).keys())
    return keys


# ---------------------------------------------------------------- 对外接口

def list_tables():
    """返回全部位表/枚举表的摘要，供侧栏与选择器使用。"""
    with _LOCK:
        usage = _usage_map()
        custom = _customized_set()
        out = []
        for name in TABLE_ORDER:
            kind = table_kind(name)
            if kind is None:
                continue
            title, sub, width = TABLE_META.get(name, (name, '', 16))
            tbl = BM.BIT_TABLES[name] if kind == 'bit' else BM.ENUM_TABLES[name]
            out.append({
                'name': name,
                'kind': kind,
                'title': title,
                'sub': sub,
                'width': width,
                'count': len(tbl),
                'customized': name in custom,
                'usage': usage.get(name, []),
            })
        # 兜底：注册表里有但 TABLE_ORDER 漏掉的表也要能看到
        for name in list(BM.BIT_TABLES.keys()) + list(BM.ENUM_TABLES.keys()):
            if any(t['name'] == name for t in out):
                continue
            kind = table_kind(name)
            out.append({
                'name': name, 'kind': kind, 'title': name, 'sub': '',
                'width': 16 if kind == 'bit' else None,
                'count': len(BM.BIT_TABLES[name] if kind == 'bit' else BM.ENUM_TABLES[name]),
                'customized': name in custom,
                'usage': usage.get(name, []),
            })
        return out


def get_table(name):
    """返回单张表的完整内容。位表补齐 bit0~bit15 空行，枚举表按现有取值列出。"""
    with _LOCK:
        kind = table_kind(name)
        if kind is None:
            return None
        title, sub, width = TABLE_META.get(name, (name, '', 16 if kind == 'bit' else None))
        custom = _customized_set()
        rows = []
        if kind == 'bit':
            tbl = BM.BIT_TABLES[name]
            for bit in range(16):
                sym, desc = tbl.get(bit, ('', ''))
                rows.append({
                    'bit': bit,
                    'sym': sym,
                    'desc': desc,
                    'defined': bit in tbl,
                })
        else:
            tbl = BM.ENUM_TABLES[name]
            for val in sorted(tbl):
                rows.append({'bit': int(val), 'sym': '', 'desc': tbl[val], 'defined': True})
            # 末尾留一个空行便于新增取值（3位制造商编码上限为 7，已满则不再追加 8）
            nxt = (max(tbl) + 1) if tbl else 0
            if name != 'STATUS3_MANUFACTURE' or nxt <= 7:
                rows.append({'bit': int(nxt), 'sym': '', 'desc': '', 'defined': False})
        return {
            'name': name,
            'kind': kind,
            'title': title,
            'sub': sub,
            'width': width,
            'customized': name in custom,
            'usage': _usage_map().get(name, []),
            'rows': rows,
        }


def save_table(name, rows):
    """保存一张表。rows: [{bit, sym, desc}]；空行（无符号且无含义）直接丢弃。"""
    with _LOCK:
        kind = table_kind(name)
        if kind is None:
            raise ValueError('未知的位表: %s' % name)
        if not isinstance(rows, list):
            raise ValueError('rows 必须是数组')

        raw = _read_file()
        if kind == 'bit':
            clean = {}
            for row in rows:
                if not isinstance(row, dict):
                    continue
                try:
                    bit = int(row.get('bit'))
                except (TypeError, ValueError):
                    continue
                if bit < 0 or bit > 15:
                    raise ValueError('Bit 位必须在 0~15 之间（收到 %s）' % row.get('bit'))
                sym = str(row.get('sym') or '').strip()
                desc = str(row.get('desc') or '').strip()
                if not sym and not desc:
                    continue
                if bit in clean:
                    raise ValueError('Bit %d 重复定义' % bit)
                clean[bit] = (sym or ('Bit%d' % bit), desc)
            if not clean:
                raise ValueError('位表不能全部为空，至少保留一位定义')
            BM.BIT_TABLES[name].clear()
            BM.BIT_TABLES[name].update(clean)
            (raw.setdefault('bit_tables', {}))[name] = {
                str(b): [v[0], v[1]] for b, v in sorted(clean.items())
            }
        else:
            clean = {}
            for row in rows:
                if not isinstance(row, dict):
                    continue
                try:
                    val = int(row.get('bit'))
                except (TypeError, ValueError):
                    continue
                label = str(row.get('desc') or '').strip()
                if not label:
                    continue
                if val in clean:
                    raise ValueError('取值 %d 重复定义' % val)
                clean[val] = label
            if not clean:
                raise ValueError('枚举表不能全部为空，至少保留一项')
            BM.ENUM_TABLES[name].clear()
            BM.ENUM_TABLES[name].update(clean)
            (raw.setdefault('enum_tables', {}))[name] = {
                str(k): v for k, v in sorted(clean.items())
            }

        _write_file(raw)
        return get_table(name)


def reset_table(name):
    """删除该表的用户修改，恢复内置定义。"""
    with _LOCK:
        if table_kind(name) is None:
            return None
        raw = _read_file()
        for key in ('bit_tables', 'enum_tables'):
            sec = raw.get(key)
            if isinstance(sec, dict):
                sec.pop(name, None)
        _restore_builtin(name)
        _write_file(raw)
        return get_table(name)


_snapshot_builtin()
_apply_overrides()
