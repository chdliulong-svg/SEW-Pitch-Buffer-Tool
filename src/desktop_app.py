# -*- coding: utf-8 -*-
"""
desktop_app.py —— Buffer(.sec) 变桨数据分析工具 桌面版入口

依据通讯协议 FDJL-JS-56-V2，从主控 buffer 中提取全部变桨相关信号，
分轴1/2/3 展示，并支持多页面绘图。

与 CAN 版工具的区别:
    CAN 版  : 直接解析 PDO 报文（需要原始 CAN 日志）
    Buffer版: 解析主控已记录的 .sec 快照（本工具）

    buffer 中各字段完成度不同，故分三类处理：
      ① 主控已解析成物理量   → 直接取值
      ② 仍是原始状态字/控制字 → 按协议位定义拆位解码
      ③ 故障字 _L/_H          → 组合 32 位 + 2.5 代循环解码
"""

import os
import re
import sys
import json
import math
import traceback

# 保证 src 目录在 sys.path 中（无论从哪个工作目录启动）
_SRC_DIR = os.path.dirname(os.path.abspath(__file__))
if _SRC_DIR not in sys.path:
    sys.path.insert(0, _SRC_DIR)

import numpy as np
from PySide6.QtCore import Qt, QThread, Signal, QSize, QEvent
from PySide6.QtGui import (
    QAction, QColor, QBrush, QFont, QIcon, QPainter, QPainterPath, QPixmap,
)
from PySide6.QtWidgets import (
    QApplication, QMainWindow, QWidget, QVBoxLayout, QHBoxLayout,
    QTreeWidget, QTreeWidgetItem, QSplitter, QSplitterHandle, QLabel, QPushButton,
    QFileDialog, QMessageBox, QComboBox, QCheckBox, QTableWidget,
    QTableWidgetItem, QHeaderView, QProgressDialog, QGroupBox,
    QGridLayout, QStatusBar, QToolBar, QLineEdit, QAbstractItemView,
    QTabWidget, QTextEdit, QFrame, QSizePolicy, QDialog, QScrollArea,
    QListWidget, QMenu, QSpinBox, QStackedWidget,
)

import buffer_map as BM
import paths
import vendor_faults as VF
import bit_tables_io  # noqa: F401  导入即叠加 resources/bit_tables.json 的位表修改
from buffer_decoder import BufferDecoder, read_raw_table, read_sec_raw

APP_TITLE = paths.APP_TITLE

AXIS_COLORS = {1: '#2f81f7', 2: '#e5484d', 3: '#30a46c', 0: '#7d8b99'}

COLOR_FAULT_TRIG = '#f87171'
COLOR_FAULT_NODATA = '#7d8b99'
COLOR_FAULT_IDLE = '#d8e0e8'
COLOR_FAULT_AUX = '#79c0ff'
COLOR_PROTO_TEXT = '#c084fc'

FAULT_TREE_COLORS = {
    'dark': {
        'trig': '#f87171',
        'nodata': '#7d8b99',
        'idle': '#d8e0e8',
        'aux': '#79c0ff',
        'proto': '#c084fc',
        'other': '#e3b341',
        'muted': '#7d8b99',
        'plotted_fg': '#30a46c',
    },
    'light': {
        'trig': '#dc2626',
        'nodata': '#94a3b8',
        'idle': '#1e293b',
        'aux': '#4a6785',
        'proto': '#7e22ce',
        'other': '#b45309',
        'muted': '#64748b',
        'plotted_fg': '#15803d',
    },
}

# 信号树分组显示顺序：与 Web 版 /api/signals 的 order 保持一致
GROUP_ORDER = ['ctrl', 'setpoint', 'analog', 'temp', 'imu',
               'state', 'fault', 'device', 'other']

# 状态徽标配色（支持 dark / light 双主题）
BADGE_CSS = {
    'good': ('QLabel{background:rgba(48,164,108,0.16);color:#4cc38a;'
             'border:1px solid rgba(48,164,108,0.45);border-radius:4px;'
             'padding:2px 7px;font-size:11px;font-weight:bold;}'),
    'warn': ('QLabel{background:rgba(245,165,36,0.16);color:#f5a524;'
             'border:1px solid rgba(245,165,36,0.45);border-radius:4px;'
             'padding:2px 7px;font-size:11px;font-weight:bold;}'),
    'bad':  ('QLabel{background:rgba(229,72,77,0.18);color:#f87171;'
             'border:1px solid rgba(229,72,77,0.45);border-radius:4px;'
             'padding:2px 7px;font-size:11px;font-weight:bold;}'),
    'dim':  ('QLabel{background:#1e262f;color:#7d8b99;'
             'border:1px solid #2a3540;border-radius:4px;'
             'padding:2px 7px;font-size:11px;font-weight:bold;}'),
}

BADGE_THEMES = {
    'dark': BADGE_CSS,
    'light': {
        'good': ('QLabel{background:#dcfce7;color:#15803d;'
                 'border:1px solid #86efac;border-radius:4px;'
                 'padding:2px 7px;font-size:11px;font-weight:bold;}'),
        'warn': ('QLabel{background:#fef3c7;color:#b45309;'
                 'border:1px solid #fcd34d;border-radius:4px;'
                 'padding:2px 7px;font-size:11px;font-weight:bold;}'),
        'bad':  ('QLabel{background:#fee2e2;color:#b91c1c;'
                 'border:1px solid #fca5a5;border-radius:4px;'
                 'padding:2px 7px;font-size:11px;font-weight:bold;}'),
        'dim':  ('QLabel{background:#f1f5f9;color:#64748b;'
                 'border:1px solid #cbd5e1;border-radius:4px;'
                 'padding:2px 7px;font-size:11px;font-weight:bold;}'),
    },
}


def _badge_css(key, theme='dark'):
    return BADGE_THEMES.get('light' if theme == 'light' else 'dark', BADGE_CSS).get(key, '')


def _pill_btn_css(theme='dark'):
    if theme == 'light':
        return (
            'QPushButton{background:#f1f5f9;border:1px solid #cbd5e1;border-radius:10px;'
            'padding:2px 7px;font-size:11px;color:#475569;}'
            'QPushButton:hover{color:#0f172a;border-color:#94a3b8;background:#e2e8f0;}'
            'QPushButton:checked{background:rgba(37,99,235,0.12);border-color:#2563eb;'
            'color:#1d4ed8;font-weight:bold;}'
        )
    return (
        'QPushButton{background:#1e262f;border:1px solid #2a3540;border-radius:10px;'
        'padding:2px 7px;font-size:11px;color:#7d8b99;}'
        'QPushButton:hover{color:#d8e0e8;border-color:#3d4d5c;}'
        'QPushButton:checked{background:rgba(47,129,247,0.18);border-color:#2f81f7;'
        'color:#79c0ff;font-weight:bold;}'
    )


def _prefs_path():
    return os.path.join(os.path.expanduser('~'), '.pitch_analyzer_prefs.json')


def _load_prefs():
    p = _prefs_path()
    try:
        if os.path.isfile(p):
            with open(p, 'r', encoding='utf-8') as f:
                data = json.load(f)
            return data if isinstance(data, dict) else {}
    except Exception:
        pass
    return {}


def _save_prefs(updates):
    p = _prefs_path()
    try:
        cur = _load_prefs()
        cur.update(updates or {})
        with open(p, 'w', encoding='utf-8') as f:
            json.dump(cur, f, ensure_ascii=False, indent=2)
    except Exception:
        pass


def _make_theme_icon(kind, color='#d8e0e8'):
    """绘制 Antigravity 风格月亮/太阳矢量图标，避免 Windows 字体缺字方框。"""
    pm = QPixmap(14, 14)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    col = QColor(color)
    if kind == 'dark':
        outer = QPainterPath()
        outer.addEllipse(2.0, 1.5, 10.0, 10.5)
        cut = QPainterPath()
        cut.addEllipse(5.5, 0.5, 8.5, 9.0)
        crescent = outer.subtracted(cut)
        p.setPen(Qt.NoPen)
        p.setBrush(col)
        p.drawPath(crescent)
    else:
        from PySide6.QtGui import QPen
        pen = QPen(col, 1.4, Qt.SolidLine, Qt.RoundCap)
        p.setPen(pen)
        p.setBrush(Qt.NoBrush)
        p.drawEllipse(4, 4, 6, 6)
        for dx1, dy1, dx2, dy2 in (
            (7, 1, 7, 2.5), (7, 11.5, 7, 13),
            (1, 7, 2.5, 7), (11.5, 7, 13, 7),
            (2.8, 2.8, 3.9, 3.9), (10.1, 10.1, 11.2, 11.2),
            (11.2, 2.8, 10.1, 3.9), (3.9, 10.1, 2.8, 11.2),
        ):
            p.drawLine(int(round(dx1)), int(round(dy1)),
                       int(round(dx2)), int(round(dy2)))
    p.end()
    return QIcon(pm)

# 供应商下拉选项（顺序与协议代号 0..4 一致）
VENDOR_CHOICES = [
    ('sepe25', '0 - 电力电子 2.5代'),
    ('sungrow', '1 - 阳光电源 SPD'),
    ('ssb', '2 - SSB'),
    ('gnxk', '3 - 国能信控 (解析待定)'),
    ('dqfd', '4 - 电气风电 (解析待定)'),
]


def _make_alert_icon():
    """绘制与 Web .tab-alert 一致的红色圆角感叹号图标"""
    pm = QPixmap(14, 14)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    p.setBrush(QColor('#dc2626'))
    p.setPen(Qt.NoPen)
    p.drawRoundedRect(1, 1, 12, 12, 6, 6)
    p.setPen(QColor('#ffffff'))
    f = p.font()
    f.setBold(True)
    f.setPixelSize(10)
    p.setFont(f)
    p.drawText(pm.rect(), Qt.AlignCenter, '!')
    p.end()
    return QIcon(pm)


def axis_tag(a):
    """轴/节点显示名。axis=0 是主控自有的整机·安全链·控制字信号，不属于任何一支轴。"""
    if a is None:
        return '—'
    if a == -1:
        return '一致性'
    return '轴%d' % a if a else '主控'


def statword_mode_of(res, axis, idx):
    """
    取某轴某行样本的运行模式（Pitch_StatWord 位定义）。

    共享解码层已不再生成 `guPit_StatWord[i]_mode` 字符串信号（Web 版同样
    直接由原始字解码），因此这里统一按 STATWORD_MODE_BITS 现场解析。
    """
    if res is None or idx is None:
        return '—'
    sig = res.axes.get(axis, {}).get('guPit_StatWord[%d]_raw' % (axis - 1))
    if sig is None or sig.v is None or idx >= len(sig.v):
        return '—'
    val = sig.v[idx]
    if not np.isfinite(val):
        return '—'
    w = int(val)
    for bit, name in BM.STATWORD_MODE_BITS:
        if (w >> bit) & 1:
            return name
    return '未知'


def axis_vendor_info(res, axis):
    """
    取该轴实际使用的故障字解析协议信息。

    返回 dict(vendor, vendorKey, override, pending, hasL, hasH, hasNum)
    优先使用解码层写入 res.meta['pfu_coverage'] 的结果（含自动识别结论），
    缺失时退回 sepe25 默认值。
    """
    cov = (res.meta.get('pfu_coverage', {}) if res is not None else {}).get(axis, {})
    key = cov.get('vendorKey') or 'sepe25'
    spec = VF.VENDOR_FAULT_SPECS.get(key) or {}
    return {
        'vendor': cov.get('vendor') or spec.get('name', '电力电子2.5代'),
        'vendorKey': key,
        'override': cov.get('overrideVendor') or '',
        'pending': bool(cov.get('pending', spec.get('pending', False))),
        'hasL': bool(cov.get('hasL', True)),
        'hasH': bool(cov.get('hasH', True)),
        'hasNum': bool(cov.get('hasNum', False)),
        'frameMode': spec.get('frame_mode', 'l30'),
    }


def decode_frame_desktop(word, vendor_key):
    """桌面版帧解析：直接转发共用模块 VF.decode_pfu32。

    说明：此前这里曾对 l16h14 的独立 H 帧做「补齐 bit16~29」补丁，
    那是基于错误前提——电力电子 2.5 代(协议 A.3)的 H 段 bit16~29
    本就是在 **L 帧**中从高 16 位解出的（vendor_faults.py 的 l16h14
    分支在 ftype=='L' 时同时解低16位 L 段与高16位 H 段），独立 H 帧
    不是该协议的故障位载体（仅 SSB 用独立 H 帧承载 bit30~33）。
    实测所有样本帧类型均为 L/Rsv，无独立 H 帧。故撤掉补丁，
    桌面与 Web 统一走共用模块，避免误解出并不存在的 H 帧故障。
    """
    return VF.decode_pfu32(word, vendor_key)


def trigger_index_of(res):
    """从 meta['trigger']（形如 'ErrorPoint:1541,TotalLines:3083'）解析触发行号。"""
    txt = str((res.meta or {}).get('trigger') or '')
    for part in txt.split(','):
        if ':' in part:
            k, _, v = part.partition(':')
            if k.strip().lower() in ('errorpoint', 'trigger', 'triggerindex'):
                try:
                    return int(v.strip())
                except ValueError:
                    pass
    return None


def fault_bits_of(res, axis):
    """该轴「故障位」信号列表 [(key, sig)]（排除原始字/计数/容量等辅助信号）"""
    out = []
    for k, s in (res.axes.get(axis, {}) or {}).items():
        if s.group == 'fault' and _is_fault_bit(s):
            out.append((k, s))
    return out


def normalize_axis_key(key):
    """
    把带轴编号的通道名归一化，使三轴对应通道得到同一个签名。

    buffer 里三轴的通道名各自带轴索引，例如：
        gPitPosEnc1[0] / gPitPosEnc1[1] / gPitPosEnc1[2]
        gPitch1DCBusVoltage / gPitch2DCBusVoltage / gPitch3DCBusVoltage
        guPit_StatWord[0].bit3_EMERGENCY_2  → ...
    因此「同一 key 在三个轴都存在」永远不成立，三轴对比必须按签名匹配。
    """
    if not key:
        return key
    s = key
    # gPitPosEnc1[0] → gPitPosEnc1[]      （方括号内的轴索引 → 0）
    s = re.sub(r'\[[0-9]+\]', '[]', s)
    # gPitch1DCBusVoltage → gPitch#DCBusVoltage
    s = re.sub(r'(?<=gPitch)[0-9](?=[A-Za-z])', '#', s)
    # gAxis1BattCap → gAxis#BattCap
    s = re.sub(r'(?<=gAxis)[0-9](?=[A-Za-z])', '#', s)
    # gDriverErrWord1_L → gDriverErrWord#_L
    s = re.sub(r'(?<=gDriverErrWord)[0-9](?=_)', '#', s)
    # PFU32_1_bit12_L1000 → PFU32_#_bit12_L1000
    s = re.sub(r'(?<=PFU32_)[0-9](?=_)', '#', s)
    return s


def find_counterpart_keys(res, key, axis_from):
    """
    给定某轴的信号 key，找出三轴上语义对应的通道，返回 {axis: key}。

    优先用归一化签名匹配；匹配不到再退回原名（主控信号/跨轴同名通道）。
    """
    target = normalize_axis_key(key)
    out = {}
    for a in (1, 2, 3):
        sigs = res.axes.get(a) or {}
        # 1) 原 key 直接命中
        if key in sigs:
            out[a] = key
            continue
        # 2) 按归一化签名匹配
        for k in sigs:
            if normalize_axis_key(k) == target:
                out[a] = k
                break
    return out


def _is_fault_bit(sig):
    """该信号是否为"故障位"（0/1 型，带故障码），区别于原始字/计数等辅助信号"""
    meta = sig.meta or {}
    return bool(meta.get('code')) and meta.get('level') is not None


def _is_triggered(sig):
    """
    判断一个故障位是否"触发过"（记录期内该 bit 曾为 TRUE）。
    非故障位信号（原始字、计数、容量等）一律视为未触发。
    """
    if not _is_fault_bit(sig):
        return False
    try:
        v = sig.v
    except AttributeError:
        return False
    if v is None or len(v) == 0:
        return False
    if not isinstance(v, np.ndarray) or v.dtype.kind not in 'fiu':
        return False
    return bool(np.any(v > 0))


def _is_no_data(sig):
    """
    该故障位是否"无数据"——即其所属段(L/H)在整个记录期内从未出现对应帧。

    此时曲线恒为 0，但语义是"没有观测机会"，而不是"观测到无故障"。
    buffer 实测常见情形：只有 L 帧、H 段通道恒为 0x8000。
    """
    if not _is_fault_bit(sig):
        return False
    meta = sig.meta or {}
    return meta.get('observed') is False


def _sig_changed(sig):
    """
    该信号在记录期内是否发生过变化（对应 Web 版信号树的「有变化」筛选）。

    字符串型（运行模式、帧类型）按逐行比较；数值型先剔除 NaN 占位行，
    再判断相邻样本是否存在差异。恒为 0 的故障位/未使能通道返回 False。
    """
    v = getattr(sig, 'v', None)
    if v is None or len(v) < 2:
        return False
    if isinstance(v, np.ndarray) and v.dtype.kind in ('U', 'O'):
        prev = None
        for x in v:
            if prev is not None and x != prev:
                return True
            prev = x
        return False
    a = np.asarray(v, dtype=np.float64)
    a = a[np.isfinite(a)]
    if a.size < 2:
        return False
    return bool(np.any(a[1:] != a[:-1]))


# ============================================================
# 后台解码线程
# ============================================================
class DecodeThread(QThread):
    ok = Signal(object)
    fail = Signal(str)

    def __init__(self, path, map_path=None, mapping_config=None,
                 vendor=None, parent=None):
        super().__init__(parent)
        self.path = path
        self.map_path = map_path
        self.mapping_config = mapping_config
        self.vendor = vendor

    def run(self):
        try:
            dec = BufferDecoder(self.map_path, self.mapping_config)
            self.ok.emit(dec.decode(self.path, vendor=self.vendor))
        except Exception:
            self.fail.emit(traceback.format_exc())


# ============================================================
# 信号树
# ============================================================
class BufferTree(QWidget):
    activated = Signal(object, bool)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._theme = 'dark'
        self.result = None
        self._roots = {}
        self._filter_cat = 'all'
        self._plotted_keys = set()
        self.setMinimumWidth(200)
        self.setObjectName('treeCard')
        self.setStyleSheet('QWidget#treeCard{background:#171d24;}')
        self._build()

    def _build(self):
        lay = QVBoxLayout(self)
        lay.setContentsMargins(4, 4, 4, 4)
        lay.setSpacing(4)

        top = QHBoxLayout()
        top.addWidget(QLabel('过滤:'))
        self.edit = QLineEdit()
        self.edit.setPlaceholderText('变量名 / 中文名 / 故障码 关键字…')
        self.edit.textChanged.connect(lambda _t: self._apply_filter())
        top.addWidget(self.edit, 1)
        lay.addLayout(top)

        pills = QGridLayout()
        pills.setSpacing(3)
        self._pill_btns = {}
        pill_defs = (
            ('all', '全部', ''),
            ('fired', '❗已触发', '只看记录期内触发过的故障位'),
            ('changed', '有变化', '只看记录期内发生过变化的信号/bit'),
            ('analog', '模拟量', '模拟量 + 给定值 + 温度 + IMU'),
            ('discrete', '状态·故障', '状态量 + 故障位 + 控制字'),
            ('vortex', '抗涡激', '抗涡激相关的控制指令与状态信号'),
            ('typhoon', '抗大风', '台风/抗大风相关的控制指令与状态信号'),
            ('plotted', '已绘', '只看已经画到图上的信号'),
        )
        for idx, (cat, txt, tip) in enumerate(pill_defs):
            pb = QPushButton(txt)
            pb.setCheckable(True)
            pb.setChecked(cat == 'all')
            if tip:
                pb.setToolTip(tip)
            pb.setStyleSheet(_pill_btn_css(self._theme))
            pb.clicked.connect(lambda _=False, c=cat: self.set_filter_category(c))
            pills.addWidget(pb, idx // 4, idx % 4)
            self._pill_btns[cat] = pb
        lay.addLayout(pills)

        self.tree = QTreeWidget()
        self.tree.setHeaderLabels(['信号', '单位', '类型'])
        self.tree.setColumnWidth(0, 250)
        self.tree.setColumnWidth(1, 52)
        self.tree.setAlternatingRowColors(True)
        self.tree.setSelectionMode(QAbstractItemView.ExtendedSelection)
        self.tree.setContextMenuPolicy(Qt.CustomContextMenu)
        self.tree.customContextMenuRequested.connect(self._on_tree_context_menu)
        self.tree.itemDoubleClicked.connect(self._dbl)
        self.tree.itemSelectionChanged.connect(self._on_sel_changed)
        lay.addWidget(self.tree, 1)

        foot = QGridLayout()
        foot.setSpacing(4)
        b1 = QPushButton('画三轴位置')
        b1.clicked.connect(self._plot_pos)
        foot.addWidget(b1, 0, 0)
        b_spd = QPushButton('画三轴速度')
        b_spd.clicked.connect(self._plot_spd)
        foot.addWidget(b_spd, 0, 1)
        b2 = QPushButton('画三轴电流')
        b2.clicked.connect(self._plot_cur)
        foot.addWidget(b2, 1, 0)
        b_bus = QPushButton('画三轴母线电压')
        b_bus.clicked.connect(self._plot_bus)
        foot.addWidget(b_bus, 1, 1)
        b_ver = QPushButton('三轴版本号')
        b_ver.setToolTip('三轴变桨程序版本号同图对比（gsPitchVersion / 2 / 3）')
        b_ver.clicked.connect(self._plot_ver)
        foot.addWidget(b_ver, 2, 0)
        b_type = QPushButton('三轴机型代号')
        b_type.setToolTip('三轴机型代号同图对比（AI_Pitch_Pit{1,2,3}TypeCode）')
        b_type.clicked.connect(self._plot_type)
        foot.addWidget(b_type, 2, 1)
        b3 = QPushButton('三轴对比')
        b3.setToolTip('选中的信号在三轴上同图对比（未选中时弹出常用对比预设）')
        b3.clicked.connect(self._plot_compare)
        self.btn_compare = b3
        foot.addWidget(b3, 3, 0)

        self.chk_add = QCheckBox('双击追加到当前页')
        self.chk_add.setChecked(True)
        foot.addWidget(self.chk_add, 3, 1)
        lay.addLayout(foot)

        self.tree.setToolTip('双击=作图（Ctrl+双击=新页面）')

    # ---------- 填充树 ----------
    def set_result(self, res):
        self.result = res
        self.tree.clear()
        self._roots = {}

        ftc = FAULT_TREE_COLORS['light' if self._theme == 'light' else 'dark']
        # 分组顺序与显示名：优先用本次解码所用映射配置的 groups
        try:
            _mcfg = BM.load_mapping_config((res.meta or {}).get('mapping_config') or None)
            _grp_axis = BM.group_ids(_mcfg, 'axis')
            _grp_glob = BM.group_ids(_mcfg, 'global')
            _grp_labels = BM.group_labels(_mcfg)
        except Exception:
            _grp_axis = _grp_glob = list(GROUP_ORDER)
            _grp_labels = dict(BM.GROUP_LABEL)
        for axis in (1, 2, 3, 0):
            sigs = res.axes.get(axis, {})
            if not sigs:
                continue
            root = QTreeWidgetItem(self.tree)
            root.setText(0, '%s  (%d 信号)' % (axis_tag(axis), len(sigs)))
            f = root.font(0)
            f.setBold(True)
            root.setFont(0, f)
            root.setForeground(0, QBrush(QColor(AXIS_COLORS[axis])))

            # 分组（顺序与显示名取自映射配置的 groups，未配置时回落到 GROUP_ORDER）
            groups = {}
            for k, s in sigs.items():
                groups.setdefault(s.group, []).append((k, s))
            _base = _grp_glob if axis == 0 else _grp_axis
            _extra = [g for g in groups if g not in _base]
            _grp_seq = list(_base) + sorted(_extra)

            vinfo = axis_vendor_info(res, axis) if axis in (1, 2, 3) else None
            for g in _grp_seq:
                lst = groups.get(g, [])
                if not lst:
                    continue
                gnode = QTreeWidgetItem(root)
                glabel = _grp_labels.get(g, g)
                if g == 'fault':
                    # 只统计"故障位"中真正触发过的
                    bit_items = [(k, s) for k, s in lst if _is_fault_bit(s)]
                    n_trig = sum(1 for _, s in bit_items if _is_triggered(s))
                    n_nodata = sum(1 for _, s in bit_items if _is_no_data(s))
                    # 组标题带供应商，避免"换了协议但看不出区别"
                    if vinfo:
                        glabel = '%s · %s' % (glabel, vinfo['vendor'])
                    if bit_items:
                        if n_nodata:
                            glabel = '%s (%d 触发 / %d，其中 %d 无数据)' % (
                                glabel, n_trig, len(bit_items), n_nodata)
                        else:
                            glabel = '%s (%d 触发 / %d)' % (
                                glabel, n_trig, len(bit_items))
                        gnode.setForeground(
                            0, QBrush(QColor(ftc['trig'] if n_trig else ftc['muted'])))
                    else:
                        # 本组只有辅助信号（如帧类型）
                        glabel = '%s (%d)' % (glabel, len(lst))
                        gnode.setForeground(0, QBrush(QColor(ftc['muted'])))
                    gnode.setText(0, glabel)
                    gnode.setData(0, Qt.UserRole + 1, {'kind': 'fault_group', 'has_trig': bool(bit_items and n_trig)})
                    bold = gnode.font(0)
                    bold.setBold(True)
                    gnode.setFont(0, bold)
                    if vinfo and vinfo['pending']:
                        gnode.setToolTip(
                            0, '供应商「%s」的故障位定义尚未补齐，仅按位号显示'
                               % vinfo['vendor'])
                elif g == 'other':
                    # 通讯协议里没有的变量：来自映射配置的补充项，单独标注
                    gnode.setText(0, '%s (%d)' % (glabel, len(lst)))
                    gnode.setForeground(0, QBrush(QColor(ftc['other'])))
                    gnode.setData(0, Qt.UserRole + 1, {'kind': 'other_group'})
                    bold = gnode.font(0)
                    bold.setBold(True)
                    gnode.setFont(0, bold)
                    gnode.setToolTip(0, '通讯协议未定义的变量，由映射配置补充采集')
                else:
                    gnode.setText(0, '%s (%d)' % (glabel, len(lst)))
                    bold = gnode.font(0)
                    bold.setBold(True)
                    gnode.setFont(0, bold)

                for k, s in sorted(lst, key=lambda x: x[0]):
                    node = QTreeWidgetItem(gnode)
                    lab = s.label
                    node_style = 'normal'

                    if s.group == 'fault':
                        if _is_fault_bit(s):
                            if _is_triggered(s):
                                # 触发过 → ❗ + 红色加粗
                                lab = '❗ ' + lab
                                node.setText(0, lab)
                                node.setForeground(0, QBrush(QColor(ftc['trig'])))
                                node_style = 'fault_trig'
                                f = node.font(0)
                                f.setBold(True)
                                node.setFont(0, f)
                            elif _is_no_data(s):
                                # 该段(L/H)整个记录期无对应帧 → 恒0 属"无数据"，
                                # 不能与"确有帧且未触发"等同，用灰色+⊘ 区分
                                lab = '⊘ ' + lab + '  (无数据)'
                                node.setText(0, lab)
                                node.setForeground(0, QBrush(QColor(ftc['nodata'])))
                                node_style = 'fault_nodata'
                                node.setToolTip(0, '记录期内该段(%s)未出现对应故障字帧，'
                                                   '恒为0不代表无故障'
                                                   % s.meta.get('segment', '?'))
                            else:
                                node.setText(0, lab)
                                node.setForeground(0, QBrush(QColor(ftc['idle'])))
                                node_style = 'fault_idle'
                        else:
                            # 辅助信号（原始字/计数/容量/湿度）：灰蓝，不加叹号
                            node.setText(0, lab)
                            node.setForeground(0, QBrush(QColor(ftc['aux'])))
                            node_style = 'fault_aux'
                    else:
                        node.setText(0, lab)
                        if s.source == 'proto':
                            node.setForeground(0, QBrush(QColor(ftc['proto'])))
                            node_style = 'proto'

                    node.setText(1, s.unit)
                    node.setText(2, BM.SOURCE_LABEL.get(s.source, s.source))
                    changed = _sig_changed(s)
                    node.setData(0, Qt.UserRole, dict(
                        key=k, axis=axis, group=s.group,
                        label=s.label, unit=s.unit, source=s.source,
                        changed=changed, node_style=node_style,
                        triggered=(s.group == 'fault' and _is_fault_bit(s) and _is_triggered(s))))

            root.setExpanded(axis == 1)
            self._roots[axis] = root
        self._on_sel_changed()
        self._apply_filter()

    def set_filter_category(self, cat):
        self._filter_cat = cat or 'all'
        for k, pb in self._pill_btns.items():
            pb.setChecked(k == self._filter_cat)
        self._apply_filter()

    def set_theme(self, theme):
        self._theme = 'light' if theme == 'light' else 'dark'
        bg = '#ffffff' if self._theme == 'light' else '#171d24'
        self.setStyleSheet('QWidget#treeCard{background:%s;}' % bg)
        pill_css = _pill_btn_css(self._theme)
        for pb in self._pill_btns.values():
            pb.setStyleSheet(pill_css)
        ftc = FAULT_TREE_COLORS[self._theme]
        style_map = {
            'fault_trig': ftc['trig'],
            'fault_nodata': ftc['nodata'],
            'fault_idle': ftc['idle'],
            'fault_aux': ftc['aux'],
            'proto': ftc['proto'],
        }

        def _recolor(node):
            gmeta = node.data(0, Qt.UserRole + 1)
            if isinstance(gmeta, dict):
                if gmeta.get('kind') == 'fault_group':
                    node.setForeground(
                        0, QBrush(QColor(ftc['trig'] if gmeta.get('has_trig') else ftc['muted'])))
                elif gmeta.get('kind') == 'other_group':
                    node.setForeground(0, QBrush(QColor(ftc['other'])))
            meta = node.data(0, Qt.UserRole)
            if isinstance(meta, dict):
                ns = meta.get('node_style', 'normal')
                if ns in style_map:
                    node.setForeground(0, QBrush(QColor(style_map[ns])))
                else:
                    node.setForeground(0, QBrush())
            for i in range(node.childCount()):
                _recolor(node.child(i))

        for root in self._roots.values():
            _recolor(root)
        self._refresh_plotted_markers()

    def set_plotted_keys(self, keys):
        self._plotted_keys = set(keys or ())
        self._refresh_plotted_markers()
        if self._filter_cat == 'plotted':
            self._apply_filter()

    def _refresh_plotted_markers(self):
        is_light = (self._theme == 'light')
        bg_hit = QBrush(QColor(22, 163, 74, 24) if is_light else QColor(48, 164, 108, 34))
        bg_clr = QBrush()
        ftc = FAULT_TREE_COLORS['light' if is_light else 'dark']
        fg_hit = QBrush(QColor(ftc['plotted_fg']))
        fg_dim = QBrush(QColor(ftc['muted']))

        def _walk(node):
            meta = node.data(0, Qt.UserRole)
            if meta is not None:
                k = meta.get('key', '')
                ax = meta.get('axis', 0)
                hit = ((k + ('@%d' % ax)) in self._plotted_keys) or (k in self._plotted_keys)
                src = BM.SOURCE_LABEL.get(meta.get('source', ''), meta.get('source', ''))
                for col in (0, 1, 2):
                    node.setBackground(col, bg_hit if hit else bg_clr)
                node.setText(2, ('● ' + src) if hit else src)
                node.setForeground(2, fg_hit if hit else fg_dim)
                return
            for i in range(node.childCount()):
                _walk(node.child(i))

        for root in self._roots.values():
            _walk(root)

    def _on_sel_changed(self):
        sel = self._sel()
        if not hasattr(self, 'btn_compare'):
            return
        if sel:
            lbl = sel[0].get('label', '')
            short = (lbl[:6] + '…') if len(lbl) > 6 else lbl
            self.btn_compare.setText('三轴对比·' + short)
            self.btn_compare.setToolTip('对「%s」在轴1/2/3上同图对比' % lbl)
        else:
            self.btn_compare.setText('三轴对比')
            self.btn_compare.setToolTip('请先在上方选中信号（可多选），点此画三轴同图对比')

    def _apply_filter(self, text=None):
        if text is None:
            text = self.edit.text()
        text = str(text).strip().lower()
        for root in self._roots.values():
            self._filter(root, text)

    def _match_cat(self, meta):
        cat = self._filter_cat
        if not cat or cat == 'all':
            return True
        if cat == 'fired':
            return bool(meta.get('triggered'))
        if cat == 'changed':
            return bool(meta.get('changed'))
        if cat == 'plotted':
            k = meta.get('key', '')
            ax = meta.get('axis', 0)
            return ((k + ('@%d' % ax)) in self._plotted_keys) or (k in self._plotted_keys)
        g = meta.get('group', '')
        if cat == 'analog':
            return g in ('analog', 'setpoint', 'temp', 'imu')
        if cat == 'discrete':
            return g in ('state', 'fault', 'ctrl')
        if cat in ('vortex', 'typhoon'):
            if g not in ('ctrl', 'state', 'fault'):
                return False
            hay = ('%s %s' % (meta.get('key', ''), meta.get('label', ''))).lower()
            if cat == 'vortex':
                return ('antivortex' in hay) or ('抗涡' in hay)
            return ('typhoon' in hay) or ('台风' in hay) or ('抗大风' in hay)
        return True

    def _filter(self, node, text):
        meta = node.data(0, Qt.UserRole)
        leaf = meta is not None
        if leaf:
            own_txt = (not text) or (text in node.text(0).lower()) \
                or (text in node.text(2).lower())
            own = own_txt and self._match_cat(meta)
            node.setHidden(not own)
            return own
        keep = False
        for i in range(node.childCount()):
            if self._filter(node.child(i), text):
                keep = True
        active_filter = bool(text) or self._filter_cat != 'all'
        if active_filter and keep:
            node.setExpanded(True)
        node.setHidden(active_filter and not keep)
        return keep

    # ---------- 交互 ----------
    def _dbl(self, item, col):
        meta = item.data(0, Qt.UserRole)
        if not meta:
            return
        add = self.chk_add.isChecked()
        if QApplication.keyboardModifiers() & Qt.ControlModifier:
            add = False
        self.activated.emit(meta, add)

    def _sel(self):
        return [it.data(0, Qt.UserRole) for it in self.tree.selectedItems()
                if it.data(0, Qt.UserRole)]

    def _plot_three_axis(self, key_fmt, one_based=False):
        if not self.result:
            return
        metas = []
        for a in (1, 2, 3):
            s = self.result.axes.get(a, {}).get(key_fmt % (a if one_based else a - 1))
            if s:
                metas.append(dict(key=s.key, axis=a, group='analog',
                                  label=s.label, unit=s.unit,
                                  source=s.source))
        if metas:
            self.activated.emit(metas, False)

    def _plot_three_axis_keys(self, keys):
        """按显式通道名列表画三轴（版本号/机型代号这类命名无统一占位符）"""
        if not self.result:
            return
        metas = []
        for a, k in zip((1, 2, 3), keys):
            s = self.result.axes.get(a, {}).get(k)
            if s:
                metas.append(dict(key=s.key, axis=a, group='analog',
                                  label=s.label, unit=s.unit,
                                  source=s.source))
        if metas:
            self.activated.emit(metas, False)

    def _plot_pos(self):
        self._plot_three_axis('gPitPosEnc1[%d]', one_based=False)

    def _plot_spd(self):
        self._plot_three_axis('gPitSpeed[%d]', one_based=False)

    def _plot_cur(self):
        self._plot_three_axis('gPitDrvCurrentInv[%d]', one_based=False)

    def _plot_bus(self):
        self._plot_three_axis('gPitch%dDCBusVoltage', one_based=True)

    def _plot_ver(self):
        self._plot_three_axis_keys(
            ['gsPitchVersion', 'gsPitchVersion2', 'gsPitchVersion3'])

    def _plot_type(self):
        self._plot_three_axis_keys(
            ['AI_Pitch_Pit1TypeCode', 'AI_Pitch_Pit2TypeCode', 'AI_Pitch_Pit3TypeCode'])

    def _on_tree_context_menu(self, pos):
        menu = QMenu(self)
        sel = self._sel()
        if sel:
            act_add = QAction('在当前页叠加绘制 (%d)' % len(sel), menu)
            act_add.triggered.connect(lambda: self.activated.emit(sel, True))
            menu.addAction(act_add)
            act_new = QAction('在新页面打开', menu)
            act_new.triggered.connect(lambda: self.activated.emit(sel, False))
            menu.addAction(act_new)
            act_cmp = QAction('三轴同图对比', menu)
            act_cmp.triggered.connect(self._plot_compare)
            menu.addAction(act_cmp)
            menu.addSeparator()
        act_exp = QAction('展开全部', menu)
        act_exp.triggered.connect(self.tree.expandAll)
        menu.addAction(act_exp)
        act_col = QAction('折叠全部', menu)
        act_col.triggered.connect(self.tree.collapseAll)
        menu.addAction(act_col)
        menu.exec(self.tree.viewport().mapToGlobal(pos))

    def _run_compare_preset(self, preset):
        if not self.result:
            return
        presets = {
            'pos': ['gPitPosEnc1[%d]'],
            'speed': ['gPitSpeed[%d]'],
            'cur': ['gPitDrvCurrentInv[%d]'],
            'all': ['gPitPosEnc1[%d]', 'gPitSpeed[%d]', 'gPitDrvCurrentInv[%d]'],
        }
        patterns = presets.get(preset, [])
        metas = []
        for pat in patterns:
            for a in (1, 2, 3):
                s = self.result.axes.get(a, {}).get(pat % (a - 1))
                if s is not None:
                    metas.append(dict(key=s.key, axis=a, group=s.group,
                                      label=s.label, unit=s.unit, source=s.source))
        if metas:
            self.activated.emit(metas, False)

    def _plot_compare(self):
        sel = self._sel()
        if not sel:
            if not self.result:
                QMessageBox.information(self, '提示', '请先打开 .sec / .csv 文件')
                return
            menu = QMenu(self)
            items = [
                ('三轴编码器位置 (°)', 'pos'),
                ('三轴实际速度 (°/s)', 'speed'),
                ('三轴驱动电流 (A)', 'cur'),
                None,
                ('三轴位置 + 速度 + 电流 (9条)', 'all'),
            ]
            for it in items:
                if it is None:
                    menu.addSeparator()
                    continue
                text, preset = it
                act = QAction(text, menu)
                act.triggered.connect(lambda _=False, p=preset: self._run_compare_preset(p))
                menu.addAction(act)
            pos = self.btn_compare.mapToGlobal(self.btn_compare.rect().bottomLeft())
            menu.exec(pos)
            return
        out = []
        seen = set()
        for m in sel:
            key = m['key']
            axis_from = m.get('axis')
            # 三轴对应通道的 key 各不相同（带轴索引），必须按签名跨轴映射
            pairs = find_counterpart_keys(self.result, key, axis_from)
            if not pairs:
                continue
            for a in (1, 2, 3):
                k2 = pairs.get(a)
                if not k2:
                    continue
                s = self.result.axes.get(a, {}).get(k2)
                if s is None:
                    continue
                uniq = (a, k2)
                if uniq in seen:
                    continue
                seen.add(uniq)
                out.append(dict(key=k2, axis=a, group=s.group,
                                label=s.label, unit=s.unit,
                                source=s.source))
        if out:
            self.activated.emit(out, False)
        else:
            QMessageBox.information(self, '提示', '选中项在三个轴上没有对应通道')


# ============================================================
# 状态总览面板（保留兼容类）
# ============================================================
def _checks_summary_text(res):
    """三轴一致性摘要文本（与 Web 版「三轴一致性」页签顶部一致）"""
    checks = getattr(res, 'checks', None) or []
    summary = getattr(res, 'check_summary', None) or []
    if not checks:
        if summary:
            parts = ['%s=%s' % (it.get('code', ''), it.get('valueText') or '一致')
                     for it in summary]
            return '三轴全程一致（%s）' % '，'.join(parts)
        return '未检测到变桨版本号/机型代号差异'
    parts = []
    for it in summary:
        if it.get('consistent'):
            parts.append('%s 全程一致(%s)' % (it.get('code', ''), it.get('valueText') or '一致'))
        else:
            parts.append('%s 不一致 %s 处' % (it.get('code', ''), it.get('incCount', 0)))
    if not parts:
        parts.append('检测到 %d 处不一致' % len(checks))
    return '检测到 %d 处不一致：%s' % (len(checks), '，'.join(parts))


class OverviewPanel(QWidget):
    """三轴关键状态汇总"""

    faultJumpRequested = Signal(int, object)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._theme = 'dark'
        self.result = None
        self._fault_jump_target = None
        self._build()

    def set_theme(self, theme):
        self._theme = 'light' if theme == 'light' else 'dark'
        if self._theme == 'light':
            self.btn_fault_jump.setStyleSheet(
                'QPushButton{background:#fee2e2;border:1px solid #f87171;color:#b91c1c;'
                'border-radius:4px;padding:3px 9px;font-weight:bold;}'
                'QPushButton:hover{background:#dc2626;color:white;}'
            )
        else:
            self.btn_fault_jump.setStyleSheet(
                'QPushButton{background:rgba(229,72,77,0.16);border:1px solid #e5484d;color:#f87171;'
                'border-radius:4px;padding:3px 9px;font-weight:bold;}'
                'QPushButton:hover{background:#e5484d;color:white;}'
            )
        if self.result is not None:
            self.set_result(self.result)

    def _build(self):
        lay = QVBoxLayout(self)
        lay.setContentsMargins(4, 4, 4, 4)

        box = QGroupBox('三轴末值对比（触发点附近）')
        gl = QGridLayout(box)
        gl.setSpacing(3)

        self.rows = [
            ('gPitPosEnc1[{}]', '编码器位置', '°', 0),
            ('gPitSpeed[{}]', '实际速度', '°/s', 0),
            ('gPitDrvCurrentInv[{}]', '驱动电流', 'A', 0),
            ('gPitch{}DCBusVoltage', '母线电压', 'V', 1),
            ('gPitAxisBattVolt[{}]', '备电电压', 'V', 0),
            ('gAxis{}BattCap', '备电容量', '%', 1),
            ('gPitMotorTemp[{}]', '电机温度', '℃', 0),
        ]

        hdr = 0
        for c, t in enumerate(['项目', '轴1', '轴2', '轴3']):
            lbl = QLabel(t)
            f = lbl.font()
            f.setBold(True)
            lbl.setFont(f)
            if c:
                lbl.setStyleSheet('color:%s;' % AXIS_COLORS[c])
            gl.addWidget(lbl, hdr, c)

        self.cells = {}
        r = 1
        for tmpl, name, unit, mode in self.rows:
            gl.addWidget(QLabel('%s (%s)' % (name, unit)), r, 0)
            for a in (1, 2, 3):
                lbl = QLabel('-')
                lbl.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
                self.cells[(a, tmpl)] = lbl
                gl.addWidget(lbl, r, a)
            r += 1

        lay.addWidget(box)

        # 运行模式 / 故障
        self.lbl_mode = QLabel('运行模式：—')
        self.lbl_mode.setWordWrap(True)
        lay.addWidget(self.lbl_mode)

        self.lbl_fault = QLabel('驱动器故障位：无')
        self.lbl_fault.setWordWrap(True)
        self.lbl_fault.setStyleSheet('color:#c00000;')
        fault_row = QHBoxLayout()
        fault_row.addWidget(self.lbl_fault, 1)
        self.btn_fault_jump = QPushButton('查看故障波形')
        self.btn_fault_jump.setVisible(False)
        self.btn_fault_jump.setStyleSheet(
            'QPushButton{background:rgba(229,72,77,0.16);border:1px solid #e5484d;color:#f87171;'
            'border-radius:4px;padding:3px 9px;font-weight:bold;}'
            'QPushButton:hover{background:#e5484d;color:white;}'
        )
        self.btn_fault_jump.clicked.connect(self._emit_fault_jump)
        fault_row.addWidget(self.btn_fault_jump)
        lay.addLayout(fault_row)

        self.lbl_stat = QLabel('状态字：—')
        self.lbl_stat.setWordWrap(True)
        lay.addWidget(self.lbl_stat)

        # 三轴一致性 / 通讯质量摘要（详细内容在对应页签）
        self.lbl_checks = QLabel('三轴一致性：—')
        self.lbl_checks.setWordWrap(True)
        lay.addWidget(self.lbl_checks)

        self.lbl_comm = QLabel('通讯质量：—')
        self.lbl_comm.setWordWrap(True)
        lay.addWidget(self.lbl_comm)

        lay.addStretch(1)

    def set_result(self, res, at_index=None):
        self.result = res
        if res is None:
            return
        n = len(res.t)
        # 触发点行（ErrorPoint-1）
        if at_index is None:
            ep = res.meta.get('error_point')
            at_index = max(0, (ep - 2) if ep else n - 1)
        at_index = min(at_index, n - 1)

        for a in (1, 2, 3):
            for tmpl, name, unit, mode in self.rows:
                key = tmpl.replace('{}', str(a if mode else a - 1))
                lbl = self.cells[(a, tmpl)]
                s = res.axes.get(a, {}).get(key)
                if s is None or s.v is None or not len(s.v):
                    lbl.setText('-')
                    continue
                v = s.v[at_index]
                lbl.setText('%.3g' % float(v))

        # 运行模式（共享层不再生成 _mode 字符串信号，统一由原始字现场解码）
        parts = []
        for a in (1, 2, 3):
            m = statword_mode_of(res, a, at_index)
            if m and m != '—':
                parts.append('轴%d=%s' % (a, m))
        self.lbl_mode.setText('运行模式（Pitch_StatWord 解码）：' + (
            '   '.join(parts) if parts else '—'))

        # ---- 驱动器故障字（按供应商协议解析）----
        self._update_fault_view(res, at_index)

        # 状态字原始值
        ws = []
        for a in (1, 2, 3):
            k = 'guPit_StatWord[%d]_raw' % (a - 1)
            s = res.axes.get(a, {}).get(k)
            if s is not None and len(s.v):
                ws.append('轴%d=0x%04X' % (a, int(s.v[at_index])))
        self.lbl_stat.setText('变桨状态字原始值：' + ('   '.join(ws) if ws else '—'))

        # 三轴一致性 / 通讯质量摘要
        self.lbl_checks.setText('三轴一致性：' + _checks_summary_text(res))
        cq = getattr(res, 'comm_quality', None) or {}
        self.lbl_comm.setText('通讯质量：%s %s' % (
            cq.get('overallGrade', '—'), cq.get('overallText', '')))
        if cq.get('hasAlert'):
            self.lbl_comm.setStyleSheet(
                'color:#dc2626;' if self._theme == 'light' else 'color:#f87171;')
        else:
            self.lbl_comm.setStyleSheet('')

    def _update_fault_view(self, res, at_index):
        """驱动器故障字汇总显示（按该轴实际使用的供应商协议解析）"""
        lines = []
        any_active = False
        self._fault_jump_target = None

        for a in (1, 2, 3):
            sigs = res.axes.get(a, {})
            raw = sigs.get('PFU32_%d_raw' % a)
            if raw is None:
                continue
            vinfo = axis_vendor_info(res, a)

            # 当前时刻生效的故障位 / 记录期内出现过的故障位
            active = []
            all_seen = []
            for k, s in fault_bits_of(res, a):
                if s.v is None or len(s.v) == 0:
                    continue
                meta = s.meta or {}
                if 0 <= at_index < len(s.v) and s.v[at_index] > 0:
                    active.append((meta.get('bit', 99), meta.get('code', '?'),
                                   meta.get('level', 'trip'), s.label))
                if np.any(s.v > 0):
                    all_seen.append((meta.get('bit', 99), meta.get('code', '?'),
                                     np.where(s.v > 0)[0]))

            raw_val = int(raw.v[at_index]) if len(raw.v) > at_index else 0
            frame = decode_frame_desktop(raw_val, vinfo['vendorKey'])
            head = '轴%d [%s · 0x%08X %s]' % (
                a, vinfo['vendor'], raw_val, frame['frame_label'])

            # 驱动器总故障位 STAT_ErrorActiv（PitchStatus2.bit2）
            eb = sigs.get('gPitch%dStatus2.bit2_STAT_ErrorActiv' % a)
            if eb is not None and eb.v is not None and len(eb.v):
                ev = np.nan_to_num(eb.v, nan=0.0) > 0
                nz = np.where(ev)[0]
                if len(nz):
                    edges = int(np.sum(
                        np.diff(np.concatenate(([0], ev.astype(np.int8)))) == 1))
                    dur = 0.0
                    if len(res.t) == len(ev) and len(ev) > 1:
                        dt_arr = np.diff(res.t)
                        valid_dt = np.where(
                            np.isfinite(dt_arr) & (dt_arr > 0), dt_arr, 0.0)
                        dur = float(np.sum(valid_dt[ev[:-1]]))
                    cur = '置位中' if (at_index < len(ev) and ev[at_index]) else '已恢复'
                    head += '  总故障位:%s %d次/%.1fs' % (cur, edges, dur)

            # 段覆盖：未出现过的段必须显式说明，否则"无故障"结论不可信
            missing = []
            if not vinfo['hasL']:
                missing.append('L段')
            if vinfo['frameMode'] == 'ssb' and not vinfo['hasH']:
                missing.append('H段')
            if not vinfo['hasNum']:
                missing.append('Num帧')

            if active:
                any_active = True
                items = ['%s' % (d,) for b, c, lv, d in sorted(active)]
                head += '  ⚠ ' + ' | '.join(items)
            elif all_seen:
                spans = '; '.join(
                    '%s[%d..%d]' % (c, int(idx[0]), int(idx[-1]))
                    for b, c, idx in sorted(all_seen))
                head += '  (当前无故障，记录期内曾出现: %s)' % spans
            else:
                head += '  (无故障)'

            if missing:
                head += '  [注: 记录期内无%s，相关位无数据≠无故障]' % '、'.join(missing)

            lines.append(head)

        if not lines:
            self.lbl_fault.setText('驱动器故障字：—')
            return

        tip = ('驱动器故障字（按供应商协议循环上传） '
               'Bit31/Bit30 标识 L/H/Num 帧 · 组标题含当前供应商')
        self.lbl_fault.setText(tip + '\n' + '\n'.join(lines))
        if any_active:
            err_col = '#dc2626' if self._theme == 'light' else '#fca5a5'
        else:
            err_col = '#64748b' if self._theme == 'light' else '#7d8b99'
        self.lbl_fault.setStyleSheet('color:%s;' % err_col)

        # 找到优先联动目标（先当前触发、再历史曾触发）
        target = None
        for a in (1, 2, 3):
            seen_codes = [k for k, s in fault_bits_of(res, a)
                          if s.v is not None and len(s.v) and np.any(s.v > 0)]
            if seen_codes:
                target = (a, seen_codes)
                break
        self._fault_jump_target = target
        self.btn_fault_jump.setVisible(target is not None)

    def _emit_fault_jump(self):
        if self._fault_jump_target:
            ax, keys = self._fault_jump_target
            self.faultJumpRequested.emit(ax, keys)


# ============================================================
# 事件面板
# ============================================================
def _ev_hay(e):
    return ('%s %s %s' % (e.get('code', ''), e.get('desc', ''),
                          e.get('signal', ''))).lower()


def _is_safety_event(e):
    h = _ev_hay(e)
    return ('安全链' in h) or ('openedsl' in h) or ('safety' in h)


def _is_lub_event(e):
    h = _ev_hay(e)
    return ('润滑' in h) or ('lub' in h)


def _event_edge_text(e):
    """方向标记（与 Web 版事件表的 ▲/▼/⇅ 标记一致）"""
    if e.get('kind') == 'fault':
        return '▲ 触发'
    edge = e.get('edge') or ''
    return {'rise': '▲ 0→1', 'fall': '▼ 1→0',
            'mixed': '⇅ 变位', 'mode': ''}.get(edge, '')


class EventPanel(QWidget):
    eventClicked = Signal(dict)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._theme = 'dark'
        self._events = []
        self._filtered = []
        self._kind_filter = 'all'
        self._build()

    def set_theme(self, theme):
        self._theme = 'light' if theme == 'light' else 'dark'
        pill_css = _pill_btn_css(self._theme)
        for b in self._kind_btns.values():
            b.setStyleSheet(pill_css)
        dim_col = '#64748b' if self._theme == 'light' else '#7d8b99'
        self.lbl_cnt.setStyleSheet('color:%s;font-size:11px;' % dim_col)
        self._refresh_table()

    def _build(self):
        lay = QVBoxLayout(self)
        lay.setContentsMargins(2, 2, 2, 2)
        lay.setSpacing(3)

        bar = QHBoxLayout()
        bar.setSpacing(4)
        self._kind_btns = {}
        for k, txt, tip in (
            ('all', '全部', ''),
            ('fault', '故障', '驱动器故障位事件'),
            ('mode', '模式', '运行模式跳变'),
            ('state', '状态量', '状态字/开关量跳变（不含安全链、润滑）'),
            ('ctrl', '控制字', '主控下发的控制字跳变'),
            ('safety', '安全链', '筛选安全链相关事件'),
            ('lub', '润滑', '筛选润滑系统相关事件'),
        ):
            b = QPushButton(txt)
            b.setCheckable(True)
            b.setChecked(k == 'all')
            if tip:
                b.setToolTip(tip)
            b.setStyleSheet(_pill_btn_css(self._theme))
            b.clicked.connect(lambda _=False, kk=k: self.set_kind_filter(kk))
            bar.addWidget(b)
            self._kind_btns[k] = b

        self.cmb_axis = QComboBox()
        self.cmb_axis.addItem('全部轴', None)
        for a in (1, 2, 3, 0):
            self.cmb_axis.addItem(axis_tag(a), a)
        self.cmb_axis.currentIndexChanged.connect(lambda _i: self._refresh_table())
        bar.addWidget(self.cmb_axis)

        self.edit_filter = QLineEdit()
        self.edit_filter.setPlaceholderText('搜索状态/信号/描述…')
        self.edit_filter.setMaximumWidth(200)
        self.edit_filter.textChanged.connect(lambda _t: self._refresh_table())
        bar.addWidget(self.edit_filter)

        bar.addStretch(1)
        self.lbl_cnt = QLabel('0 条')
        self.lbl_cnt.setStyleSheet('color:#7d8b99;font-size:11px;')
        bar.addWidget(self.lbl_cnt)
        lay.addLayout(bar)

        self.tbl = QTableWidget(0, 6)
        self.tbl.setHorizontalHeaderLabels(
            ['开始时间', '结束时间', '轴', '类型', '信号/代码', '状态变化描述'])
        self.tbl.horizontalHeader().setSectionResizeMode(5, QHeaderView.Stretch)
        for c in (0, 1, 2, 3, 4):
            self.tbl.horizontalHeader().setSectionResizeMode(
                c, QHeaderView.ResizeToContents)
        self.tbl.verticalHeader().setVisible(False)
        self.tbl.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.tbl.setAlternatingRowColors(True)
        self.tbl.setShowGrid(False)
        self.tbl.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.tbl.verticalHeader().setDefaultSectionSize(24)
        self.tbl.cellClicked.connect(self._on_cell_clicked)
        lay.addWidget(self.tbl)

    def set_kind_filter(self, kind):
        self._kind_filter = kind or 'all'
        for k, b in self._kind_btns.items():
            b.setChecked(k == self._kind_filter)
        self._refresh_table()

    def _on_cell_clicked(self, row, _col):
        if 0 <= row < len(self._filtered):
            self.eventClicked.emit(self._filtered[row])

    def set_events(self, events):
        self._events = list(events or [])
        self._refresh_table()

    def _refresh_table(self):
        ax_f = self.cmb_axis.currentData() if hasattr(self, 'cmb_axis') else None
        q = self.edit_filter.text().strip().lower() if hasattr(self, 'edit_filter') else ''
        out = []
        for e in self._events:
            k = self._kind_filter
            if k and k != 'all':
                if k == 'safety':
                    if not _is_safety_event(e):
                        continue
                elif k == 'lub':
                    if not _is_lub_event(e):
                        continue
                elif k in ('state', 'ctrl'):
                    # 安全链/润滑已单列，避免与状态量重复计数（与 Web 版一致）
                    if e.get('kind') != k or _is_safety_event(e) or _is_lub_event(e):
                        continue
                elif e.get('kind') != k:
                    continue
            if ax_f is not None and e.get('axis') != ax_f:
                continue
            if q:
                hay = ('%s %s %s %s' % (
                    e.get('code', ''), e.get('desc', ''),
                    e.get('signal', ''), axis_tag(e.get('axis', 0)))).lower()
                if q not in hay:
                    continue
            out.append(e)
        self._filtered = out
        if hasattr(self, 'lbl_cnt'):
            self.lbl_cnt.setText(
                '%d 条' % len(out) if len(out) == len(self._events)
                else '%d / %d 条' % (len(out), len(self._events)))

        kind_labels = {'mode': '模式', 'state': '状态量', 'ctrl': '控制字'}
        if self._theme == 'light':
            kind_colors = {'mode': '#1d4ed8', 'state': '#b45309', 'ctrl': '#7e22ce'}
            trip_col, warn_col = '#dc2626', '#d97706'
        else:
            kind_colors = {'mode': '#79c0ff', 'state': '#f5a524', 'ctrl': '#c084fc'}
            trip_col, warn_col = '#f87171', '#f5a524'
        self.tbl.setRowCount(len(out))
        for i, e in enumerate(out):
            kind = e.get('kind', '')
            is_fault = (kind == 'fault')
            # 结束时间：故障有 end_t，状态跃变事件留空
            if is_fault and e.get('end_t') is not None:
                t_end = '%.3fs' % e['end_t']
            else:
                t_end = ''
            level = e.get('level', '')
            if is_fault:
                kind_txt = '故障·停机' if level == 'trip' else (
                    '故障·报警' if level == 'alarm' else '故障')
            else:
                kind_txt = kind_labels.get(kind, '模式')

            t_str = e.get('text') or ''
            t_disp = ('%.3fs (%s)' % (e['t'], t_str)) if t_str else ('%.3fs' % e['t'])
            edge_txt = _event_edge_text(e)
            desc_txt = e.get('desc', '')
            if edge_txt:
                desc_txt = '%s %s' % (edge_txt, desc_txt)
            cells = [t_disp,
                     t_end,
                     axis_tag(e.get('axis', 0)),
                     kind_txt,
                     e.get('code', ''),
                     desc_txt]
            for c, txt in enumerate(cells):
                it = QTableWidgetItem(str(txt))
                if is_fault:
                    it.setForeground(QColor(trip_col if level == 'trip' else warn_col))
                elif kind in kind_colors:
                    it.setForeground(QColor(kind_colors[kind]))
                self.tbl.setItem(i, c, it)


# ============================================================
# 三轴一致性面板
# ============================================================
class ComparePanel(QWidget):
    """三轴一致性：变桨版本号 / 机型代号等跨轴对比（对应 Web 版「三轴一致性」页签）"""

    signalsRequested = Signal(object)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._theme = 'dark'
        self.result = None
        self._rows = []
        self._build()

    def set_theme(self, theme):
        self._theme = 'light' if theme == 'light' else 'dark'
        dim_col = '#64748b' if self._theme == 'light' else '#94a3b8'
        if hasattr(self, 'lbl_tip'):
            self.lbl_tip.setStyleSheet('color:%s;font-size:11px;' % dim_col)
        if self.result is not None:
            self.set_result(self.result)
        else:
            self.badge.setStyleSheet(_badge_css('dim', self._theme))
            fg = '#1e293b' if self._theme == 'light' else '#d8e0e8'
            self.lbl_sum.setStyleSheet('color:%s;' % fg)

    def _build(self):
        lay = QVBoxLayout(self)
        lay.setContentsMargins(4, 4, 4, 4)
        lay.setSpacing(4)

        # 顶部汇总条：徽章 + 摘要文字（对齐 Web 版 comm-badge + overallText）
        sum_bar = QHBoxLayout()
        sum_bar.setSpacing(8)
        self.badge = QLabel('—')
        self.badge.setStyleSheet(_badge_css('dim', self._theme))
        self.badge.setFixedWidth(64)
        self.badge.setAlignment(Qt.AlignCenter)
        sum_bar.addWidget(self.badge)
        self.lbl_sum = QLabel('尚未加载数据，打开 .sec / .csv 文件后自动检查三轴变桨版本号、机型代号一致性')
        self.lbl_sum.setWordWrap(True)
        self.lbl_sum.setStyleSheet('color:#d8e0e8;')
        sum_bar.addWidget(self.lbl_sum, 1)
        lay.addLayout(sum_bar)

        self.tbl = QTableWidget(0, 4)
        self.tbl.setHorizontalHeaderLabels(
            ['开始时间', '结束时间', '检查项', '三轴不一致详情'])
        self.tbl.horizontalHeader().setSectionResizeMode(3, QHeaderView.Stretch)
        for c in (0, 1, 2):
            self.tbl.horizontalHeader().setSectionResizeMode(
                c, QHeaderView.ResizeToContents)
        self.tbl.verticalHeader().setVisible(False)
        self.tbl.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.tbl.setAlternatingRowColors(True)
        self.tbl.setShowGrid(False)
        self.tbl.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.tbl.verticalHeader().setDefaultSectionSize(24)
        self.tbl.cellClicked.connect(self._on_cell_clicked)
        lay.addWidget(self.tbl, 1)

        self.lbl_tip = QLabel('点击任一行可绘出该检查项的三轴曲线对比')
        self.lbl_tip.setStyleSheet('color:#94a3b8;font-size:11px;')
        lay.addWidget(self.lbl_tip)

    def set_result(self, res):
        self.result = res
        checks = list(getattr(res, 'checks', None) or [])
        summary = list(getattr(res, 'check_summary', None) or [])
        self._rows = []
        is_light = (self._theme == 'light')
        ok_col = '#15803d' if is_light else '#4cc38a'
        bad_col = '#dc2626' if is_light else '#f87171'
        dim_col = '#64748b' if is_light else '#7d8b99'

        # 汇总条：徽章 + 摘要（对齐 Web 版）
        if not checks:
            self.badge.setText('一致')
            self.badge.setStyleSheet(_badge_css('good', self._theme))
            if summary:
                parts = ['%s=%s' % (it.get('code', ''), it.get('valueText') or '一致')
                         for it in summary]
                self.lbl_sum.setText('三轴全程一致：%s。' % '，'.join(parts))
            else:
                self.lbl_sum.setText('未检测到变桨版本号/机型代号差异。')
            self.lbl_sum.setStyleSheet('color:%s;' % ok_col)
        else:
            self.badge.setText('不一致')
            self.badge.setStyleSheet(_badge_css('bad', self._theme))
            self.lbl_sum.setText('检测到三轴不一致共 %d 处：%s。'
                                 % (len(checks), _checks_summary_text(res)))
            self.lbl_sum.setStyleSheet('color:%s;font-weight:bold;' % bad_col)

        rows = []
        # 一致项先列（全程一致），再列不一致区间
        for it in summary:
            if not it.get('consistent'):
                continue
            rows.append(dict(
                t='全程', t_end='', code=it.get('code', ''),
                desc=it.get('detail') or '三轴全程一致',
                signals=it.get('signals') or [], ok=True))
        for c in checks:
            rows.append(dict(
                t=('%.3fs%s' % (c['t'], (' (%s)' % c['text']) if c.get('text') else ''))
                if c.get('t') is not None else (c.get('text') or ''),
                t_end=('%.3fs' % c['end_t']) if c.get('end_t') is not None else '',
                code=c.get('code', ''),
                desc=c.get('desc', ''),
                signals=c.get('signals') or [], ok=False))

        self._rows = rows
        self.tbl.setRowCount(len(rows))
        for i, r in enumerate(rows):
            for c, txt in enumerate([r['t'], r['t_end'], r['code'], r['desc']]):
                it = QTableWidgetItem(str(txt))
                it.setForeground(QColor(ok_col if r['ok'] else bad_col))
                self.tbl.setItem(i, c, it)
        if not rows:
            self.tbl.setRowCount(1)
            it = QTableWidgetItem('三轴变桨版本号、机型代号全程一致，未检测到不一致')
            it.setForeground(QColor(dim_col))
            self.tbl.setItem(0, 0, it)
            for c in (1, 2, 3):
                self.tbl.setItem(0, c, QTableWidgetItem(''))

    def _on_cell_clicked(self, row, _col):
        if 0 <= row < len(self._rows):
            refs = self._rows[row].get('signals') or []
            if refs:
                self.signalsRequested.emit(refs)


# ============================================================
# 三轴通讯质量面板
# ============================================================
class CommPanel(QWidget):
    """三轴心跳/CANopen 通讯质量自动分析（对应 Web 版「三轴通讯质量」页签）"""

    signalsRequested = Signal(object)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._theme = 'dark'
        self.result = None
        self._incs = []
        self._axes = []
        self._build()

    def set_theme(self, theme):
        self._theme = 'light' if theme == 'light' else 'dark'
        is_light = (self._theme == 'light')
        self.lbl_inc.setStyleSheet(
            'color:%s;font-weight:bold;' % ('#475569' if is_light else '#8b98a5'))
        if self.result is not None:
            self.set_result(self.result)
        else:
            self.badge.setStyleSheet(_badge_css('dim', self._theme))
            self.lbl_sum.setStyleSheet(
                'color:%s;' % ('#1e293b' if is_light else '#d8e0e8'))

    def _build(self):
        lay = QVBoxLayout(self)
        lay.setContentsMargins(4, 4, 4, 4)
        lay.setSpacing(4)

        # 顶部汇总条：评级徽章 + 摘要文字（对齐 Web 版 comm-badge + overallText）
        sum_bar = QHBoxLayout()
        sum_bar.setSpacing(8)
        self.badge = QLabel('—')
        self.badge.setStyleSheet(_badge_css('dim', self._theme))
        self.badge.setFixedWidth(64)
        self.badge.setAlignment(Qt.AlignCenter)
        sum_bar.addWidget(self.badge)
        self.lbl_sum = QLabel('尚未加载数据，打开 .sec / .csv 文件后自动分析三轴心跳与通讯质量')
        self.lbl_sum.setWordWrap(True)
        self.lbl_sum.setStyleSheet('color:#d8e0e8;')
        sum_bar.addWidget(self.lbl_sum, 1)
        lay.addLayout(sum_bar)

        self.tbl_axes = QTableWidget(0, 11)
        self.tbl_axes.setHorizontalHeaderLabels(
            ['轴', '评级', '在线率', 'bit7心跳翻转', '控制字1心跳', '20ms段中位间隔',
             '20ms段最大间隔', '确认中断', '中断时长', 'CANopen异常', '操作'])
        self.tbl_axes.verticalHeader().setVisible(False)
        self.tbl_axes.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.tbl_axes.setAlternatingRowColors(True)
        self.tbl_axes.setShowGrid(False)
        self.tbl_axes.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.tbl_axes.verticalHeader().setDefaultSectionSize(24)
        self.tbl_axes.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeToContents)
        self.tbl_axes.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.tbl_axes.cellClicked.connect(self._on_axis_clicked)
        lay.addWidget(self.tbl_axes, 0)

        self.lbl_inc = QLabel('中断明细')
        self.lbl_inc.setStyleSheet('color:#8b98a5;font-weight:bold;')
        lay.addWidget(self.lbl_inc)

        self.tbl_inc = QTableWidget(0, 6)
        self.tbl_inc.setHorizontalHeaderLabels(
            ['开始时间', '结束时间', '轴', '类型', '持续时长', '详情说明'])
        self.tbl_inc.horizontalHeader().setSectionResizeMode(5, QHeaderView.Stretch)
        for c in (0, 1, 2, 3, 4):
            self.tbl_inc.horizontalHeader().setSectionResizeMode(
                c, QHeaderView.ResizeToContents)
        self.tbl_inc.verticalHeader().setVisible(False)
        self.tbl_inc.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.tbl_inc.setAlternatingRowColors(True)
        self.tbl_inc.setShowGrid(False)
        self.tbl_inc.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.tbl_inc.verticalHeader().setDefaultSectionSize(24)
        self.tbl_inc.setMinimumHeight(72)
        self.tbl_inc.cellClicked.connect(self._on_inc_clicked)
        lay.addWidget(self.tbl_inc, 1)
        self._fit_axes_table_height(3)

    def _fit_axes_table_height(self, min_rows=1):
        rows = max(min_rows, self.tbl_axes.rowCount())
        hdr_h = max(26, self.tbl_axes.horizontalHeader().sizeHint().height() or 26)
        row_h = self.tbl_axes.verticalHeader().defaultSectionSize() or 24
        h = hdr_h + rows * row_h + 6
        self.tbl_axes.setFixedHeight(h)

    def set_result(self, res):
        self.result = res
        cq = getattr(res, 'comm_quality', None) or {}
        axes = list(cq.get('axes') or [])
        incs = list(cq.get('incidents') or [])
        self._axes, self._incs = axes, incs
        is_light = (self._theme == 'light')
        ok_col = '#15803d' if is_light else '#4cc38a'
        warn_col = '#b45309' if is_light else '#f5a524'
        bad_col = '#dc2626' if is_light else '#f87171'
        dim_col = '#64748b' if is_light else '#7d8b99'
        fg_col = '#1e293b' if is_light else '#d8e0e8'

        if not axes:
            self.badge.setText('—')
            self.badge.setStyleSheet(_badge_css('dim', self._theme))
            self.lbl_sum.setText(cq.get('overallText') or '当前记录未包含 20ms 采样区段，不进行三轴通讯质量分析。')
            self.lbl_sum.setStyleSheet('color:%s;' % fg_col)
        else:
            grade = cq.get('overallGrade', '—')
            self.badge.setText(grade)
            badge_key = {'优秀': 'good', '良好': 'good', '一般': 'warn'}.get(grade, 'bad')
            self.badge.setStyleSheet(_badge_css(badge_key, self._theme))
            self.lbl_sum.setText(cq.get('overallText', ''))
            txt_color = {'优秀': ok_col, '良好': ok_col,
                         '一般': warn_col}.get(grade, bad_col)
            self.lbl_sum.setStyleSheet('color:%s;font-weight:bold;' % txt_color)

        self.tbl_axes.setRowCount(len(axes))
        for i, a in enumerate(axes):
            med = ('%.3fs' % a['medianPeriod']) if a.get('medianPeriod') is not None else '—'
            mx = ('%.3fs' % a['maxGap']) if a.get('maxGap') is not None else '—'
            can = ('%d次 (%.2fs)' % (a['canDropCount'], a.get('canDropDuration') or 0.0)
                   if a.get('canDropCount') else '正常')
            cells = [
                axis_tag(a.get('axis')),
                a.get('grade', '—'),
                ('%.2f%%' % a['onlinePct']) if a.get('onlinePct') is not None else '—',
                str(a.get('flips', 0)),
                a.get('ctrlStatus', '—'),
                med, mx,
                str(a.get('dropCount', 0)),
                '%.2fs' % (a.get('dropDuration') or 0.0),
                can,
                '看心跳',
            ]
            for c, txt in enumerate(cells):
                it = QTableWidgetItem(str(txt))
                if c == 1:
                    it.setForeground(QColor(
                        ok_col if a.get('grade') in ('优秀', '良好')
                        else (warn_col if a.get('grade') == '一般' else bad_col)))
                self.tbl_axes.setItem(i, c, it)
        self._fit_axes_table_height(min(3, max(1, len(axes))))

        self.tbl_inc.setRowCount(len(incs))
        for i, it in enumerate(incs):
            t0 = ('%.3fs%s' % (it['t'], (' (%s)' % it['text']) if it.get('text') else '')) \
                if it.get('t') is not None else (it.get('text') or '')
            t1 = ('%.3fs' % it['endT']) if it.get('endT') is not None else ''
            cells = [t0, t1, axis_tag(it.get('axis')), it.get('kindLabel', ''),
                     '%.2fs' % (it.get('duration') or 0.0), it.get('desc', '')]
            for c, txt in enumerate(cells):
                cell = QTableWidgetItem(str(txt))
                cell.setForeground(QColor(bad_col if it.get('severity') == 'bad' else warn_col))
                self.tbl_inc.setItem(i, c, cell)
        if not incs:
            self.tbl_inc.setRowCount(1)
            cell = QTableWidgetItem('未检测到心跳中断或 CANopen 通讯异常')
            cell.setForeground(QColor(dim_col))
            self.tbl_inc.setItem(0, 0, cell)
            for c in (1, 2, 3, 4, 5):
                self.tbl_inc.setItem(0, c, QTableWidgetItem(''))

    def _on_axis_clicked(self, row, _col):
        if 0 <= row < len(self._axes):
            refs = self._axes[row].get('signals') or []
            if refs:
                self.signalsRequested.emit(refs)

    def _on_inc_clicked(self, row, _col):
        if 0 <= row < len(self._incs):
            refs = self._incs[row].get('signals') or []
            if refs:
                self.signalsRequested.emit(refs)


# ============================================================
# 驱动器故障分析面板（对应 Web 版「驱动器故障分析」页签）
# ============================================================
class InfoDialog(QDialog):
    """文件信息浮层（对齐 Web 版 #fileInfoModal）。

    四个分区：基本信息 / 解码与诊断概览 / 2.5代故障字帧覆盖 / 解码规则摘要。
    """

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle('📄 文件信息')
        self.setModal(False)
        self.resize(760, 620)
        self._build()

    def _build(self):
        lay = QVBoxLayout(self)
        lay.setContentsMargins(14, 12, 14, 12)
        lay.setSpacing(8)

        head = QHBoxLayout()
        t = QLabel('📄 文件信息')
        t.setStyleSheet('font-size:15px; font-weight:600;')
        head.addWidget(t)
        head.addStretch(1)
        self.btn_close = QPushButton('✕ 关闭')
        self.btn_close.setToolTip('关闭 (Esc)')
        self.btn_close.clicked.connect(self.close)
        head.addWidget(self.btn_close)
        lay.addLayout(head)

        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QFrame.NoFrame)
        self.body = QWidget()
        self.body_lay = QVBoxLayout(self.body)
        self.body_lay.setContentsMargins(0, 0, 0, 0)
        self.body_lay.setSpacing(10)
        self.scroll.setWidget(self.body)
        lay.addWidget(self.scroll, 1)

        # 四个分区容器（内容在 set_result 时重建）
        self.sec_basic = self._make_section('基本信息')
        self.sec_diag = self._make_section('解码与诊断概览')
        self.sec_cov = self._make_section('2.5代驱动器故障字帧覆盖')
        self.sec_rules = self._make_section('解码规则摘要')
        for w in (self.sec_basic, self.sec_diag, self.sec_cov, self.sec_rules):
            self.body_lay.addWidget(w)
        self.body_lay.addStretch(1)

    def _make_section(self, title):
        box = QFrame()
        box.setObjectName('infoSec')
        box.setStyleSheet(
            'QFrame#infoSec{background:rgba(127,127,127,0.06);'
            'border:1px solid rgba(127,127,127,0.22);border-radius:6px;}')
        v = QVBoxLayout(box)
        v.setContentsMargins(12, 10, 12, 10)
        v.setSpacing(6)
        h = QLabel(title)
        h.setStyleSheet('font-weight:600;')
        v.addWidget(h)
        grid = QGridLayout()
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setHorizontalSpacing(16)
        grid.setVerticalSpacing(4)
        grid.setColumnStretch(1, 1)
        v.addLayout(grid)
        box._grid = grid
        box._row = 0
        box._title = h
        return box

    @staticmethod
    def _clear_grid(grid):
        while grid.count():
            it = grid.takeAt(0)
            w = it.widget()
            if w is not None:
                w.deleteLater()

    def _kv(self, box, k, v, wrap=False):
        """往分区里追加一行 键 / 值。"""
        kl = QLabel(k)
        kl.setStyleSheet('color:rgba(140,140,140,0.95);')
        kl.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        vl = QLabel(str(v) if v is not None and str(v) != '' else '—')
        vl.setWordWrap(bool(wrap))
        vl.setTextInteractionFlags(Qt.TextSelectableByMouse)
        box._grid.addWidget(kl, box._row, 0)
        box._grid.addWidget(vl, box._row, 1)
        box._row += 1
        return vl

    def set_result(self, res, app_version=None):
        if app_version is None:
            app_version = paths.APP_VERSION
        self._clear_grid(self.sec_basic._grid)
        self._clear_grid(self.sec_diag._grid)
        self._clear_grid(self.sec_cov._grid)
        self._clear_grid(self.sec_rules._grid)
        for b in (self.sec_basic, self.sec_diag, self.sec_cov, self.sec_rules):
            b._row = 0
        if res is None:
            return
        m = res.meta or {}
        dur = float(res.t[-1] - res.t[0]) if len(res.t) else 0.0
        ph = m.get('placeholder_rows') or m.get('placeholderRows') or []

        # ---- 基本信息 ----
        self.sec_basic._title.setText(
            '基本信息　　软件 %s · 配置 %s'
            % (app_version, m.get('mapping_config', '—')))
        self._kv(self.sec_basic, '文件名', m.get('path', '—'), wrap=True)
        _src = m.get('source', 'sec')
        self._kv(self.sec_basic, '数据来源',
                 '解密宽表 CSV（Timestamp 宽表）' if _src == 'csv'
                 else 'Buffer 快照 (.sec)')
        self._kv(self.sec_basic, '记录时长', '%.3f s (%.1f min)' % (dur, dur / 60.0))
        self._kv(self.sec_basic, '采样行数',
                 '%d 行%s' % (m.get('total_lines', 0),
                              '（含 %d 占位行）' % len(ph) if len(ph) else ''))
        if _src == 'csv':
            self._kv(self.sec_basic, '通道 / 行宽',
                     '%d 通道 · 文本宽表' % m.get('n_channels', 0))
        else:
            self._kv(self.sec_basic, '通道 / 行宽',
                     '%d 通道 · %d bytes' % (m.get('n_channels', 0), m.get('row_bytes', 0)))
        self._kv(self.sec_basic, '触发信息', m.get('trigger') or '—', wrap=True)
        self._kv(self.sec_basic, '触发点 / 时刻',
                 '第 %s 行 · %s' % (m.get('error_point') if m.get('error_point') is not None else '—',
                                  ('%.3f s' % float(res.t[min(max(int(m['error_point']), 0),
                                                              len(res.t) - 1)]))
                                  if m.get('error_point') is not None and len(res.t) else '—'))
        if m.get('header'):
            self._kv(self.sec_basic, '文件头', m['header'], wrap=True)

        # ---- 解码与诊断概览 ----
        self._kv(self.sec_diag, '变桨信号总数', '%d 项' % len(res.catalog))
        self._kv(self.sec_diag, '三轴信号分布',
                 '轴1 %d / 轴2 %d / 轴3 %d' % (
                     len(res.axes.get(1, {})), len(res.axes.get(2, {})),
                     len(res.axes.get(3, {}))))
        self._kv(self.sec_diag, '事件时间线', '%d 条' % len(res.events))
        self._kv(self.sec_diag, '三轴一致性', _checks_summary_text(res))
        cq = res.comm_quality or {}
        self._kv(self.sec_diag, '三轴通讯质量',
                 '%s %s' % (cq.get('overallGrade', '—'), cq.get('overallText', '')))

        # ---- 故障字帧覆盖 ----
        cov_row = QHBoxLayout()
        cov_row.setSpacing(18)
        for a in (1, 2, 3):
            info = axis_vendor_info(res, a)
            if res.axes.get(a, {}).get('PFU32_%d_raw' % a) is None:
                continue
            lab = QLabel(
                '轴%d　L段%s H段%s Num帧%s　<span style="color:gray">%s</span>' % (
                    a,
                    '●' if info['hasL'] else '○',
                    '●' if info['hasH'] else '○',
                    '●' if info['hasNum'] else '○',
                    info['vendor'] + ('（解析待定）' if info['pending'] else '')))
            lab.setTextFormat(Qt.RichText)
            cov_row.addWidget(lab)
        if cov_row.count() == 0:
            cov_row.addWidget(QLabel('（无故障字通道）'))
        cov_row.addStretch(1)
        self.sec_cov._grid.addLayout(cov_row, 0, 0, 1, 2)
        self.sec_cov._row = 1

        # ---- 解码规则摘要 ----
        for txt in ('① 主控已解析物理量 → 直接取值',
                    '② 状态字/控制字 → 按协议 bit 位拆位',
                    '③ 故障字 _L/_H → 32位(L/H/Num帧)循环解码',
                    '④ 给定值未换算 → ÷100 还原物理单位'):
            self.sec_rules._grid.addWidget(QLabel(txt), self.sec_rules._row, 0, 1, 2)
            self.sec_rules._row += 1

        warns = res.warnings or []
        if warns:
            self.sec_diag._title.setText(
                '解码与诊断概览　　警告 %d 条' % len(warns))
            for w in warns[:8]:
                self._kv(self.sec_diag, '⚠', w, wrap=True)

    def keyPressEvent(self, ev):
        if ev.key() == Qt.Key_Escape:
            self.close()
            return
        super().keyPressEvent(ev)


class FaultPanel(QWidget):
    """三轴驱动器故障卡片：总故障位 + 具体故障码 + 段覆盖，可点击联动看波形。

    与 Web 版 pane-faults 对齐：
      · 顶部诊断条：触发中 / 曾触发 / 正常
      · 三张轴卡片：轴号 + 状态徽标 + 原始字/帧标签
      · 每卡两段：驱动器总故障位(STAT_ErrorActiv)、驱动器具体故障(PFU32 位)
      · 故障项为可点击 chip，点击直接绘图并定位到首次触发时刻
    """

    signalsRequested = Signal(object)
    faultJumpRequested = Signal(int, object)
    axisVendorChanged = Signal(int, str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._theme = 'dark'
        self.result = None
        self._cards = {}
        self.has_alert = False
        self._build()

    def set_theme(self, theme):
        self._theme = 'light' if theme == 'light' else 'dark'
        is_light = (self._theme == 'light')
        dim_col = '#64748b' if is_light else '#7d8b99'
        fg_col = '#1e293b' if is_light else '#d8e0e8'
        self.lbl_note.setStyleSheet('color:%s;font-size:11px;' % dim_col)
        self.lbl_sum.setStyleSheet('color:%s;' % fg_col)
        self.set_result(self.result)

    def refresh_vendor_options(self):
        cur = self.cmb_vendor.currentData() if hasattr(self, 'cmb_vendor') else ''
        self.cmb_vendor.blockSignals(True)
        try:
            self.cmb_vendor.clear()
            self.cmb_vendor.addItem('自动识别供应商', '')
            for i, sp in enumerate(VF.list_vendor_specs()):
                label = '%d - %s%s' % (
                    i, sp.get('name') or sp.get('key'),
                    ' (解析待定)' if sp.get('pending') else '')
                self.cmb_vendor.addItem(label, sp.get('key'))
            idx = self.cmb_vendor.findData(cur or '')
            self.cmb_vendor.setCurrentIndex(idx if idx >= 0 else 0)
        finally:
            self.cmb_vendor.blockSignals(False)

    # ---------------- UI ----------------
    def _build(self):
        outer = QVBoxLayout(self)
        outer.setContentsMargins(4, 4, 4, 4)
        outer.setSpacing(4)

        # 顶部诊断条
        bar = QHBoxLayout()
        bar.setSpacing(8)
        self.badge = QLabel('—')
        self.badge.setStyleSheet(_badge_css('dim', self._theme))
        self.badge.setFixedWidth(64)
        self.badge.setAlignment(Qt.AlignCenter)
        bar.addWidget(self.badge)

        self.lbl_sum = QLabel('尚未加载数据，打开 .sec / .csv 文件后自动分析三轴驱动器'
                              '总故障位(STAT_ErrorActiv)与具体故障码')
        self.lbl_sum.setWordWrap(True)
        self.lbl_sum.setStyleSheet('color:#d8e0e8;')
        bar.addWidget(self.lbl_sum, 1)

        self.cmb_vendor = QComboBox()
        self.cmb_vendor.setToolTip('驱动器故障字解析协议（默认按 PitchStatus3 供应商代号自动识别）')
        self.refresh_vendor_options()
        bar.addWidget(self.cmb_vendor)

        self.lbl_note = QLabel('L段=bit0-15 / H段=bit16-29 · 点击故障项可直接联动看波形')
        self.lbl_note.setStyleSheet('color:#7d8b99;font-size:11px;')
        bar.addWidget(self.lbl_note)
        outer.addLayout(bar)

        # 三轴卡片网格
        self.grid_host = QWidget()
        self.grid = QGridLayout(self.grid_host)
        self.grid.setContentsMargins(0, 0, 0, 0)
        self.grid.setSpacing(6)
        self.grid_host.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        outer.addWidget(self.grid_host, 1)

        self._placeholder = QLabel('尚未加载数据')
        self._placeholder.setAlignment(Qt.AlignCenter)
        self._placeholder.setStyleSheet('color:#7d8b99;')
        self.grid.addWidget(self._placeholder, 0, 0, 1, 3)

    # ---------------- 数据填充 ----------------
    def set_result(self, res):
        self.result = res
        while self.grid.count():
            it = self.grid.takeAt(0)
            w = it.widget()
            if w is not None:
                w.setParent(None)
                w.deleteLater()
        self._cards = {}
        is_light = (self._theme == 'light')
        dim_col = '#64748b' if is_light else '#7d8b99'
        if res is None:
            self.badge.setText('—')
            self.badge.setStyleSheet(_badge_css('dim', self._theme))
            self.lbl_sum.setText('尚未加载数据，打开 .sec / .csv 文件后自动分析三轴驱动器'
                                  '总故障位(STAT_ErrorActiv)与具体故障码')
            self.lbl_sum.setStyleSheet('color:%s;' % ('#1e293b' if is_light else '#d8e0e8'))
            self._placeholder = QLabel('尚未加载数据')
            self._placeholder.setAlignment(Qt.AlignCenter)
            self._placeholder.setStyleSheet('color:%s;' % dim_col)
            self.grid.addWidget(self._placeholder, 0, 0, 1, 3)
            return

        cov = (res.meta or {}).get('pfu_coverage', {}) or {}
        infos = []
        for a in (1, 2, 3):
            info = self._axis_info(res, a, cov)
            infos.append(info)
            card = self._make_card(info)
            self._cards[a] = card
            self.grid.addWidget(card, 0, a - 1)

        # 顶部诊断条
        active_axes = [i for i in infos if i['active'] or i['eb_at_trigger']]
        seen_axes = [i for i in infos if i['seen'] or i['eb_seen']]
        if active_axes:
            self.badge.setText('触发中')
            self.badge.setStyleSheet(_badge_css('bad', self._theme))
        elif seen_axes:
            self.badge.setText('曾触发')
            self.badge.setStyleSheet(_badge_css('warn', self._theme))
        else:
            self.badge.setText('正常')
            self.badge.setStyleSheet(_badge_css('good', self._theme))

        has_any = any(i['active'] or i['seen'] or i['eb_seen'] for i in infos)
        self.has_alert = bool(has_any)
        if not has_any:
            self.lbl_sum.setText(
                '三轴驱动器总故障位(STAT_ErrorActiv)与具体故障码(PFU32)均未触发。')
        else:
            parts = []
            for i in seen_axes:
                bits = []
                if i['eb_seen']:
                    bits.append('总故障位(%d次, %.1fs)' % (i['eb_edges'], i['eb_dur']))
                codes = '/'.join(c['code'] for c in i['seen'])
                if codes:
                    bits.append('具体故障: %s' % codes)
                parts.append('轴%d[%s]' % (i['axis'], '；'.join(bits)))
            self.lbl_sum.setText('检测到驱动器故障：' + ' ，'.join(parts))

    def _axis_info(self, res, a, cov):
        """汇总单轴的故障事实（供卡片渲染与诊断条使用）"""
        sigs = res.axes.get(a, {}) or {}
        vinfo = axis_vendor_info(res, a)
        c = cov.get(str(a)) or cov.get(a) or {}

        active, seen = [], []
        for k, s in fault_bits_of(res, a):
            if s.v is None or len(s.v) == 0:
                continue
            meta = s.meta or {}
            v = np.nan_to_num(s.v, nan=0.0)
            nz = np.where(v > 0)[0]
            if not len(nz):
                continue
            item = {
                'key': k,
                'code': meta.get('code', '?'),
                'bit': meta.get('bit', 99),
                'level': meta.get('level', 'trip'),
                'label': s.label,
                'start_idx': int(nz[0]),
                'end_idx': int(nz[-1]),
                'start_t': (float(res.t[nz[0]])
                            if len(res.t) > nz[0] else None),
                'end_t': (float(res.t[nz[-1]])
                          if len(res.t) > nz[-1] else None),
            }
            seen.append(item)

        # 总故障位 STAT_ErrorActiv
        eb_key = 'gPitch%dStatus2.bit2_STAT_ErrorActiv' % a
        eb = sigs.get(eb_key)
        eb_present = eb is not None and eb.v is not None and len(eb.v) > 0
        eb_seen = False
        eb_edges = 0
        eb_dur = 0.0
        eb_first_t = None
        eb_last_t = None
        eb_at_trigger = False
        if eb_present:
            ev = np.nan_to_num(eb.v, nan=0.0) > 0
            nz = np.where(ev)[0]
            if len(nz):
                eb_seen = True
                eb_edges = int(np.sum(
                    np.diff(np.concatenate(([0], ev.astype(np.int8)))) == 1))
                if len(res.t) == len(ev) and len(ev) > 1:
                    dt_arr = np.diff(res.t)
                    ok = np.isfinite(dt_arr) & (dt_arr > 0)
                    eb_dur = float(np.sum(np.where(ok, dt_arr, 0.0)[ev[:-1]]))
                eb_first_t = float(res.t[nz[0]]) if len(res.t) > nz[0] else None
                eb_last_t = float(res.t[nz[-1]]) if len(res.t) > nz[-1] else None
                trig = trigger_index_of(res)
                if trig is not None and 0 <= trig < len(ev):
                    eb_at_trigger = bool(ev[trig])

        # 当前时刻（触发点）是否置位
        trig_idx = trigger_index_of(res)
        if trig_idx is None:
            trig_idx = len(res.t) // 2 if len(res.t) else 0
        active = [it for it in seen
                  if 0 <= trig_idx < len(res.t)
                  and it['start_idx'] <= trig_idx <= it['end_idx']]

        # 当前帧原始字
        raw = sigs.get('PFU32_%d_raw' % a)
        raw_val = 0
        frame_label = ''
        if raw is not None and raw.v is not None and len(raw.v):
            i = min(max(int(trig_idx), 0), len(raw.v) - 1)
            try:
                raw_val = int(raw.v[i])
            except (TypeError, ValueError):
                raw_val = 0
            frame_label = decode_frame_desktop(
                raw_val, vinfo['vendorKey']).get('frame_label', '')

        return {
            'axis': a,
            'vendor': c.get('vendor') or vinfo['vendor'],
            'vendorKey': vinfo['vendorKey'],
            'frameMode': vinfo['frameMode'],
            'pending': vinfo['pending'],
            'hasL': c.get('hasL', vinfo['hasL']),
            'hasH': c.get('hasH', vinfo['hasH']),
            'hasNum': c.get('hasNum', vinfo['hasNum']),
            'overrideVendor': c.get('overrideVendor') or '',
            'active': active,
            'seen': seen,
            'rawVal': raw_val,
            'frameLabel': frame_label,
            'eb_present': eb_present,
            'eb_key': eb_key,
            'eb_seen': eb_seen,
            'eb_edges': eb_edges,
            'eb_dur': eb_dur,
            'eb_first_t': eb_first_t,
            'eb_last_t': eb_last_t,
            'eb_at_trigger': eb_at_trigger,
        }

    def _make_card(self, info):
        is_light = (self._theme == 'light')
        fired = bool(info['active']) or info['eb_at_trigger']
        ever = fired or bool(info['seen']) or info['eb_seen']
        card = QFrame()
        card.setObjectName('faultCard')
        card.setFrameShape(QFrame.StyledPanel)
        if is_light:
            border = '#f87171' if fired else ('#f59e0b' if ever else '#cbd5e1')
            bg = '#fff5f5' if fired else ('#fffbeb' if ever else '#ffffff')
            dim_col = '#64748b'
            sub_col = '#475569'
            link_col = '#2563eb'
            link_hover = '#1d4ed8'
            ok_col = '#15803d'
            warn_col = '#b45309'
            bad_col = '#dc2626'
            wbtn_css = (
                'QPushButton{border:1px solid #cbd5e1;border-radius:4px;'
                'padding:2px 8px;font-size:11px;background:#f8fafc;color:#1e293b;}'
                'QPushButton:hover{border-color:#2563eb;color:#1d4ed8;background:#eff6ff;}'
            )
        else:
            border = '#e5484d' if fired else ('#f5a524' if ever else '#2a3540')
            bg = 'rgba(229,72,77,0.08)' if fired else ('rgba(245,165,36,0.07)' if ever else '#1e262f')
            dim_col = '#7d8b99'
            sub_col = '#9fb0c2'
            link_col = '#79c0ff'
            link_hover = '#ffffff'
            ok_col = '#4cc38a'
            warn_col = '#f5a524'
            bad_col = '#f87171'
            wbtn_css = (
                'QPushButton{border:1px solid #3d4d5c;border-radius:4px;'
                'padding:2px 8px;font-size:11px;background:#171d24;color:#d8e0e8;}'
                'QPushButton:hover{border-color:#2f81f7;color:#ffffff;background:#26303a;}'
            )
        card.setStyleSheet(
            'QFrame#faultCard{background:%s;border:1px solid %s;border-radius:6px;}'
            % (bg, border))

        lay = QVBoxLayout(card)
        lay.setContentsMargins(10, 8, 10, 8)
        lay.setSpacing(6)

        # --- 卡头：轴号 + 状态徽标 + 原始字 ---
        head = QHBoxLayout()
        head.setSpacing(6)
        lb_ax = QLabel('轴%d' % info['axis'])
        ax_col = AXIS_COLORS.get(info['axis'], '#2f81f7')
        lb_ax.setStyleSheet(
            'font-weight:bold;color:#fff;background:%s;border-radius:4px;'
            'padding:2px 8px;' % ('#e5484d' if fired else ax_col))
        head.addWidget(lb_ax)

        st_txt, st_key = (('触发中', 'bad') if fired
                          else (('曾触发', 'warn') if ever else ('正常', 'good')))
        lb_st = QLabel(st_txt)
        lb_st.setStyleSheet(_badge_css(st_key, self._theme))
        head.addWidget(lb_st)

        lb_hex = QLabel('0x%08X %s' % (info['rawVal'], info['frameLabel']))
        lb_hex.setStyleSheet(
            'color:%s;background:transparent;border:none;font-family:Consolas,monospace;font-size:11px;'
            % dim_col)
        head.addWidget(lb_hex)
        head.addStretch(1)

        if ever:
            b_wave = QPushButton('看波形')
            b_wave.setToolTip('一键新建页面画出该轴故障位及位置/速度/电流，并聚焦到故障时刻')
            b_wave.setStyleSheet(wbtn_css)
            b_wave.clicked.connect(lambda _=False, i=info: self._jump_axis(i))
            head.addWidget(b_wave)
        lay.addLayout(head)

        # --- 驱动器总故障位 ---
        sub1 = QVBoxLayout()
        sub1.setSpacing(2)
        h1 = QHBoxLayout()
        h1.setSpacing(4)
        lb1 = QLabel('驱动器总故障位 (PitchStatus2.bit2)')
        lb1.setStyleSheet(
            'color:%s;background:transparent;border:none;font-size:11px;font-weight:bold;'
            % sub_col)
        h1.addWidget(lb1)
        h1.addStretch(1)
        if info['eb_present']:
            b_eb = QPushButton('看总故障位')
            b_eb.setStyleSheet(
                'QPushButton{border:none;background:transparent;color:%s;font-size:11px;}'
                'QPushButton:hover{text-decoration:underline;color:%s;}'
                % (link_col, link_hover))
            b_eb.clicked.connect(lambda _=False, i=info: self._jump_eb(i))
            h1.addWidget(b_eb)
        sub1.addLayout(h1)

        if not info['eb_present']:
            eb_txt, eb_css = '未配置 STAT_ErrorActiv', 'color:%s;' % dim_col
        elif info['eb_seen']:
            extra = ('首次 %.2fs' % info['eb_first_t']
                     if info['eb_first_t'] is not None else '')
            eb_txt = '触发点=%d · 共%d次 (%.1fs%s)' % (
                1 if info['eb_at_trigger'] else 0, info['eb_edges'],
                info['eb_dur'], (', ' + extra) if extra else '')
            eb_css = ('color:%s;font-weight:600;' % bad_col
                      if info['eb_at_trigger'] else 'color:%s;font-weight:600;' % warn_col)
        else:
            eb_txt, eb_css = '全程 0（未触发）', 'color:%s;' % ok_col
        lb_ebv = QLabel(eb_txt)
        lb_ebv.setStyleSheet(eb_css + 'background:transparent;border:none;font-size:11px;')
        sub1.addWidget(lb_ebv)
        lay.addLayout(sub1)

        # --- 驱动器具体故障（含每轴独立供应商选择）---
        h2 = QHBoxLayout()
        h2.setSpacing(4)
        lb2 = QLabel('驱动器具体故障')
        lb2.setStyleSheet(
            'color:%s;background:transparent;border:none;font-size:11px;font-weight:bold;'
            % sub_col)
        h2.addWidget(lb2)

        cmb_ax = QComboBox()
        cmb_ax.setStyleSheet('font-size:11px;padding:1px 6px;')
        cmb_ax.setToolTip('单独切换轴%d的故障字解析协议' % info['axis'])
        cmb_ax.addItem('自动(%s)' % info['vendor'], '')
        for i, sp in enumerate(VF.list_vendor_specs()):
            lbl = '%d - %s%s' % (
                i, sp.get('name') or sp.get('key'),
                ' (解析待定)' if sp.get('pending') else '')
            cmb_ax.addItem(lbl, sp.get('key'))
        ov = info.get('overrideVendor') or ''
        ov_idx = cmb_ax.findData(ov)
        cmb_ax.setCurrentIndex(ov_idx if ov_idx >= 0 else 0)
        cmb_ax.currentIndexChanged.connect(
            lambda _i, ax=info['axis'], c=cmb_ax:
                self.axisVendorChanged.emit(ax, c.currentData() or ''))
        h2.addWidget(cmb_ax)

        h2.addStretch(1)
        lb_cov = QLabel('L段%s H段%s Num%s' % (
            '●' if info['hasL'] else '○',
            '●' if info['hasH'] else '○',
            '●' if info['hasNum'] else '○'))
        lb_cov.setStyleSheet(
            'color:%s;background:transparent;border:none;font-size:11px;' % dim_col)
        lb_cov.setToolTip('段覆盖：● 该段在记录期内出现过 · ○ 无数据（≠无故障）')
        h2.addWidget(lb_cov)
        lay.addLayout(h2)

        chips = QWidget()
        chips.setStyleSheet('background:transparent;border:none;')
        cl = QVBoxLayout(chips)
        cl.setContentsMargins(0, 0, 0, 0)
        cl.setSpacing(3)
        if info['pending']:
            lb_p = QLabel('该供应商故障位定义待补充（仅显示原始位）')
            lb_p.setStyleSheet('color:%s;font-size:11px;' % warn_col)
            cl.addWidget(lb_p)
        if info['seen']:
            for it in info['seen'][:12]:
                cl.addWidget(self._make_chip(info, it))
            if len(info['seen']) > 12:
                lb_more = QLabel('… 另有 %d 个故障位' % (len(info['seen']) - 12))
                lb_more.setStyleSheet('color:%s;font-size:11px;' % dim_col)
                cl.addWidget(lb_more)
        else:
            miss = []
            if not info['hasL']:
                miss.append('L段')
            if info['frameMode'] == 'ssb' and not info['hasH']:
                miss.append('H段')
            if not info['hasNum']:
                miss.append('Num帧')
            txt = '记录期内无故障'
            if miss:
                txt += '（但无%s，相关位无数据≠无故障）' % '、'.join(miss)
            lb_ok = QLabel(txt)
            lb_ok.setStyleSheet(
                'color:%s;background:transparent;border:none;font-size:11px;' % ok_col)
            lb_ok.setWordWrap(True)
            cl.addWidget(lb_ok)
        cl.addStretch(1)
        lay.addWidget(chips, 1)
        return card

    def _make_chip(self, info, it):
        is_light = (self._theme == 'light')
        is_alarm = it['level'] == 'alarm'
        is_bit = it['level'] == 'bit'
        lvl_txt = 'BIT' if is_bit else ('报警' if is_alarm else '停机')
        lvl_bg = '#b45309' if (is_alarm or is_bit) else '#e5484d'

        t_txt = ''
        if it['start_t'] is not None:
            if it['end_t'] is not None and it['end_t'] > it['start_t']:
                t_txt = '%.1f~%.1fs' % (it['start_t'], it['end_t'])
            else:
                t_txt = '%.1fs' % it['start_t']
        else:
            t_txt = '[%d..%d]' % (it['start_idx'], it['end_idx'])

        b = QPushButton()
        b.setCursor(Qt.PointingHandCursor)
        b.setToolTip('点击绘出该具体故障位曲线并标出首次触发时刻')
        if is_light:
            b.setStyleSheet(
                'QPushButton{border:1px solid #cbd5e1;border-radius:4px;'
                'background:#ffffff;text-align:left;padding:2px 6px;font-size:11px;}'
                'QPushButton:hover{border-color:#2563eb;background:#f1f5f9;}')
            nm_col, tm_col = '#1e293b', '#64748b'
        else:
            b.setStyleSheet(
                'QPushButton{border:1px solid #2a3540;border-radius:4px;'
                'background:#171d24;text-align:left;padding:2px 6px;font-size:11px;}'
                'QPushButton:hover{border-color:#2f81f7;background:#26303a;}')
            nm_col, tm_col = '#d8e0e8', '#7d8b99'
        inner = QHBoxLayout(b)
        inner.setContentsMargins(2, 0, 2, 0)
        inner.setSpacing(6)
        lb_lv = QLabel(lvl_txt)
        lb_lv.setStyleSheet(
            'color:#fff;background:%s;border-radius:3px;padding:0 5px;'
            'font-size:10px;border:none;' % lvl_bg)
        inner.addWidget(lb_lv)
        lb_nm = QLabel(it['label'])
        lb_nm.setStyleSheet(
            'color:%s;font-size:11px;background:transparent;border:none;' % nm_col)
        inner.addWidget(lb_nm, 1)
        lb_t = QLabel(t_txt)
        lb_t.setStyleSheet(
            'color:%s;font-family:Consolas,monospace;font-size:10px;'
            'background:transparent;border:none;' % tm_col)
        inner.addWidget(lb_t)

        b.clicked.connect(
            lambda _=False, i=info, x=it: self._jump_chip(i, x))
        return b

    # ---------------- 联动 ----------------
    def _jump_chip(self, info, it):
        self.faultJumpRequested.emit(
            info['axis'],
            [{'key': it['key'], 'label': it['label'], 't': it['start_t']}])

    def _jump_eb(self, info):
        self.faultJumpRequested.emit(
            info['axis'],
            [{'key': info['eb_key'], 'label': '驱动器总故障位',
              't': info['eb_first_t']}])

    def _jump_axis(self, info):
        keys = [{'key': it['key'], 'label': it['label'], 't': it['start_t']}
                for it in info['seen']]
        if not keys:
            return
        self.faultJumpRequested.emit(info['axis'], keys)


# ============================================================
# 配置编辑弹窗（对应 Web 版 /config：供应商故障字解析 + 映射配置）
# ============================================================
class ConfigEditorDialog(QDialog):
    """可视化编辑供应商驱动器故障字位表与映射配置文件"""

    vendorSaved = Signal()
    mappingSaved = Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle('⚙ 配置编辑（协议映射 & 供应商故障字）')
        self.resize(920, 620)
        self._cur_vendor = None
        self._cur_mapping = None
        self._build()
        self._load_lists()

    def _build(self):
        lay = QVBoxLayout(self)
        self.tabs = QTabWidget()
        lay.addWidget(self.tabs, 1)

        # ---- Tab 1: 供应商故障字解析 ----
        w_vf = QWidget()
        v_vf = QVBoxLayout(w_vf)
        top = QHBoxLayout()
        top.addWidget(QLabel('供应商:'))
        self.cmb_vf = QComboBox()
        self.cmb_vf.currentIndexChanged.connect(self._on_vf_selected)
        top.addWidget(self.cmb_vf, 1)
        top.addWidget(QLabel('名称:'))
        self.ed_vf_name = QLineEdit()
        top.addWidget(self.ed_vf_name, 1)
        # 帧结构由数据里的 Bit31/Bit30 自动判定，不再让用户手选
        lbl_fm = QLabel('帧结构:')
        lbl_fm.setVisible(False)
        top.addWidget(lbl_fm)
        self.cmb_vf_fm = QComboBox()
        self.cmb_vf_fm.addItem('L16+H14 (电力电子2.5代)', 'l16h14')
        self.cmb_vf_fm.addItem('L30 (bit0~29 单L帧)', 'l30')
        self.cmb_vf_fm.addItem('L30+H4 (SSB)', 'ssb')
        self.cmb_vf_fm.setVisible(False)
        top.addWidget(self.cmb_vf_fm)
        v_vf.addLayout(top)

        self.tbl_vf = QTableWidget(0, 4)
        self.tbl_vf.setHorizontalHeaderLabels(
            ['Bit 位', '段', '故障代码 (code)', '故障名称 (desc)'])
        self.tbl_vf.horizontalHeader().setSectionResizeMode(3, QHeaderView.Stretch)
        self.tbl_vf.verticalHeader().setVisible(False)
        v_vf.addWidget(self.tbl_vf, 1)

        bar_vf = QHBoxLayout()
        b_fill = QPushButton('补全 bit0~29')
        b_fill.clicked.connect(self._fill_30)
        b_add = QPushButton('＋ 添加 Bit 行')
        b_add.clicked.connect(self._add_vf_row)
        b_del = QPushButton('－ 删除选中行')
        b_del.clicked.connect(self._del_vf_row)
        b_rst = QPushButton('↺ 恢复默认')
        b_rst.clicked.connect(self._reset_vf)
        b_save = QPushButton('💾 保存故障字配置')
        b_save.clicked.connect(self._save_vf)
        for b in (b_fill, b_add, b_del, b_rst):
            bar_vf.addWidget(b)
        bar_vf.addStretch(1)
        bar_vf.addWidget(b_save)
        v_vf.addLayout(bar_vf)
        self.tabs.addTab(w_vf, '驱动器故障字解析')

        # ---- Tab 2: 映射配置 JSON ----
        w_mp = QWidget()
        v_mp = QVBoxLayout(w_mp)
        top_m = QHBoxLayout()
        top_m.addWidget(QLabel('配置文件:'))
        self.cmb_mp = QComboBox()
        self.cmb_mp.currentIndexChanged.connect(self._on_mp_selected)
        top_m.addWidget(self.cmb_mp, 1)
        b_save_m = QPushButton('💾 保存映射配置')
        b_save_m.clicked.connect(self._save_mp)
        top_m.addWidget(b_save_m)
        v_mp.addLayout(top_m)

        self.ed_mp_json = QTextEdit()
        self.ed_mp_json.setFont(QFont('Consolas', 10))
        v_mp.addWidget(self.ed_mp_json, 1)
        self.tabs.addTab(w_mp, '协议映射配置 (JSON)')

    def _load_lists(self):
        self.cmb_vf.blockSignals(True)
        self.cmb_vf.clear()
        for sp in VF.list_vendor_specs():
            tag = ' [待定]' if sp.get('pending') else (' [已改]' if sp.get('is_customized') else '')
            self.cmb_vf.addItem('%s (%s)%s' % (sp['name'], sp['key'], tag), sp['key'])
        self.cmb_vf.blockSignals(False)
        if self.cmb_vf.count():
            self._on_vf_selected(0)

        self.cmb_mp.blockSignals(True)
        self.cmb_mp.clear()
        for nm in (paths.list_mapping_configs() or [paths.DEFAULT_MAPPING_NAME]):
            self.cmb_mp.addItem(nm, nm)
        self.cmb_mp.blockSignals(False)
        if self.cmb_mp.count():
            self._on_mp_selected(0)

    def _on_vf_selected(self, _idx):
        key = self.cmb_vf.currentData()
        if not key:
            return
        sp = VF.export_vendor_spec(key)
        if not sp:
            return
        self._cur_vendor = key
        self.ed_vf_name.setText(sp.get('name', key))
        fi = self.cmb_vf_fm.findData(sp.get('frame_mode', 'l30'))
        self.cmb_vf_fm.setCurrentIndex(fi if fi >= 0 else 1)
        bits = sp.get('bits') or []
        self.tbl_vf.setRowCount(0)
        for r in bits:
            self._append_vf_row(r['bit'], r.get('code', ''), r.get('desc', ''),
                                r.get('level', 'trip'))

    def _append_vf_row(self, bit, code, desc, level='trip'):
        row = self.tbl_vf.rowCount()
        self.tbl_vf.insertRow(row)
        sp = QSpinBox()
        sp.setRange(0, 31)
        sp.setValue(int(bit))
        self.tbl_vf.setCellWidget(row, 0, sp)
        # 段与供应商无关：bit0~15 = L 段，bit16~31 = H 段（主控记录格式）
        seg = 'H' if int(bit) >= 16 else 'L'
        it_seg = QTableWidgetItem(seg)
        it_seg.setFlags(Qt.ItemIsEnabled | Qt.ItemIsSelectable)
        # 等级列已移除：把原有等级挂在段单元格上，保存时按名称推导（见 _derive_vf_level）
        it_seg.setData(Qt.UserRole, level or 'trip')
        self.tbl_vf.setItem(row, 1, it_seg)
        self.tbl_vf.setItem(row, 2, QTableWidgetItem(str(code or '')))
        self.tbl_vf.setItem(row, 3, QTableWidgetItem(str(desc or '')))

    @staticmethod
    def _derive_vf_level(desc, prev):
        """等级列已移除，按名称推导：预留/空 → reserved（原本「仅Bit位」的保持 bit），
        其余沿用已有报警等级。"""
        d = (desc or '').strip()
        if not d or d == '预留' or d.startswith('帧标识'):
            return 'bit' if prev == 'bit' else 'reserved'
        if prev == 'alarm':
            return 'alarm'
        return 'trip'

    def _add_vf_row(self):
        used = set()
        for r in range(self.tbl_vf.rowCount()):
            w = self.tbl_vf.cellWidget(r, 0)
            if w is not None:
                used.add(w.value())
        nxt = next((b for b in range(34) if b not in used), 0)
        self._append_vf_row(nxt, 'Bit%02d' % nxt, '')

    def _del_vf_row(self):
        r = self.tbl_vf.currentRow()
        if r >= 0:
            self.tbl_vf.removeRow(r)

    def _fill_30(self):
        used = set()
        for r in range(self.tbl_vf.rowCount()):
            w = self.tbl_vf.cellWidget(r, 0)
            if w is not None:
                used.add(w.value())
        for b in range(30):
            if b not in used:
                # 补全的占位行保持「仅Bit位」，与待定供应商内置默认一致
                self._append_vf_row(b, 'Bit%02d' % b, '', 'bit')

    def _save_vf(self):
        if not self._cur_vendor:
            return
        bits = []
        for r in range(self.tbl_vf.rowCount()):
            w_bit = self.tbl_vf.cellWidget(r, 0)
            it_seg = self.tbl_vf.item(r, 1)
            it_code = self.tbl_vf.item(r, 2)
            it_desc = self.tbl_vf.item(r, 3)
            prev_lvl = it_seg.data(Qt.UserRole) if it_seg else 'trip'
            desc = it_desc.text().strip() if it_desc else ''
            bits.append({
                'bit': w_bit.value() if w_bit else 0,
                'code': it_code.text().strip() if it_code else '',
                'desc': desc,
                'level': self._derive_vf_level(desc, prev_lvl),
            })
        try:
            VF.save_vendor_spec(
                self._cur_vendor,
                self.ed_vf_name.text().strip(),
                self.cmb_vf_fm.currentData() or 'l30',
                bits,
            )
            self._load_lists()
            self.vendorSaved.emit()
            QMessageBox.information(self, '完成', '已保存供应商故障字配置并立即生效')
        except Exception as e:
            QMessageBox.critical(self, '保存失败', str(e))

    def _reset_vf(self):
        if not self._cur_vendor:
            return
        if QMessageBox.question(self, '确认', '确定恢复内置默认故障字表？') != QMessageBox.Yes:
            return
        VF.reset_vendor_spec(self._cur_vendor)
        self._load_lists()
        self.vendorSaved.emit()

    def _on_mp_selected(self, _idx):
        nm = self.cmb_mp.currentData()
        if not nm:
            return
        p = os.path.join(paths.MAPPINGS_DIR, nm + '.json')
        if os.path.isfile(p):
            self._cur_mapping = nm
            with open(p, 'r', encoding='utf-8') as f:
                self.ed_mp_json.setPlainText(f.read())

    def _save_mp(self):
        if not self._cur_mapping:
            return
        try:
            obj = json.loads(self.ed_mp_json.toPlainText())
            p = os.path.join(paths.MAPPINGS_DIR, self._cur_mapping + '.json')
            with open(p, 'w', encoding='utf-8') as f:
                json.dump(obj, f, ensure_ascii=False, indent=2)
            self.mappingSaved.emit(self._cur_mapping)
            QMessageBox.information(self, '完成', '已保存映射配置: ' + self._cur_mapping)
        except Exception as e:
            QMessageBox.critical(self, '保存失败', str(e))


# ============================================================
# 可折叠左侧信号树的水平分隔条
# ============================================================
class _TreeToggleHandle(QSplitterHandle):
    """分隔条把手：中央嵌入一个 ‹ / › 按钮，点击关闭/展开左侧信号树。

    仅按钮区域响应点击切换；把手上下其余区域可正常左右拖动调整左侧宽度。
    """

    def __init__(self, orientation, parent):
        super().__init__(orientation, parent)
        self._theme = getattr(parent, '_theme', 'dark')
        self.btn = QPushButton('‹', self)
        self.btn.setToolTip('关闭左侧信号树')
        self.btn.setFixedSize(14, 48)
        self.btn.setCursor(Qt.ArrowCursor)
        self.set_theme(self._theme)
        self.btn.clicked.connect(lambda: parent.toggle_tree())
        self._place()

    def set_theme(self, theme):
        self._theme = 'light' if theme == 'light' else 'dark'
        if self._theme == 'light':
            self.btn.setStyleSheet(
                'QPushButton{background:#ffffff;border:1px solid #cbd5e1;'
                'border-radius:3px;color:#475569;font-size:13px;padding:0;}'
                'QPushButton:hover{background:#2563eb;border-color:#2563eb;color:#ffffff;}')
        else:
            self.btn.setStyleSheet(
                'QPushButton{background:#1e262f;border:1px solid #2a3540;'
                'border-radius:3px;color:#8b98a5;font-size:13px;padding:0;}'
                'QPushButton:hover{background:#2f81f7;border-color:#2f81f7;color:#ffffff;}')
        self.update()

    def _place(self):
        # 水平分隔条：按钮水平居中、垂直居中
        self.btn.move(max(0, (self.width() - self.btn.width()) // 2),
                      max(0, (self.height() - self.btn.height()) // 2))

    def resizeEvent(self, ev):
        super().resizeEvent(ev)
        self._place()

    def paintEvent(self, ev):
        super().paintEvent(ev)
        p = QPainter(self)
        is_light = (self._theme == 'light')
        p.fillRect(self.rect(), QColor('#eef2f6' if is_light else '#171d24'))
        cx = self.width() // 2
        cy = self.height() // 2
        p.setPen(QColor('#cbd5e1' if is_light else '#2a3540'))
        p.drawLine(0, 0, 0, self.height())
        p.drawLine(self.width() - 1, 0, self.width() - 1, self.height())
        p.setPen(QColor('#94a3b8' if is_light else '#3d4d5c'))
        for dy in range(-38, -26, 4):
            p.drawLine(cx - 2, cy + dy, cx + 2, cy + dy)
        for dy in range(28, 40, 4):
            p.drawLine(cx - 2, cy + dy, cx + 2, cy + dy)
        p.end()

    def update_arrow(self, collapsed):
        self.btn.setText('›' if collapsed else '‹')
        self.btn.setToolTip('展开左侧信号树' if collapsed else '关闭左侧信号树')


class TreeToggleSplitter(QSplitter):
    """左侧可拖动调节宽度并支持一键关闭/展开的水平 QSplitter。"""

    def __init__(self, orientation, parent=None):
        super().__init__(orientation, parent)
        self._theme = 'dark'
        self._collapsed = False
        self._saved_sizes = None
        self.setHandleWidth(14)
        self.splitterMoved.connect(self._on_splitter_moved)

    def createHandle(self):
        return _TreeToggleHandle(self.orientation(), self)

    def set_theme(self, theme):
        self._theme = 'light' if theme == 'light' else 'dark'
        for i in range(1, self.count()):
            h = self.handle(i)
            if isinstance(h, _TreeToggleHandle):
                h.set_theme(self._theme)

    def _sync_handle_arrows(self):
        for i in range(1, self.count()):
            h = self.handle(i)
            if isinstance(h, _TreeToggleHandle):
                h.update_arrow(self._collapsed)

    def _on_splitter_moved(self, _pos, _index):
        sizes = self.sizes()
        if len(sizes) < 2:
            return
        collapsed = (sizes[0] <= 0)
        if not collapsed and sizes[0] >= 40:
            self._saved_sizes = list(sizes)
        if collapsed != self._collapsed:
            self._collapsed = collapsed
            self._sync_handle_arrows()

    def toggle_tree(self):
        """关闭/展开左侧（index 0）信号树面板。"""
        if self.count() < 2:
            return
        cur = self.sizes()
        total = sum(cur)
        if not self._collapsed:
            if cur[0] >= 40:
                self._saved_sizes = list(cur)
            self._collapsed = True
            self.setSizes([0, total])
        else:
            w0 = self._saved_sizes[0] if self._saved_sizes and self._saved_sizes[0] >= 200 else 380
            if total > 500 and w0 > total - 200:
                w0 = max(200, total - 200)
            self._collapsed = False
            self.setSizes([w0, max(total - w0, 0)])
        self._sync_handle_arrows()

    def is_tree_collapsed(self):
        return self._collapsed


# ============================================================
# 主窗口
# ============================================================
class BufferWindow(QMainWindow):

    def __init__(self, theme=None):
        super().__init__()
        self._theme = 'dark' if theme == 'dark' else 'light'
        self.result = None
        self.worker = None
        self._load_seq = 0
        self._active_dlg = None
        self.setStyleSheet(build_app_qss(self._theme))
        self._build()
        if self._theme != 'dark':
            self.set_theme(self._theme, persist=False)
        self.setWindowTitle(APP_TITLE)
        _ico = paths.icon_path()
        if os.path.isfile(_ico):
            self.setWindowIcon(QIcon(_ico))
        self.resize(1680, 980)
        self.setAcceptDrops(True)

    def closeEvent(self, event):
        if self.worker is not None and self.worker.isRunning():
            self._load_seq += 1
            self.worker.quit()
            self.worker.wait(3000)
        super().closeEvent(event)

    # ---------------- 拖拽打开文件（与 Web 版拖放一致） ----------------
    def dragEnterEvent(self, ev):
        urls = ev.mimeData().urls() if ev.mimeData().hasUrls() else []
        for u in urls:
            p = u.toLocalFile()
            if p and p.lower().endswith(('.sec', '.csv')):
                ev.acceptProposedAction()
                return
        ev.ignore()

    def dragMoveEvent(self, ev):
        self.dragEnterEvent(ev)

    def dropEvent(self, ev):
        for u in ev.mimeData().urls():
            p = u.toLocalFile()
            if p and p.lower().endswith(('.sec', '.csv')):
                ev.acceptProposedAction()
                self.load(p)
                return
        ev.ignore()

    def _build(self):
        from plotpage import MultiPagePlot

        tb = QToolBar()
        tb.setIconSize(QSize(18, 18))
        tb.setMovable(False)
        self.addToolBar(tb)

        # ---- 左侧品牌区（对齐 Web 版 .brand：变桨数据分析 v版本 · 副标题）----
        self.lbl_logo = QLabel('◈')
        self.lbl_logo.setStyleSheet('color:#2f81f7;font-size:17px;font-weight:bold;')
        tb.addWidget(self.lbl_logo)
        self.lbl_title = QLabel('变桨数据分析')
        self.lbl_title.setStyleSheet('font-size:15px;font-weight:600;color:#d8e0e8;letter-spacing:0.3px;')
        tb.addWidget(self.lbl_title)
        _ver = paths.APP_VERSION
        self.lbl_ver = QLabel(_ver if str(_ver).startswith('v') else 'v%s' % _ver)
        self.lbl_ver.setStyleSheet(
            'font-size:11px;font-family:Consolas,monospace;font-weight:600;color:#9ec5ff;'
            'background:rgba(47,129,247,0.16);border:1px solid rgba(47,129,247,0.42);'
            'border-radius:10px;padding:1px 8px;')
        tb.addWidget(self.lbl_ver)
        # Git 提交号徽标：与版本号同款式，取不到提交号时不显示
        self.lbl_commit = QLabel(paths.APP_COMMIT or '')
        if paths.APP_COMMIT:
            self.lbl_commit.setToolTip('Git 提交 %s' % paths.APP_COMMIT)
        self.lbl_commit.setStyleSheet(
            'font-size:11px;font-family:Consolas,monospace;font-weight:600;color:#9ec5ff;'
            'background:rgba(47,129,247,0.16);border:1px solid rgba(47,129,247,0.42);'
            'border-radius:10px;padding:1px 8px;')
        self.lbl_commit.setVisible(bool(paths.APP_COMMIT))
        tb.addWidget(self.lbl_commit)
        # 副标题 brandSub：Buffer(.sec) · 供应商（加载后更新）
        self.lbl_brand_sub = QLabel('Buffer(.sec/.csv)')
        self.lbl_brand_sub.setStyleSheet('color:#7d8b99;font-size:11px;font-family:Consolas,monospace;')
        tb.addWidget(self.lbl_brand_sub)
        tb.addSeparator()

        # ---- 当前文件名（对齐 Web 版 #currentFileName，点击看文件信息）----
        self.btn_current_file = QPushButton('未打开文件 · 文件信息')
        self.btn_current_file.setToolTip('点击查看当前文件详细信息')
        self.btn_current_file.setStyleSheet(
            'QPushButton{background:rgba(47,129,247,0.12);border:1px solid rgba(47,129,247,0.35);'
            'border-radius:4px;padding:2px 10px;color:#c9d1d9;font-family:Consolas,monospace;font-size:12px;}'
            'QPushButton:hover{background:rgba(47,129,247,0.24);border-color:rgba(88,166,255,0.7);color:#ffffff;}')
        self.btn_current_file.clicked.connect(self.show_file_info)
        tb.addWidget(self.btn_current_file)

        # ---- 右侧操作区（对齐 Web 版 .actions）----
        sp = QWidget()
        sp.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
        tb.addWidget(sp)

        a = tb.addAction('打开 Buffer')
        a.triggered.connect(self.open_file)
        a2b = tb.addAction('导出 CSV')
        a2b.setToolTip('与 Web 版一致：导出解密后的原始宽表 CSV（全部通道 × 全部行）')
        a2b.triggered.connect(self.export_raw_csv)
        tb.addSeparator()

        # ---- 映射配置（对齐 Web 版 selMapping：纯下拉，选项文本「配置: <name>」）----
        self.cmb_mapping = QComboBox()
        self.cmb_mapping.setToolTip(
            '通道→协议字段映射表（resources/mappings/*.json）。'
            '不同机型/记录版本的通道名不同，切换后会按当前文件重新解析。')
        for name in (paths.list_mapping_configs() or [paths.DEFAULT_MAPPING_NAME]):
            self.cmb_mapping.addItem('配置: %s' % name, name)
        _cur_map = os.environ.get('PITCH_MAPPING_CONFIG') or paths.DEFAULT_MAPPING_NAME
        _idx = self.cmb_mapping.findData(_cur_map)
        if _idx >= 0:
            self.cmb_mapping.setCurrentIndex(_idx)
        self.cmb_mapping.currentIndexChanged.connect(self._on_mapping_changed)
        tb.addWidget(self.cmb_mapping)

        a5 = tb.addAction('配置编辑')
        a5.setToolTip('编辑协议映射配置与各供应商驱动器故障字解析表')
        a5.triggered.connect(self.open_config_editor)

        tb.addSeparator()
        # ---- Antigravity 风格 深色 / 浅色 界面切换分段控件 ----
        self.theme_switch = QFrame()
        self.theme_switch.setObjectName('themeSwitch')
        ts_lay = QHBoxLayout(self.theme_switch)
        ts_lay.setContentsMargins(2, 2, 2, 2)
        ts_lay.setSpacing(2)

        self.btn_theme_dark = QPushButton('深色')
        self.btn_theme_dark.setObjectName('themeBtn')
        self.btn_theme_dark.setCheckable(True)
        self.btn_theme_dark.setChecked(self._theme != 'light')
        self.btn_theme_dark.setToolTip('切换为深色主题')
        self.btn_theme_dark.clicked.connect(lambda: self.set_theme('dark'))
        ts_lay.addWidget(self.btn_theme_dark)

        self.btn_theme_light = QPushButton('浅色')
        self.btn_theme_light.setObjectName('themeBtn')
        self.btn_theme_light.setCheckable(True)
        self.btn_theme_light.setChecked(self._theme == 'light')
        self.btn_theme_light.setToolTip('切换为浅色主题')
        self.btn_theme_light.clicked.connect(lambda: self.set_theme('light'))
        ts_lay.addWidget(self.btn_theme_light)

        tb.addWidget(self.theme_switch)
        self._update_theme_switch_ui()

        self._loading_ui = True
        self.mapping_config = None      # None = 用默认配置
        self.vendor = ''                # '' = 自动识别
        self.vendors = {1: '', 2: '', 3: ''}  # 分轴供应商覆盖（与 Web S.faultVendors 一致）
        self._cur_path = None
        self._loading_ui = False

        main = TreeToggleSplitter(Qt.Horizontal)
        self.main_split = main

        self.tree = BufferTree()
        self.tree.activated.connect(self.on_activated)
        main.addWidget(self.tree)

        right = QSplitter(Qt.Vertical)
        # 水平方向 Ignored：顶部总览页签里的宽表格会撑出很大的 sizeHint，
        # 若不忽略，主 splitter 会按该 sizeHint 抢占水平空间、挤压左侧信号树。
        right.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Expanding)

        top_tabs = QTabWidget()
        self.top_tabs = top_tabs
        self.events = EventPanel()
        self.events.eventClicked.connect(self._on_event_clicked)
        top_tabs.addTab(self.events, '事件时间线')
        # 与 Web 版一致的分析页签（顺序：事件时间线 → 三轴一致性 → 三轴通讯质量 → 驱动器故障分析 → 曲线统计）
        self.compare = ComparePanel()
        self.compare.signalsRequested.connect(self._on_signals_requested)
        top_tabs.addTab(self.compare, '三轴一致性')
        self.comm = CommPanel()
        self.comm.signalsRequested.connect(self._on_signals_requested)
        top_tabs.addTab(self.comm, '三轴通讯质量')
        self.faults = FaultPanel()
        self.faults.faultJumpRequested.connect(self._on_fault_chip_jump)
        self.faults.cmb_vendor.currentIndexChanged.connect(
            self._on_fault_vendor_changed)
        self.faults.axisVendorChanged.connect(self._on_axis_vendor_changed)
        top_tabs.addTab(self.faults, '驱动器故障')
        # 文件信息改为独立浮层（对齐 Web #fileInfoModal），不再占用页签。
        # 保留 self.info_tab 作为纯文本备份，供复制/排查使用（不显示）。
        self.info_tab = QTextEdit()
        self.info_tab.setReadOnly(True)
        self.info_tab.hide()
        self._top_collapsed = False
        top_tabs.setMaximumHeight(400)
        right.addWidget(top_tabs)
        self.right_split = right

        # 对齐 Web 版 tab 交互：点击页签自动展开总览，再次点击已激活页签折叠总览。
        # QTabWidget 原生点击只切换页签；tabBarClicked 发出时 currentIndex 已切换，
        # 故在 mousePress 时记录「点击前的当前页签」用于判断是否再次点击同一页签。
        self._tab_press_index = -1
        _tb = top_tabs.tabBar()
        _tb.installEventFilter(self)
        top_tabs.tabBarClicked.connect(self._on_tab_bar_clicked)

        self.plots = MultiPagePlot()
        self.plots.templateApplied.connect(self._apply_desktop_template)
        self.plots.curvesChanged.connect(self._sync_plotted_tree)

        # 空状态引导页（未加载文件时居中提示，加载后自动切换为绘图区）
        self.empty_guide = QWidget()
        self.empty_guide.setStyleSheet('background:#131820;')
        eg_lay = QVBoxLayout(self.empty_guide)
        eg_lay.addStretch(1)
        eg_card = QFrame()
        eg_card.setObjectName('welcomeCard')
        eg_card.setMaximumWidth(460)
        eg_card.setStyleSheet(
            'QFrame#welcomeCard{background:#171d24;border:1px solid #2a3540;border-radius:10px;}')
        self._eg_card = eg_card
        ec_lay = QVBoxLayout(eg_card)
        ec_lay.setContentsMargins(28, 24, 28, 24)
        ec_lay.setSpacing(10)
        eg_icon = QLabel('〜')
        eg_icon.setAlignment(Qt.AlignCenter)
        eg_icon.setStyleSheet('font-size:32px;color:#2f81f7;font-weight:bold;background:transparent;border:none;')
        self._eg_icon = eg_icon
        ec_lay.addWidget(eg_icon)
        eg_title = QLabel('SPOT · Buffer(.sec) / 解密宽表(.csv) 数据分析')
        eg_title.setAlignment(Qt.AlignCenter)
        eg_title.setStyleSheet('font-size:16px;font-weight:bold;color:#d8e0e8;background:transparent;border:none;')
        self._eg_title = eg_title
        ec_lay.addWidget(eg_title)
        eg_sub = QLabel('请打开 .sec Buffer 或 .csv 解密宽表，也支持直接拖放到窗口中')
        eg_sub.setWordWrap(True)
        eg_sub.setAlignment(Qt.AlignCenter)
        eg_sub.setStyleSheet('font-size:12px;color:#7d8b99;background:transparent;border:none;')
        self._eg_sub = eg_sub
        ec_lay.addWidget(eg_sub)
        eg_btns = QHBoxLayout()
        eg_btns.setSpacing(10)
        b_open = QPushButton('打开文件…')
        b_open.setStyleSheet(
            'QPushButton{background:#2f81f7;color:#ffffff;border:1px solid #2f81f7;border-radius:5px;'
            'padding:7px 16px;font-weight:bold;}QPushButton:hover{background:#4189f8;}')
        b_open.clicked.connect(self.open_file)
        self._eg_open_btn = b_open
        eg_btns.addStretch(1)
        eg_btns.addWidget(b_open)
        eg_btns.addStretch(1)
        ec_lay.addLayout(eg_btns)
        eg_lay.addWidget(eg_card, 0, Qt.AlignHCenter)
        eg_lay.addStretch(1)

        self.plot_stack = QStackedWidget()
        self.plot_stack.addWidget(self.empty_guide)
        self.plot_stack.addWidget(self.plots)
        self.plot_stack.setCurrentIndex(0)
        right.addWidget(self.plot_stack)
        # 对齐 Web 版默认收起上方信息面板（点击页签自动展开，再次点击折叠）
        self._set_top_collapsed(True)

        # 曲线统计：从绘图页下方抽到顶层 tab（与 Web 版 data-tab=stats 一致）
        top_tabs.addTab(self.plots.stats_panel, '曲线统计')

        main.addWidget(right)
        # 左侧信号树固定不参与伸缩，右侧吃掉所有额外空间，避免页面切换/新建时
        # QSplitter 因右侧 sizeHint 波动而重新分配、导致左侧宽度跳动。
        main.setStretchFactor(0, 0)
        main.setStretchFactor(1, 1)
        main.setSizes([400, 1280])

        self.setCentralWidget(main)

        self.status = QStatusBar()
        self.setStatusBar(self.status)
        self.lbl_status = QLabel('就绪 · 请打开或拖入 .sec / .csv 文件')
        self.status.addWidget(self.lbl_status, 1)
        self.lbl_version = QLabel('版本 %s%s' % (
            paths.APP_VERSION,
            (' · %s' % paths.APP_COMMIT) if paths.APP_COMMIT else ''))
        self.lbl_version.setStyleSheet(
            'color:#9ec5ff;background:rgba(47,129,247,0.16);'
            'border:1px solid rgba(47,129,247,0.42);'
            'border-radius:10px;padding:1px 8px;font-weight:bold;margin-right:4px;'
        )
        self.status.addPermanentWidget(self.lbl_version)

        # decode.txt 路径：None 表示用项目默认（resources/decode.txt）
        self.map_path = None

    def _update_theme_switch_ui(self):
        is_light = (self._theme == 'light')
        if not hasattr(self, 'theme_switch'):
            return
        self.btn_theme_dark.blockSignals(True)
        self.btn_theme_light.blockSignals(True)
        self.btn_theme_dark.setChecked(not is_light)
        self.btn_theme_light.setChecked(is_light)
        self.btn_theme_dark.blockSignals(False)
        self.btn_theme_light.blockSignals(False)
        if is_light:
            self.theme_switch.setStyleSheet(
                'QFrame#themeSwitch{background:#e2e8f0;border:1px solid #cbd5e1;border-radius:7px;}')
            btn_css = (
                'QPushButton#themeBtn{background:transparent;border:1px solid transparent;'
                'border-radius:5px;padding:2px 8px;color:#475569;min-height:18px;font-size:11px;}'
                'QPushButton#themeBtn:hover{color:#0f172a;}'
                'QPushButton#themeBtn:checked{background:#ffffff;border:1px solid #cbd5e1;'
                'color:#2563eb;font-weight:bold;}'
            )
            self.btn_theme_dark.setIcon(_make_theme_icon('dark', '#475569'))
            self.btn_theme_light.setIcon(_make_theme_icon('light', '#2563eb'))
        else:
            self.theme_switch.setStyleSheet(
                'QFrame#themeSwitch{background:#11161c;border:1px solid #2a3540;border-radius:7px;}')
            btn_css = (
                'QPushButton#themeBtn{background:transparent;border:1px solid transparent;'
                'border-radius:5px;padding:2px 8px;color:#7d8b99;min-height:18px;font-size:11px;}'
                'QPushButton#themeBtn:hover{color:#d8e0e8;}'
                'QPushButton#themeBtn:checked{background:#26303a;border:1px solid #3d4d5c;'
                'color:#ffffff;font-weight:bold;}'
            )
            self.btn_theme_dark.setIcon(_make_theme_icon('dark', '#79c0ff'))
            self.btn_theme_light.setIcon(_make_theme_icon('light', '#7d8b99'))
        self.btn_theme_dark.setStyleSheet(btn_css)
        self.btn_theme_light.setStyleSheet(btn_css)

    def toggle_theme(self):
        self.set_theme('light' if self._theme == 'dark' else 'dark')

    def set_theme(self, theme, persist=True):
        self._theme = 'light' if theme == 'light' else 'dark'
        is_light = (self._theme == 'light')
        qss = build_app_qss(self._theme)
        app = QApplication.instance()
        if app is not None:
            app.setStyleSheet(qss)
        self.setStyleSheet(qss)
        self._update_theme_switch_ui()

        if is_light:
            self.lbl_logo.setStyleSheet('color:#2563eb;font-size:17px;font-weight:bold;')
            self.lbl_title.setStyleSheet('font-size:15px;font-weight:600;color:#0f172a;letter-spacing:0.3px;')
            self.lbl_ver.setStyleSheet(
                'font-size:11px;font-family:Consolas,monospace;font-weight:600;color:#1d4ed8;'
                'background:rgba(37,99,235,0.10);border:1px solid rgba(37,99,235,0.28);'
                'border-radius:10px;padding:1px 8px;')
            self.lbl_brand_sub.setStyleSheet('color:#64748b;font-size:11px;font-family:Consolas,monospace;')
            self.btn_current_file.setStyleSheet(
                'QPushButton{background:rgba(37,99,235,0.08);border:1px solid rgba(37,99,235,0.28);'
                'border-radius:4px;padding:2px 10px;color:#1d4ed8;font-family:Consolas,monospace;font-size:12px;}'
                'QPushButton:hover{background:rgba(37,99,235,0.16);border-color:#2563eb;color:#1e40af;}')
            self.lbl_version.setStyleSheet(
                'color:#1d4ed8;background:rgba(37,99,235,0.10);'
                'border:1px solid rgba(37,99,235,0.28);'
                'border-radius:10px;padding:1px 8px;font-weight:bold;margin-right:4px;')
            self.empty_guide.setStyleSheet('background:#f8fafc;')
            self._eg_card.setStyleSheet(
                'QFrame#welcomeCard{background:#ffffff;border:1px solid #cbd5e1;border-radius:10px;}')
            self._eg_icon.setStyleSheet('font-size:32px;color:#2563eb;font-weight:bold;background:transparent;border:none;')
            self._eg_title.setStyleSheet('font-size:16px;font-weight:bold;color:#0f172a;background:transparent;border:none;')
            self._eg_sub.setStyleSheet('font-size:12px;color:#64748b;background:transparent;border:none;')
            self._eg_open_btn.setStyleSheet(
                'QPushButton{background:#2563eb;color:#ffffff;border:1px solid #2563eb;border-radius:5px;'
                'padding:7px 16px;font-weight:bold;}QPushButton:hover{background:#1d4ed8;}')
        else:
            self.lbl_logo.setStyleSheet('color:#2f81f7;font-size:17px;font-weight:bold;')
            self.lbl_title.setStyleSheet('font-size:15px;font-weight:600;color:#d8e0e8;letter-spacing:0.3px;')
            self.lbl_ver.setStyleSheet(
                'font-size:11px;font-family:Consolas,monospace;font-weight:600;color:#9ec5ff;'
                'background:rgba(47,129,247,0.16);border:1px solid rgba(47,129,247,0.42);'
                'border-radius:10px;padding:1px 8px;')
            self.lbl_brand_sub.setStyleSheet('color:#7d8b99;font-size:11px;font-family:Consolas,monospace;')
            self.btn_current_file.setStyleSheet(
                'QPushButton{background:rgba(47,129,247,0.12);border:1px solid rgba(47,129,247,0.35);'
                'border-radius:4px;padding:2px 10px;color:#c9d1d9;font-family:Consolas,monospace;font-size:12px;}'
                'QPushButton:hover{background:rgba(47,129,247,0.24);border-color:rgba(88,166,255,0.7);color:#ffffff;}')
            self.lbl_version.setStyleSheet(
                'color:#9ec5ff;background:rgba(47,129,247,0.16);'
                'border:1px solid rgba(47,129,247,0.42);'
                'border-radius:10px;padding:1px 8px;font-weight:bold;margin-right:4px;')
            self.empty_guide.setStyleSheet('background:#131820;')
            self._eg_card.setStyleSheet(
                'QFrame#welcomeCard{background:#171d24;border:1px solid #2a3540;border-radius:10px;}')
            self._eg_icon.setStyleSheet('font-size:32px;color:#2f81f7;font-weight:bold;background:transparent;border:none;')
            self._eg_title.setStyleSheet('font-size:16px;font-weight:bold;color:#d8e0e8;background:transparent;border:none;')
            self._eg_sub.setStyleSheet('font-size:12px;color:#7d8b99;background:transparent;border:none;')
            self._eg_open_btn.setStyleSheet(
                'QPushButton{background:#2f81f7;color:#ffffff;border:1px solid #2f81f7;border-radius:5px;'
                'padding:7px 16px;font-weight:bold;}QPushButton:hover{background:#4189f8;}')

        if isinstance(self.main_split, TreeToggleSplitter):
            self.main_split.set_theme(self._theme)
        self.tree.set_theme(self._theme)
        self.events.set_theme(self._theme)
        self.compare.set_theme(self._theme)
        self.comm.set_theme(self._theme)
        self.faults.set_theme(self._theme)
        self.plots.set_theme(self._theme)

        if persist:
            _save_prefs({'theme': self._theme})

    def _sync_plotted_tree(self):
        self.tree.set_plotted_keys(self.plots.all_curve_keys().keys())

    # ---------- 打开 ----------
    def set_map(self):
        start = paths.RESOURCES_DIR if os.path.isdir(paths.RESOURCES_DIR) else ''
        p, _ = QFileDialog.getOpenFileName(
            self, '选择 decode.txt', start, '文本 (*.txt);;所有文件 (*.*)')
        if p:
            self.map_path = p
            self.btn_current_file.setToolTip(
                'decode.txt: %s' % p)

    # ---------- 映射配置 / 故障协议切换 ----------
    def _on_mapping_changed(self, _idx):
        if getattr(self, '_loading_ui', False):
            return
        self.mapping_config = self.cmb_mapping.currentData()
        self._reload_if_loaded('映射配置「%s」' % self.mapping_config)

    def _on_axis_vendor_changed(self, axis, key):
        if getattr(self, '_loading_ui', False):
            return
        self.vendors[int(axis)] = key or ''
        vals = [self.vendors[1], self.vendors[2], self.vendors[3]]
        self.vendor = vals[0] if all(v == vals[0] for v in vals) else ''
        self._reload_if_loaded('轴%d 故障协议' % int(axis))

    def open_config_editor(self):
        dlg = ConfigEditorDialog(self)
        dlg.vendorSaved.connect(self._on_config_vendor_saved)
        dlg.mappingSaved.connect(self._on_config_mapping_saved)
        dlg.exec()

    def _on_config_vendor_saved(self):
        if hasattr(self, 'faults'):
            self.faults.refresh_vendor_options()
        if self._cur_path and os.path.isfile(self._cur_path):
            self._reload_if_loaded('最新故障字配置')

    def _on_config_mapping_saved(self, name):
        cur = self.cmb_mapping.currentData()
        self.cmb_mapping.blockSignals(True)
        self.cmb_mapping.clear()
        for nm in (paths.list_mapping_configs() or [paths.DEFAULT_MAPPING_NAME]):
            self.cmb_mapping.addItem('配置: %s' % nm, nm)
        idx = self.cmb_mapping.findData(cur or name)
        self.cmb_mapping.setCurrentIndex(idx if idx >= 0 else 0)
        self.cmb_mapping.blockSignals(False)

    def _reload_if_loaded(self, what):
        """切换解析参数后按当前文件重新解析（与 Web 版 /api/reload 行为一致）"""
        if not self._cur_path or not os.path.isfile(self._cur_path):
            self.lbl_status.setText('已选择%s，打开文件后生效' % what)
            return
        self.lbl_status.setText('正在按%s重新解析…' % what)
        self.load(self._cur_path)

    def _on_signals_requested(self, refs):
        """一致性/通讯质量页签点击 → 把对应三轴信号画到图上"""
        if not self.result:
            return
        metas = []
        for r in (refs or []):
            ax = r.get('axis')
            key = r.get('key')
            s = self.result.axes.get(ax, {}).get(key)
            if s is None or not len(s.v):
                continue
            metas.append(dict(key=key, axis=ax, group=s.group,
                              label=s.label, unit=s.unit, source=s.source))
        if not metas:
            QMessageBox.information(self, '提示', '当前文件中没有对应的信号通道')
            return
        self.on_activated(metas, True)

    def open_file(self):
        start = paths.SAMPLES_DIR if os.path.isdir(paths.SAMPLES_DIR) else ''
        p, _ = QFileDialog.getOpenFileName(
            self, '选择 Buffer / 解密宽表文件', start,
            'Buffer / 解密宽表 (*.sec *.csv);;Buffer (*.sec);;解密宽表 CSV (*.csv);;所有文件 (*.*)')
        if p:
            self.load(p, reset_vendor=True)

    def show_file_info(self):
        """打开文件信息浮层（对齐 Web #fileInfoModal）。无数据时提示。"""
        if not self.result:
            QMessageBox.information(self, '提示', '请先打开一个 Buffer 文件')
            return
        dlg = getattr(self, '_info_dlg', None)
        if dlg is None:
            dlg = InfoDialog(self)
            self._info_dlg = dlg
        dlg.set_result(self.result, paths.APP_VERSION)
        dlg.show()
        dlg.raise_()
        dlg.activateWindow()

    def load(self, path, reset_vendor=False):
        if not path or not os.path.isfile(path):
            QMessageBox.warning(self, '文件不存在', '找不到文件：%s' % path)
            return
        self._load_seq += 1
        seq = self._load_seq
        if self._active_dlg is not None:
            try:
                self._active_dlg.close()
            except Exception:
                pass
        dlg = QProgressDialog('正在解析 Buffer…', '取消', 0, 0, self)
        dlg.setWindowModality(Qt.WindowModal)
        dlg.setMinimumDuration(0)
        dlg.canceled.connect(lambda s=seq: self._cancel_load(s))
        self._active_dlg = dlg
        dlg.show()

        self._cur_path = path
        # 打开新文件时重置供应商覆盖为自动识别（对齐 Web 版 /api/upload 不带 vendor），
        # 避免上一次手动选择的供应商残留、强制覆盖新文件的自动识别结果。
        if reset_vendor:
            self.vendor = ''
            self.vendors = {1: '', 2: '', 3: ''}
            fcmb = getattr(self.faults, 'cmb_vendor', None)
            if fcmb is not None:
                fcmb.blockSignals(True)
                fcmb.setCurrentIndex(0)
                fcmb.blockSignals(False)
        vendor_arg = dict(self.vendors) if any(self.vendors.values()) else None
        worker = DecodeThread(path, self.map_path,
                              mapping_config=self.mapping_config,
                              vendor=vendor_arg,
                              parent=self)
        self.worker = worker
        worker.ok.connect(lambda r, s=seq, p=path, d=dlg: self._ok(r, p, d, s))
        worker.fail.connect(lambda e, s=seq, d=dlg: self._fail(e, d, s))
        worker.start()

    def _cancel_load(self, seq):
        if seq == self._load_seq:
            self._load_seq += 1
            self.lbl_status.setText('已取消加载')

    def _update_tab_alerts(self, res):
        """页签红色「!」异常提示（对齐 Web .tab-alert）。

        抽成独立方法，便于无需走完 _ok()（含绘图重置）即可验证警示状态。
        """
        alert_icon = _make_alert_icon()
        cq = getattr(res, 'comm_quality', None) or {}
        cq_over100 = any(
            (a.get('maxGap') is not None and a['maxGap'] > 0.10)
            for a in (cq.get('axes') or [])
        )
        tab_alerts = {
            self.compare: bool(getattr(res, 'checks', None)),
            self.comm: bool(cq.get('hasAlert') or cq_over100),
            self.faults: bool(getattr(self.faults, 'has_alert', False)),
        }
        tb_bar = self.top_tabs.tabBar()
        for w, is_bad in tab_alerts.items():
            t_idx = self.top_tabs.indexOf(w)
            if t_idx >= 0:
                self.top_tabs.setTabIcon(t_idx, alert_icon if is_bad else QIcon())
                tb_bar.setTabTextColor(t_idx, QColor('#f87171') if is_bad else QColor())

    def _ok(self, res, path, dlg, seq=None):
        if seq is not None and seq != self._load_seq:
            return
        dlg.close()
        self.result = res
        if hasattr(self, 'plot_stack'):
            self.plot_stack.setCurrentIndex(1)

        self.tree.set_result(res)
        self.events.set_events(res.events)
        self.faults.set_result(res)
        self.compare.set_result(res)
        self.comm.set_result(res)

        self._update_tab_alerts(res)

        # 同步故障面板的供应商下拉（不触发重解析）
        self._loading_ui = True
        try:
            cmb = self.faults.cmb_vendor
            i = cmb.findData(self.vendor or '')
            cmb.setCurrentIndex(i if i >= 0 else 0)
        finally:
            self._loading_ui = False

        m = res.meta
        vendor_lines = []
        for a in (1, 2, 3):
            v = axis_vendor_info(res, a)
            if res.axes.get(a, {}).get('PFU32_%d_raw' % a) is None:
                continue
            vendor_lines.append(
                '  轴%d      : %s%s%s' % (
                    a, v['vendor'],
                    ' (强制指定)' if v['override'] else ' (自动识别)',
                    ' [解析待定，仅按位号显示]' if v['pending'] else ''))
        warn_lines = ''.join('  - %s\n' % w for w in (res.warnings or []))
        self.info_tab.setPlainText(
            '文件        : %s\n'
            '大小        : %d bytes\n'
            '文件头      : %s\n'
            '触发信息    : %s\n'
            '  触发点    : %s\n'
            '行数        : %d\n'
            '行宽        : %d bytes\n'
            '通道总数    : %d\n'
            '数据区偏移  : %d\n'
            '时长        : %.3f s\n'
            '\n映射配置    : %s\n'
            '故障字协议  :\n%s\n'
            '\n变桨相关信号: %d 项（轴1 %d / 轴2 %d / 轴3 %d / 主控 %d）\n'
            '事件        : %d 条（含故障 %d 条）\n'
            '三轴一致性  : %s\n'
            '通讯质量    : %s %s\n'
            '\n%s'
            % (m['path'], m['size'], m['header'], m['trigger'],
               m['error_point'], m['total_lines'], m['row_bytes'],
               m['n_channels'], m['data_offset'],
               float(res.t[-1] - res.t[0]) if len(res.t) else 0,
               m.get('mapping_config', '—'),
               '\n'.join(vendor_lines) if vendor_lines else '  （无故障字通道）',
               len(res.catalog),
               len(res.axes.get(1, {})), len(res.axes.get(2, {})),
               len(res.axes.get(3, {})), len(res.axes.get(0, {})),
               len(res.events),
               sum(1 for e in res.events if e.get('kind') == 'fault'),
               _checks_summary_text(res),
               (res.comm_quality or {}).get('overallGrade', '—'),
               (res.comm_quality or {}).get('overallText', ''),
               ('警告:\n' + warn_lines) if warn_lines else '')
        )

        for p in self.plots.pages:
            p.clear()

        ep = m.get('error_point')
        trig_t = None
        if ep is not None and len(res.t):
            ti = min(max(int(ep), 0), len(res.t) - 1)
            if np.isfinite(res.t[ti]):
                trig_t = float(res.t[ti])
        self.plots.set_trigger_time(trig_t)

        n_sig = sum(len(res.axes.get(a, {})) for a in (1, 2, 3))
        # 供应商显示规则对齐 Web 版（core.js brandSub）：三轴一致显示一个，
        # 不一致显示「轴1:xx / 轴2:xx / 轴3:xx」；无故障字通道则不显示。
        ax_vendors = []
        for a in (1, 2, 3):
            if res.axes.get(a, {}).get('PFU32_%d_raw' % a) is not None:
                ax_vendors.append((a, axis_vendor_info(res, a)['vendor']))
        if not ax_vendors:
            brand_sub = 'Buffer(.sec/.csv)'
        else:
            uniq = [v for _a, v in ax_vendors]
            if all(v == ax_vendors[0][1] for v in uniq):
                brand_sub = 'Buffer(.sec/.csv) · ' + ax_vendors[0][1]
            else:
                brand_sub = 'Buffer(.sec/.csv) · ' + ' / '.join(
                    '轴%d:%s' % (a, v) for a, v in ax_vendors)
        # 副标题标签对齐 Web 版 brandSub：Buffer(.sec) · 供应商
        self.lbl_brand_sub.setText(brand_sub)
        self.lbl_brand_sub.setToolTip('当前文件：%s' % m['path'])
        # 当前文件名按钮对齐 Web 版 #currentFileName
        _fname = os.path.basename(m['path'])
        self.btn_current_file.setText('%s · 详情' % _fname)
        self.btn_current_file.setToolTip('点击查看当前文件详细信息 (%s)' % _fname)
        # 窗口标题对齐 Web 版 document.title = 文件名 - 变桨数据分析
        self.setWindowTitle('%s - 变桨数据分析' % m['path'])
        self.lbl_status.setText(
            '已加载 %s · %d 通道 · %d 行 · 变桨信号 %d · 主控 %d · 时长 %.1fs · 事件 %d · 映射 %s'
            % (m['path'], m['n_channels'], m['total_lines'], n_sig,
               len(res.axes.get(0, {})),
               float(res.t[-1] - res.t[0]) if len(res.t) else 0,
               len(res.events), m.get('mapping_config', '—')))

        self._plot_default()

    def _fail(self, err, dlg, seq=None):
        if seq is not None and seq != self._load_seq:
            return
        dlg.close()
        QMessageBox.critical(self, '解析失败', err)

    def _set_top_collapsed(self, collapsed):
        """统一控制总览区展开/收起（高度与分栏尺寸）。"""
        self._top_collapsed = bool(collapsed)
        if self._top_collapsed:
            self.top_tabs.setMaximumHeight(34)
            self.right_split.setSizes([34, 900])
        else:
            self.top_tabs.setMaximumHeight(420)
            self.right_split.setSizes([290, 670])

    def _on_tab_bar_clicked(self, index):
        """对齐 Web 版：点击页签时——已激活且已展开 → 折叠；否则切换并展开。"""
        if index == self._tab_press_index and not self._top_collapsed:
            # 再次点击当前页签：折叠总览（与 Web 版点击已激活 tab 收起一致）
            self._set_top_collapsed(True)
        else:
            # 切换页签（或点击已折叠时的当前页签）：确保展开
            self._set_top_collapsed(False)

    def eventFilter(self, obj, event):
        """在 tabBar mousePress 时记录点击前的当前页签索引。"""
        if obj is self.top_tabs.tabBar() and event.type() == QEvent.MouseButtonPress:
            self._tab_press_index = self.top_tabs.currentIndex()
        return super().eventFilter(obj, event)

    def _on_event_clicked(self, ev):
        pg = self.plots.current_page()
        if not pg:
            return
        if not pg.curves and ev.get('signal') and self.result:
            ax = ev.get('axis', 0)
            key = ev['signal']
            s = self.result.axes.get(ax, {}).get(key)
            if s is not None and len(s.v) and not (isinstance(s.v, np.ndarray) and s.v.dtype.kind in ('U', 'O')):
                self.on_activated(
                    dict(key=key, axis=ax, group=s.group, label=s.label,
                         unit=s.unit, source=s.source),
                    True)
        if not pg.curves:
            return
        t0 = ev.get('t')
        t1 = ev.get('end_t')
        if t0 is None or not np.isfinite(t0):
            return
        if t1 is not None and np.isfinite(t1) and t1 > t0:
            center = (t0 + t1) * 0.5
            half = max((t1 - t0) * 0.8, 5.0)
        else:
            center = float(t0)
            half = 10.0
        for sl in pg._slots:
            sl.plot.plotItem.vb.setXRange(center - half, center + half, padding=0)
        ev_label = ev.get('code') or ev.get('name') or ev.get('desc') or '事件'
        if len(ev_label) > 18:
            ev_label = ev_label[:18] + '…'
        pg.set_event_marker(float(t0), '%s @ %.2fs' % (ev_label, float(t0)))

    def _on_fault_chip_jump(self, axis, items):
        """故障卡片 chip 点击 → 复用 _on_fault_jump（只传 key 列表）。"""
        keys = [it['key'] if isinstance(it, dict) else it for it in (items or [])]
        if keys:
            self._on_fault_jump(axis, keys)

    def _on_fault_vendor_changed(self, _idx):
        """故障面板的供应商下拉 → 重解析。"""
        if getattr(self, '_loading_ui', False):
            return
        key = self.faults.cmb_vendor.currentData() or ''
        if key == (self.vendor or '') and all(v == key for v in self.vendors.values()):
            return
        self.vendor = key
        self.vendors = {1: key, 2: key, 3: key}
        self._reload_if_loaded('故障协议')

    def _on_fault_jump(self, axis, keys):
        if not self.result:
            return
        if hasattr(self, 'plot_stack'):
            self.plot_stack.setCurrentIndex(1)
        pg = self.plots.new_page('轴%d 故障波形' % axis)
        # 上子图：编码器位置/实际速度/驱动电流
        for k in ('gPitPosEnc1[%d]' % (axis - 1),
                  'gPitSpeed[%d]' % (axis - 1),
                  'gPitDrvCurrentInv[%d]' % (axis - 1)):
            s = self.result.axes.get(axis, {}).get(k)
            if s is not None and len(s.v):
                pg.add_curve(dict(key=k + ('@%d' % axis), axis=axis,
                                  label=s.label, unit=s.unit, group=s.group,
                                  kind='analog'),
                             np.asarray(s.t, dtype=np.float64),
                             np.asarray(s.v, dtype=np.float64), axis=axis)
        # 下子图：故障位
        pg.add_subplot()
        for k in keys:
            s = self.result.axes.get(axis, {}).get(k)
            if s is not None and len(s.v):
                pg.add_curve(dict(key=k + ('@%d' % axis), axis=axis,
                                  label=s.label, unit=s.unit, group=s.group,
                                  kind='bit'),
                             np.asarray(s.t, dtype=np.float64),
                             np.asarray(s.v, dtype=np.float64), axis=axis)
        pg.reset_view()
        if self.plots._trigger_t is not None:
            pg.zoom_to_trigger(pg._trig_half_win())
        self.tree.set_plotted_keys(self.plots.all_curve_keys().keys())

    def _apply_desktop_template(self, tpl):
        if not self.result:
            QMessageBox.information(self, '提示', '请先加载数据文件')
            return
        subs = tpl.get('subplots') or []
        if not subs:
            return
        if hasattr(self, 'plot_stack'):
            self.plot_stack.setCurrentIndex(1)
        pg = self.plots.new_page(tpl.get('name', '模板视图'))
        if tpl.get('multi_y'):
            pg.chk_multi_y.setChecked(True)
        added = 0
        for idx, sp in enumerate(subs):
            if idx > 0:
                pg.add_subplot()
            for c in (sp.get('curves') or []):
                ax = c.get('axis')
                key = c.get('key')
                s = self.result.axes.get(ax, {}).get(key)
                if s is None or not len(s.v):
                    continue
                vf = np.asarray(s.v, dtype=np.float64)
                meta = dict(key=key + ('@%d' % ax), axis=ax, label=s.label,
                            unit=s.unit, group=s.group, kind='analog')
                if c.get('y_axis'):
                    meta['y_axis'] = c['y_axis']
                pg.add_curve(meta, np.asarray(s.t, dtype=np.float64), vf, axis=ax)
                added += 1
        if added:
            pg.reset_view()
            self.tree.set_plotted_keys(self.plots.all_curve_keys().keys())
        else:
            self.plots.close_current_page()
            QMessageBox.information(self, '提示', '当前文件未匹配到该模板的信号通道')

    def _plot_default(self):
        if not self.result:
            return
        if hasattr(self, 'plot_stack'):
            self.plot_stack.setCurrentIndex(1)
        page = self.plots.pages[0]
        page.clear()
        for a in (1, 2, 3):
            s = self.result.axes.get(a, {}).get('gPitPosEnc1[%d]' % (a - 1))
            if s is not None and len(s.v):
                page.add_curve(dict(key=s.key, axis=a, label=s.label,
                                    unit=s.unit, group='analog'),
                               s.t, s.v, axis=a)
        page.reset_view()
        self.plots.set_current(0)
        self.tree.set_plotted_keys(self.plots.all_curve_keys().keys())

    # ---------- 绘图 ----------
    def on_activated(self, metas, additive):
        if not self.result:
            return
        if not isinstance(metas, list):
            metas = [metas]
        valid_items = []
        for meta in metas[:300]:
            key = meta['key']
            axis = meta['axis']
            s = self.result.axes.get(axis, {}).get(key)
            if s is None or not len(s.v):
                continue
            # 字符串型（模式/帧类型）不能直接画
            if isinstance(s.v, np.ndarray) and s.v.dtype.kind in ('U', 'O'):
                continue
            valid_items.append((key, axis, s))

        if not valid_items:
            QMessageBox.information(self, '提示', '该信号无可用数值数据')
            return

        if hasattr(self, 'plot_stack'):
            self.plot_stack.setCurrentIndex(1)
        page = self.plots.current_page() if additive else self.plots.new_page()
        if page is None:
            page = self.plots.new_page()

        added = 0
        for key, axis, s in valid_items:
            vf = np.asarray(s.v, dtype=np.float64)
            # 0/1 型离散信号一律用阶梯线：状态位、故障位、开关量
            # （占位行已置 NaN，须用 nanmax/nanmin 判定取值域）
            is_bit = False
            if s.group in ('state', 'fault', 'ctrl'):
                finite = vf[np.isfinite(vf)]
                if finite.size:
                    is_bit = bool(finite.min() >= 0 and finite.max() <= 1)
            page.add_curve(dict(key=key + ('@%d' % axis), axis=axis,
                                label=s.label, unit=s.unit, group=s.group,
                                kind='bit' if is_bit else 'analog'),
                           np.asarray(s.t, dtype=np.float64),
                           vf,
                           axis=axis)
            added += 1
        if added <= 6:
            page.reset_view()
        self.tree.set_plotted_keys(self.plots.all_curve_keys().keys())
        self.lbl_status.setText('已添加 %d 条曲线到 %s' % (added, page.title))

    # ---------- 导出 ----------
    def export_csv(self):
        if not self.result:
            QMessageBox.information(self, '提示', '请先加载文件')
            return
        # 预估行数，避免动辄上百 MB 的导出把用户卡住
        n_export_sig = 0
        n_rows = len(self.result.t)
        for a in (1, 2, 3, 0):
            for k, s in self.result.axes.get(a, {}).items():
                if s.v is None:
                    continue
                if isinstance(s.v, np.ndarray) and s.v.dtype.kind in ('O', 'U'):
                    continue
                n_export_sig += 1
        est_rows = n_export_sig * n_rows
        if est_rows > 300000:
            ret = QMessageBox.question(
                self, '导出规模较大',
                '将导出 %d 个信号 × %d 行 ≈ %d 行（约 %.0f MB）。\n'
                '建议先用「只导出已绘曲线」缩小范围。\n\n'
                '是否仍导出全部信号？'
                % (n_export_sig, n_rows, est_rows,
                   est_rows * 78 / 1048576.0),
                QMessageBox.Yes | QMessageBox.No | QMessageBox.Cancel,
                QMessageBox.No)
            if ret == QMessageBox.Cancel:
                return
            only_plotted = (ret == QMessageBox.No)
        else:
            only_plotted = False

        keep = None
        if only_plotted:
            keep = set()
            for pg in self.plots.pages:
                for _cv, meta, _c, _t, _v in pg.curves:
                    mk = str(meta.get('key', '')).split('@')[0]
                    ax = meta.get('axis')
                    if mk:
                        keep.add((ax, mk))
                        keep.add((None, mk))

        p, _ = QFileDialog.getSaveFileName(self, '导出', 'pitch_buffer.csv',
                                           'CSV (*.csv)')
        if not p:
            return
        written = 0
        try:
            with open(p, 'w', encoding='utf-8-sig', newline='') as f:
                f.write('axis,group,source,label,unit,time_s,time_str,value\n')
                for a in (1, 2, 3, 0):
                    for k, s in sorted(self.result.axes.get(a, {}).items()):
                        if s.v is None:
                            continue
                        if isinstance(s.v, np.ndarray) and s.v.dtype.kind in ('O', 'U'):
                            continue
                        if keep is not None and (a, k) not in keep and (None, k) not in keep:
                            continue
                        tt, vv = s.t, s.v
                        for i in range(len(vv)):
                            val = float(vv[i])
                            # 占位行已置 NaN，无有效值则跳过，避免写脏行
                            if not np.isfinite(val):
                                continue
                            ts = (self.result.time_strings[i]
                                  if self.result.time_strings else '')
                            f.write('%d,%s,%s,%s,%s,%.6f,%s,%.6g\n'
                                    % (a, s.group, s.source, s.label, s.unit,
                                       float(tt[i]), ts, val))
                            written += 1
            QMessageBox.information(
                self, '完成', '已导出 %d 行：\n%s' % (written, p))
        except Exception:
            QMessageBox.critical(self, '失败', traceback.format_exc())

    # ---------- 导出原始宽表 ----------
    def export_raw_csv(self):
        """导出解密后的原始宽表（与 Web 版 /api/export 一致：全部通道 × 全部行）"""
        if not self.result or not self._cur_path:
            QMessageBox.information(self, '提示', '请先加载文件')
            return
        base = os.path.splitext(os.path.basename(self._cur_path))[0]
        p, _ = QFileDialog.getSaveFileName(
            self, '导出原始宽表', base + '_raw.csv', 'CSV (*.csv)')
        if not p:
            return
        try:
            columns, meta = read_raw_table(self._cur_path, self.map_path)
            names = list(columns.keys())
            codes = meta.get('codes', {})
            n_rows = int(meta.get('total_lines', 0))

            # 可读时间戳列：YYYY-MM-DD HH:MM:SS.mmm
            # 七列原始时间分量在导出时不再输出，统一合并为 Timestamp
            TIME_KEYS = ('Year', 'Month', 'Day', 'Hour', 'Minute',
                         'Second', 'Millisecond')
            has_ts = all(k in columns for k in TIME_KEYS)
            ts_parts = [columns[k] for k in TIME_KEYS] if has_ts else None
            if has_ts:
                names = [c for c in names if c not in TIME_KEYS]

            int_codes = {'1_4_4', '1_7_4', '1_19_4'}
            is_int = [
                (codes.get(c, '').endswith(('_1', '_2')) or codes.get(c, '') in int_codes)
                for c in names
            ]
            arrays = [columns[c] for c in names]

            def ts_chunk(start, end):
                y, mo, d, hh, mi, ss, ms = [parts[start:end] for parts in ts_parts]
                out = []
                for i in range(end - start):
                    if int(y[i]) == 0:
                        out.append('')
                    else:
                        out.append('%04d-%02d-%02d %02d:%02d:%02d.%03d'
                                   % (int(y[i]), int(mo[i]), int(d[i]),
                                      int(hh[i]), int(mi[i]), int(ss[i]),
                                      int(ms[i])))
                return out

            def cell(txt):
                if any(ch in txt for ch in (',', '"', '\n', '\r')):
                    return '"' + txt.replace('"', '""') + '"'
                return txt

            with open(p, 'w', encoding='utf-8-sig', newline='') as f:
                header = (['Timestamp'] if has_ts else []) + names
                f.write(','.join(cell(c) for c in header) + '\n')
                batch = 256
                for start in range(0, n_rows, batch):
                    end = min(start + batch, n_rows)
                    cols = []
                    if has_ts:
                        cols.append(ts_chunk(start, end))
                    for arr, isi in zip(arrays, is_int):
                        sl = arr[start:end]
                        if isi:
                            if np.all(np.isfinite(sl)):
                                cols.append([str(x) for x in
                                             np.rint(sl).astype(np.int64).tolist()])
                            else:
                                cols.append([str(int(round(x))) if math.isfinite(x) else ''
                                             for x in sl.tolist()])
                        else:
                            cols.append(['%.6g' % x if math.isfinite(x) else ''
                                         for x in sl.tolist()])
                    f.write('\n'.join(','.join(row) for row in zip(*cols)) + '\n')
            QMessageBox.information(
                self, '完成', '已导出原始宽表：\n%d 通道 × %d 行\n%s'
                % (len(names), n_rows, p))
        except Exception:
            QMessageBox.critical(self, '失败', traceback.format_exc())

    # ---------- 说明 ----------
    def show_info(self):
        QMessageBox.information(self, '协议与解析说明', INFO_TEXT)


INFO_TEXT = """\
【数据来源】
本工具支持两种输入：
  A. Buffer(.sec)   —— 主控把变桨 TPDO 解析后记录的快照
  B. 解密宽表(.csv) —— 主控 buffer 解密工具导出的 CSV：
       第 1 行 版本/指纹（V1.0.98.3,WTC-Para:...）
       第 2 行 Timestamp,<通道名>,... （表头）
       其后每行一个采样点，Timestamp 形如 2026-12-13/01:59:47.960
     通道名与 .sec 完全一致，因此解码逻辑完全相同。
     若故障字同时存在 _L/_H 与 32 位 gDriverErrorWord{n}，
     而 _L/_H 全为 0，则自动改用 32 位通道。

各字段完成度不同，本工具分三类处理：

① 主控已解析成物理量 —— 直接使用
   编码器位置(°)、实际速度(°/s)、驱动电流(A)、母线电压(V)、
   备电电压(V)、备电容量(%)、各类温度(℃)、IMU(g)

② 仍是原始状态字 —— 按 FDJL-JS-56-V2 位定义二次解码
   Pitch_StatWord   → buffer 通道 guPit_StatWord[0/1/2]
   PitchStatus1     → gPitch{1,2,3}Status1（协议表13，16 位位域）
   PitchStatus2     → gPitch{1,2,3}Status2
   PitchStatus3     → gPitch{1,2,3}Status3
   变桨控制字1/3     → gPitchPitCtrlWord1/3[]

③ 故障字被拆成 _L/_H —— 组合成 32 位后按供应商协议循环解码
   POWERLINK: gDriverErrWord{n}_H << 16 | gDriverErrWord{n}_L
   Bit31/Bit30 标识：10=L段故障位 / 01=H段故障位
                    00=备用 / 11=容量或湿度数值
   供应商按 PitchStatus3 的代号自动识别（电力电子/阳光电源/SSB/…），
   也可在工具栏「故障协议」中强制指定；不同厂家的位定义不同，
   未补齐定义的家数只按位号显示（标注"解析待定"）。

【映射配置】
通道名与协议字段的对应关系放在 resources/mappings/<机型>.json，
不同机型/记录版本的通道名不同，可在工具栏「映射配置」中切换。
协议里没有的变量（如程序版本、部分状态量）归入「其他(非协议)」分组。

【三轴一致性 / 通讯质量】
* 三轴一致性：逐行比较三轴的变桨版本号、机型代号，检出不一致区间
* 通讯质量：按 guPit_StatWord.bit7 心跳翻转与 CANopen 状态评估在线率、
  中断次数与时长；20ms 高频段的间隔单独统计，避免低频段误判

【重要提醒】
* 真正的 Pitch_StatWord 是 guPit_StatWord[0/1/2]
  （F374 实测 0x01=待机 0x02=正常 0x08=紧停2 0x81/0x82/0x88 含心跳位）
* 但 F325b2（W18000_260 原型机）相反：guPit_StatWord[0/1/2] 全为 0，
  运行状态字在 gPitch_StatWord（0x1002/0x1082，bit7 心跳翻转）。
  整字全零时解码会给出告警，避免把"无数据"当成"待机"
* gPitch{n}Status1 就是协议表13 的 PitchStatus1，按位解析
  （bit0 使能 / bit1 91°接近开关 / bit2 96°限位 / bit3~15 故障与 DI 状态）；
  此前按 0~3 状态机枚举解析是错的，已改为逐位
* 给定值 PitBladePosSetVal 等仍是协议原始值(×100)，本工具已还原
"""


# 全局样式表：对齐 Web 版暗色设计系统
# 背景 #0f1419 · 面板 #171d24 · 次级 #1e262f · 边框 #2a3540 · 主色 #2f81f7
def build_app_qss(theme='dark'):
    if theme == 'light':
        return """
QMainWindow, QDialog, QWidget { background: #f4f6f9; color: #1e293b; }

/* ---------- 工具栏 ---------- */
QToolBar { background: #ffffff; border: none; border-bottom: 1px solid #cbd5e1; padding: 5px 10px; spacing: 6px; }
QToolBar QToolButton { padding: 4px 10px; border-radius: 5px; color: #1e293b; background: #f8fafc; border: 1px solid #cbd5e1; }
QToolBar QToolButton:hover { background: #e2e8f0; border-color: #94a3b8; }
QToolBar QToolButton:pressed { background: #cbd5e1; }
QToolBar QLabel { color: #64748b; }

/* ---------- 通用控件 ---------- */
QComboBox {
    background: #ffffff; border: 1px solid #cbd5e1; border-radius: 4px;
    padding: 3px 8px; color: #1e293b; min-height: 20px;
}
QComboBox:hover { border-color: #2563eb; }
QComboBox:focus { border-color: #2563eb; }
QComboBox::drop-down { border: none; width: 18px; }
QComboBox QAbstractItemView {
    background: #ffffff; border: 1px solid #cbd5e1; color: #1e293b;
    selection-background-color: rgba(37,99,235,0.16); selection-color: #0f172a;
}

QLineEdit, QTextEdit, QSpinBox {
    background: #ffffff; border: 1px solid #cbd5e1; border-radius: 4px;
    padding: 3px 8px; color: #1e293b; selection-background-color: #2563eb; selection-color: #ffffff;
}
QLineEdit:focus, QTextEdit:focus, QSpinBox:focus { border-color: #2563eb; }

QCheckBox { color: #1e293b; spacing: 5px; }
QCheckBox::indicator {
    width: 14px; height: 14px; border: 1px solid #94a3b8;
    border-radius: 3px; background: #ffffff;
}
QCheckBox::indicator:checked { background: #2563eb; border-color: #2563eb; }

/* ---------- 按钮 ---------- */
QPushButton {
    background: #ffffff; border: 1px solid #cbd5e1; border-radius: 5px;
    padding: 3px 10px; color: #1e293b; min-height: 20px;
}
QPushButton:hover { background: #f1f5f9; border-color: #94a3b8; }
QPushButton:pressed { background: #e2e8f0; }
QPushButton:disabled { color: #9ca3af; background: #f8fafc; border-color: #e2e8f0; }
QPushButton:checked { background: rgba(37,99,235,0.12); border-color: #2563eb; color: #1d4ed8; font-weight: bold; }
QPushButton:focus { border-color: #2563eb; }

/* ---------- 卡片容器 ---------- */
QFrame#card, QGroupBox {
    background: #ffffff; border: 1px solid #cbd5e1; border-radius: 6px;
}
QGroupBox { margin-top: 8px; padding-top: 6px; font-weight: bold; color: #1e293b; }
QGroupBox::title { subcontrol-origin: margin; left: 10px; padding: 0 4px; color: #475569; }

/* ---------- 页签栏 ---------- */
QTabWidget::pane { border: 1px solid #cbd5e1; border-radius: 0 6px 6px 6px; background: #ffffff; top: -1px; }
QTabBar { background: transparent; }
QTabBar::tab {
    background: transparent; color: #64748b;
    padding: 6px 16px; border: none; border-bottom: 2px solid transparent;
    font-size: 12px;
}
QTabBar::tab:hover { background: #e2e8f0; color: #0f172a; }
QTabBar::tab:selected { color: #2563eb; background: #ffffff; border-bottom: 2px solid #2563eb; font-weight: bold; }

/* ---------- 表格 ---------- */
QTableWidget {
    background: #ffffff; alternate-background-color: #f8fafc;
    border: 1px solid #cbd5e1; border-radius: 5px;
    gridline-color: #e2e8f0; color: #1e293b;
    selection-background-color: rgba(37,99,235,0.14); selection-color: #0f172a;
}
QTableWidget::item { padding: 2px 8px; border: none; }
QHeaderView::section {
    background: #f1f5f9; color: #475569; font-weight: bold;
    padding: 5px 8px; border: none; border-bottom: 1px solid #cbd5e1;
    border-right: 1px solid #e2e8f0; font-size: 11px;
}
QHeaderView::section:last { border-right: none; }

/* ---------- 树 & 列表 ---------- */
QTreeWidget, QListWidget {
    background: #ffffff; alternate-background-color: #f8fafc;
    border: 1px solid #cbd5e1; border-radius: 5px; color: #1e293b;
    selection-background-color: rgba(37,99,235,0.14); selection-color: #0f172a;
}
QTreeWidget::item, QListWidget::item { padding: 2px 4px; border-radius: 3px; }
QTreeWidget::item:hover, QListWidget::item:hover { background: rgba(15,23,42,0.05); }

/* ---------- 菜单 ---------- */
QMenu { background: #ffffff; border: 1px solid #cbd5e1; color: #1e293b; padding: 4px; }
QMenu::item { padding: 5px 18px; border-radius: 3px; }
QMenu::item:selected { background: rgba(37,99,235,0.14); color: #0f172a; }
QMenu::separator { height: 1px; background: #e2e8f0; margin: 4px 6px; }

/* ---------- 分隔条 ---------- */
QSplitter::handle { background: #cbd5e1; }
QSplitter::handle:hover { background: #94a3b8; }
QSplitter::handle:horizontal { width: 4px; }
QSplitter::handle:vertical { height: 4px; }

QScrollArea { border: none; }
QScrollBar:vertical { background: #f1f5f9; width: 8px; margin: 0; border: none; }
QScrollBar::handle:vertical { background: #cbd5e1; border-radius: 4px; min-height: 24px; }
QScrollBar::handle:vertical:hover { background: #94a3b8; }
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0; }
QScrollBar:horizontal { background: #f1f5f9; height: 8px; margin: 0; border: none; }
QScrollBar::handle:horizontal { background: #cbd5e1; border-radius: 4px; min-width: 24px; }
QScrollBar::handle:horizontal:hover { background: #94a3b8; }
QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal { width: 0; }

QStatusBar { background: #ffffff; border-top: 1px solid #cbd5e1; color: #64748b; }
QToolTip { background: #ffffff; color: #0f172a; border: 1px solid #cbd5e1; padding: 4px 8px; border-radius: 4px; }
QMessageBox, QProgressDialog { background: #ffffff; color: #1e293b; }
"""
    return """
QMainWindow, QDialog, QWidget { background: #0f1419; color: #d8e0e8; }

/* ---------- 工具栏 ---------- */
QToolBar { background: #171d24; border: none; border-bottom: 1px solid #2a3540; padding: 5px 10px; spacing: 6px; }
QToolBar QToolButton { padding: 4px 10px; border-radius: 5px; color: #d8e0e8; background: #1e262f; border: 1px solid #2a3540; }
QToolBar QToolButton:hover { background: #26303a; border-color: #3d4d5c; }
QToolBar QToolButton:pressed { background: #2a3540; }
QToolBar QLabel { color: #7d8b99; }

/* ---------- 通用控件 ---------- */
QComboBox {
    background: #1e262f; border: 1px solid #2a3540; border-radius: 4px;
    padding: 3px 8px; color: #d8e0e8; min-height: 20px;
}
QComboBox:hover { border-color: #2f81f7; }
QComboBox:focus { border-color: #2f81f7; }
QComboBox::drop-down { border: none; width: 18px; }
QComboBox QAbstractItemView {
    background: #171d24; border: 1px solid #2a3540; color: #d8e0e8;
    selection-background-color: rgba(47,129,247,0.3); selection-color: #ffffff;
}

QLineEdit, QTextEdit, QSpinBox {
    background: #0f1419; border: 1px solid #2a3540; border-radius: 4px;
    padding: 3px 8px; color: #d8e0e8; selection-background-color: #2f81f7;
}
QLineEdit:focus, QTextEdit:focus, QSpinBox:focus { border-color: #2f81f7; }

QCheckBox { color: #d8e0e8; spacing: 5px; }
QCheckBox::indicator {
    width: 14px; height: 14px; border: 1px solid #3d4d5c;
    border-radius: 3px; background: #0f1419;
}
QCheckBox::indicator:checked { background: #2f81f7; border-color: #2f81f7; }

/* ---------- 按钮 ---------- */
QPushButton {
    background: #1e262f; border: 1px solid #2a3540; border-radius: 5px;
    padding: 3px 10px; color: #d8e0e8; min-height: 20px;
}
QPushButton:hover { background: #26303a; border-color: #3d4d5c; }
QPushButton:pressed { background: #2a3540; }
QPushButton:disabled { color: #55606b; background: #171d24; border-color: #222b35; }
QPushButton:checked { background: rgba(47,129,247,0.22); border-color: #2f81f7; color: #ffffff; font-weight: bold; }
QPushButton:focus { border-color: #2f81f7; }

/* ---------- 卡片容器 ---------- */
QFrame#card, QGroupBox {
    background: #171d24; border: 1px solid #2a3540; border-radius: 6px;
}
QGroupBox { margin-top: 8px; padding-top: 6px; font-weight: bold; color: #d8e0e8; }
QGroupBox::title { subcontrol-origin: margin; left: 10px; padding: 0 4px; color: #8b98a5; }

/* ---------- 页签栏 ---------- */
QTabWidget::pane { border: 1px solid #2a3540; border-radius: 0 6px 6px 6px; background: #171d24; top: -1px; }
QTabBar { background: transparent; }
QTabBar::tab {
    background: transparent; color: #7d8b99;
    padding: 6px 16px; border: none; border-bottom: 2px solid transparent;
    font-size: 12px;
}
QTabBar::tab:hover { background: #1e262f; color: #d8e0e8; }
QTabBar::tab:selected { color: #79c0ff; background: #1e262f; border-bottom: 2px solid #2f81f7; font-weight: bold; }

/* ---------- 表格 ---------- */
QTableWidget {
    background: #171d24; alternate-background-color: #1b222b;
    border: 1px solid #2a3540; border-radius: 5px;
    gridline-color: #222b35; color: #d8e0e8;
    selection-background-color: rgba(47,129,247,0.26); selection-color: #ffffff;
}
QTableWidget::item { padding: 2px 8px; border: none; }
QHeaderView::section {
    background: #1e262f; color: #8b98a5; font-weight: bold;
    padding: 5px 8px; border: none; border-bottom: 1px solid #2a3540;
    border-right: 1px solid #222b35; font-size: 11px;
}
QHeaderView::section:last { border-right: none; }

/* ---------- 树 & 列表 ---------- */
QTreeWidget, QListWidget {
    background: #171d24; alternate-background-color: #1a2129;
    border: 1px solid #2a3540; border-radius: 5px; color: #d8e0e8;
    selection-background-color: rgba(47,129,247,0.24); selection-color: #ffffff;
}
QTreeWidget::item, QListWidget::item { padding: 2px 4px; border-radius: 3px; }
QTreeWidget::item:hover, QListWidget::item:hover { background: rgba(255,255,255,0.05); }

/* ---------- 菜单 ---------- */
QMenu { background: #171d24; border: 1px solid #2a3540; color: #d8e0e8; padding: 4px; }
QMenu::item { padding: 5px 18px; border-radius: 3px; }
QMenu::item:selected { background: rgba(47,129,247,0.28); color: #ffffff; }
QMenu::separator { height: 1px; background: #2a3540; margin: 4px 6px; }

/* ---------- 分隔条 ---------- */
QSplitter::handle { background: #2a3540; }
QSplitter::handle:hover { background: #3d4d5c; }
QSplitter::handle:horizontal { width: 4px; }
QSplitter::handle:vertical { height: 4px; }

QScrollArea { border: none; }
QScrollBar:vertical { background: #0f1419; width: 8px; margin: 0; border: none; }
QScrollBar::handle:vertical { background: #2a3540; border-radius: 4px; min-height: 24px; }
QScrollBar::handle:vertical:hover { background: #3d4d5c; }
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0; }
QScrollBar:horizontal { background: #0f1419; height: 8px; margin: 0; border: none; }
QScrollBar::handle:horizontal { background: #2a3540; border-radius: 4px; min-width: 24px; }
QScrollBar::handle:horizontal:hover { background: #3d4d5c; }
QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal { width: 0; }

QStatusBar { background: #171d24; border-top: 1px solid #2a3540; color: #7d8b99; }
QToolTip { background: #1e262f; color: #d8e0e8; border: 1px solid #3d4d5c; padding: 4px 8px; border-radius: 4px; }
QMessageBox, QProgressDialog { background: #171d24; color: #d8e0e8; }
"""


APP_QSS = build_app_qss('light')


def main():
    app = QApplication(sys.argv)
    app.setStyle('Fusion')
    _ico = paths.icon_path()
    if os.path.isfile(_ico):
        app.setWindowIcon(QIcon(_ico))
    saved_theme = _load_prefs().get('theme', 'light')
    if saved_theme not in ('dark', 'light'):
        saved_theme = 'light'
    app.setStyleSheet(build_app_qss(saved_theme))
    try:
        import fonts
        n = fonts.ensure_fonts()
        fam = fonts.best_ui_font()
        if fam:
            f = QFont(fam)
            f.setPointSize(9)
            app.setFont(f)
    except Exception:
        pass
    w = BufferWindow(theme=saved_theme)
    w.show()
    if len(sys.argv) > 1 and os.path.isfile(sys.argv[1]):
        w.load(sys.argv[1])
    return app.exec()


if __name__ == '__main__':
    sys.exit(main())
