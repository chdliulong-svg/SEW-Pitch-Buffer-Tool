# -*- coding: utf-8 -*-
"""
plotpage.py —— 多页面绘图区（类 SignalAgent 风格）

每个 Page = 一个独立坐标区，可叠加多条曲线。
支持:
    - 多页面（新建/关闭/切换）
    - 曲线叠加、自动配色/图例
    - 鼠标框选缩放、滚轮缩放、右键复位
    - 十字光标 + 数值提示
    - 统计栏（均值/最大/最小/标准差）
"""

import html
import json
import math
import os
import numpy as np
import pyqtgraph as pg
from PySide6.QtCore import Qt, Signal, QEvent, QPointF
from PySide6.QtGui import QColor, QAction
from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel, QComboBox,
    QPushButton, QTableWidget, QTableWidgetItem, QHeaderView,
    QSplitter, QCheckBox, QSizePolicy, QFileDialog, QMenu, QFrame,
    QWidgetAction, QInputDialog,
)

pg.setConfigOptions(antialias=True)

# 曲线配色（15 色循环，与 Web 版高对比暗色系一致）
CURVE_COLORS = [
    '#2f81f7', '#e5484d', '#30a46c', '#f5a524', '#a58ad4',
    '#00b8d9', '#ff7ab2', '#8b98a5', '#b8863b', '#4cc38a',
    '#7f5af0', '#ff9f45', '#26a0a0', '#d6686b', '#8ea8c3',
]

# 轴标识配色（与 Web 版一致）
AXIS_COLORS = {1: '#2f81f7', 2: '#e5484d', 3: '#30a46c'}

PLOT_BG = '#131820'
PANEL_BG = '#171d24'
PANEL2_BG = '#1e262f'
BORDER_COL = '#2a3540'
TEXT_COL = '#d8e0e8'
TEXT_DIM = '#7d8b99'
ACCENT_COL = '#2f81f7'

PLOT_THEMES = {
    'dark': {
        'plot_bg': '#131820',
        'panel_bg': '#171d24',
        'panel2_bg': '#1e262f',
        'hover_bg': '#26303a',
        'hover_border': '#3d4d5c',
        'border': '#2a3540',
        'text': '#d8e0e8',
        'text_dim': '#7d8b99',
        'axis_text': '#8b98a5',
        'accent': '#2f81f7',
        'disabled_bg': '#171d24',
        'disabled_fg': '#55606b',
        'disabled_border': '#222b35',
        'vline_rgba': (255, 255, 255, 225),
        'legend_bg': (23, 29, 36, 220),
        'tooltip_bg': 'rgba(15,20,25,0.93)',
        'tooltip_border': '#3d4d5c',
        'tooltip_head': '#f1f5f9',
        'empty_bg': 'rgba(23,29,36,0.92)',
        'cursor_fg': '#9fb0c2',
        'cursor_bg': '#171d24',
        'ab_fg': '#fde68a',
        'ab_bg': 'rgba(245,165,36,0.12)',
        'ab_border': 'rgba(245,165,36,0.45)',
        'dot_fill': '#131820',
        'tab_idle_bg': '#1e262f',
        'tab_idle_fg': '#9fb0c2',
        'tab_x_hover': '#ffffff',
        'ops_bg': '#1e262f',
        'ops_fg': '#9fb0c2',
        'ops_eye_on': '#79c0ff',
        'grid_alpha': 0.78,
    },
    'light': {
        'plot_bg': '#ffffff',
        'panel_bg': '#ffffff',
        'panel2_bg': '#f1f5f9',
        'hover_bg': '#e2e8f0',
        'hover_border': '#94a3b8',
        'border': '#cbd5e1',
        'text': '#1e293b',
        'text_dim': '#64748b',
        'axis_text': '#475569',
        'accent': '#2563eb',
        'disabled_bg': '#f8fafc',
        'disabled_fg': '#9ca3af',
        'disabled_border': '#e2e8f0',
        'vline_rgba': (15, 23, 42, 220),
        'legend_bg': (255, 255, 255, 225),
        'tooltip_bg': 'rgba(255,255,255,0.96)',
        'tooltip_border': '#cbd5e1',
        'tooltip_head': '#0f172a',
        'empty_bg': 'rgba(248,250,252,0.96)',
        'cursor_fg': '#475569',
        'cursor_bg': '#f8fafc',
        'ab_fg': '#92400e',
        'ab_bg': '#fffbeb',
        'ab_border': '#fcd34d',
        'dot_fill': '#ffffff',
        'tab_idle_bg': '#f1f5f9',
        'tab_idle_fg': '#1e293b',
        'tab_x_hover': '#dc2626',
        'ops_bg': '#ffffff',
        'ops_fg': '#475569',
        'ops_eye_on': '#2563eb',
        'grid_alpha': 0.72,
    },
}


def get_plot_theme(theme='light'):
    return PLOT_THEMES['light' if theme != 'dark' else 'dark']


def _mode_btn_css(theme='dark'):
    pt = get_plot_theme(theme)
    return (
        'QPushButton{background:%s;border:1px solid %s;'
        'border-radius:5px;padding:3px 10px;color:%s;}'
        'QPushButton:hover{background:%s;border-color:%s;}'
        'QPushButton:checked{background:%s;color:#ffffff;'
        'border:1px solid %s;font-weight:bold;}'
        % (pt['panel2_bg'], pt['border'], pt['text'],
           pt['hover_bg'], pt['hover_border'], pt['accent'], pt['accent'])
    )


def _tool_btn_css(theme='dark'):
    pt = get_plot_theme(theme)
    return (
        'QPushButton{background:%s;border:1px solid %s;'
        'border-radius:5px;padding:3px 10px;color:%s;}'
        'QPushButton:hover:enabled{background:%s;border-color:%s;}'
        'QPushButton:disabled{color:%s;background:%s;border-color:%s;}'
        % (pt['panel2_bg'], pt['border'], pt['text'],
           pt['hover_bg'], pt['hover_border'],
           pt['disabled_fg'], pt['disabled_bg'], pt['disabled_border'])
    )


_MODE_BTN_CSS = _mode_btn_css('dark')
_TOOL_BTN_CSS = _tool_btn_css('dark')


def axis_tag(axis):
    return '轴%d' % axis


def _make_vline_pen(rgba=(255, 255, 255, 225)):
    pen = pg.mkPen(QColor(*rgba), width=1, style=Qt.SolidLine)
    pen.setCosmetic(True)
    return pen


def _make_ref_pen(color_hex, style=Qt.DashLine, width=1.5):
    pen = pg.mkPen(QColor(color_hex), width=width, style=style)
    pen.setCosmetic(True)
    return pen


def _style_legend(legend, theme='dark'):
    if legend is None:
        return
    pt = get_plot_theme(theme)
    try:
        legend.setBrush(pg.mkBrush(*pt['legend_bg']))
        legend.setPen(pg.mkPen(pt['border']))
        legend.setLabelTextColor(pt['text'])
        for _sample, lbl in getattr(legend, 'items', ()) or ():
            if hasattr(lbl, 'setText'):
                lbl.setText(lbl.text, color=pt['text'])
    except Exception:
        pass


def _style_axis(ax, line_color=BORDER_COL, text_color='#8b98a5'):
    if ax is None:
        return
    try:
        ax.setPen(pg.mkPen(line_color))
        ax.setTextPen(pg.mkPen(text_color))
    except Exception:
        pass


_ALIGNED_GRID_DIVS = 5


def _clean_axis_float(v):
    if not math.isfinite(v) or abs(v) < 1e-12:
        return 0.0
    return float('%.12g' % v)


def _format_axis_tick(val, step):
    if not math.isfinite(val) or abs(val) < 1e-12:
        return '0'
    if step <= 0 or step >= 1e5 or step < 1e-4:
        return '%.4g' % val
    s_str = ('%.6f' % step).rstrip('0').rstrip('.')
    dec = len(s_str.split('.')[1]) if '.' in s_str else 0
    txt = ('%.' + str(dec) + 'f') % val
    if txt == '-0' or txt == '-0.' + ('0' * dec):
        txt = '0' if dec == 0 else ('0.' + '0' * dec)
    return txt


def _compute_aligned_y_axis(lo, hi, n_div=_ALIGNED_GRID_DIVS):
    if not (math.isfinite(lo) and math.isfinite(hi)):
        base, step = 0.0, 1.0
        ticks = [(float(i), str(i)) for i in range(n_div + 1)]
        return base, base + n_div * step, step, ticks
    if lo > hi:
        lo, hi = hi, lo
    if hi - lo < 1e-12:
        pad = max(abs(lo) * 0.1, 0.5)
        lo -= pad
        hi += pad
    raw_span = hi - lo
    r_lo = lo - raw_span * 0.04
    r_hi = hi + raw_span * 0.04
    rough = (r_hi - r_lo) / n_div
    exp = int(math.floor(math.log10(max(rough, 1e-12))))
    mag = 10.0 ** exp
    best_step, best_base, best_top = rough, r_lo, r_lo + n_div * rough
    for mult in (1.0, 2.0, 2.5, 5.0, 10.0, 20.0, 25.0, 50.0, 100.0):
        step = mult * mag
        base = math.floor(r_lo / step + 1e-9) * step
        top = base + n_div * step
        if top >= r_hi - 1e-9 * max(1.0, abs(step)):
            best_step, best_base, best_top = step, base, top
            break
    best_base = _clean_axis_float(best_base)
    best_top = _clean_axis_float(best_top)
    best_step = _clean_axis_float(best_step)
    ticks = [
        (_clean_axis_float(best_base + i * best_step),
         _format_axis_tick(best_base + i * best_step, best_step))
        for i in range(n_div + 1)
    ]
    return best_base, best_top, best_step, ticks


def _normalize_values(v):
    arr = np.asarray(v, dtype=np.float64)
    fin = arr[np.isfinite(arr)]
    if not fin.size:
        return arr
    lo = float(fin.min())
    hi = float(fin.max())
    if hi - lo < 1e-12:
        out = arr.copy()
        out[np.isfinite(out)] = 50.0
        return out
    return (arr - lo) / (hi - lo) * 100.0


class _PlotSlot:
    """单个子绘图槽位（支持多Y轴与共享X轴）"""

    def __init__(self, page, index=0):
        self.page = page
        self.index = index
        self.curves = []       # [(curve_item, meta, color, t, v)]
        self.extra_axes = {}   # y_idx(>=2) -> (axis_item, viewbox, resize_slot)

        self.frame = QFrame()
        self.frame.setFrameShape(QFrame.StyledPanel)
        frame_lay = QVBoxLayout(self.frame)
        frame_lay.setContentsMargins(1, 1, 1, 1)
        frame_lay.setSpacing(0)

        pt = get_plot_theme(getattr(self.page, '_theme', 'dark'))
        self.plot = pg.PlotWidget()
        self.plot.setBackground(pt['plot_bg'])
        self.plot.showGrid(x=True, y=True, alpha=pt['grid_alpha'])
        self.plot.getAxis('right').setGrid(False)
        self.plot.getAxis('bottom').enableAutoSIPrefix(False)
        self.plot.setLabel('bottom', '时间', units='s', color=pt['axis_text'])
        _style_axis(self.plot.getAxis('bottom'), pt['border'], pt['axis_text'])
        _style_axis(self.plot.getAxis('left'), pt['border'], pt['axis_text'])
        self.legend = self.plot.addLegend(offset=(10, 10))
        _style_legend(self.legend, getattr(self.page, '_theme', 'dark'))
        self.plot.setMouseEnabled(x=True, y=True)
        self.plot.enableAutoRange(axis='xy', enable=False)
        self.plot.setDownsampling(auto=True, mode='peak')
        self.plot.setClipToView(True)
        self.plot.plotItem.vb.setMouseMode(pg.ViewBox.PanMode)

        self.vline = pg.InfiniteLine(angle=90, movable=False, pen=_make_vline_pen(pt['vline_rgba']))
        self.vline.setZValue(15)
        self.vline.setVisible(False)
        self.plot.addItem(self.vline, ignoreBounds=True)

        self.trig_line = pg.InfiniteLine(
            angle=90, movable=False, pen=_make_ref_pen('#f5a524', Qt.DashLine),
            label='触发点', labelOpts={'position': 0.96, 'color': '#f5a524'})
        self.trig_line.setZValue(12)
        self.trig_line.setVisible(False)
        self.plot.addItem(self.trig_line, ignoreBounds=True)

        self.event_line = pg.InfiniteLine(
            angle=90, movable=False, pen=_make_ref_pen('#fb923c', Qt.SolidLine, 1.5),
            label='事件', labelOpts={'position': 0.88, 'color': '#fb923c'})
        self.event_line.setZValue(13)
        self.event_line.setVisible(False)
        self.plot.addItem(self.event_line, ignoreBounds=True)

        self.ab_lines = {
            'A': pg.InfiniteLine(
                angle=90, movable=True,
                pen=_make_ref_pen('#f5a524', Qt.DashDotLine, 1.5),
                hoverPen=_make_ref_pen('#f5a524', Qt.SolidLine, 2.5),
                label='A', labelOpts={'position': 0.92, 'color': '#f5a524'}),
            'B': pg.InfiniteLine(
                angle=90, movable=True,
                pen=_make_ref_pen('#38bdf8', Qt.DashDotLine, 1.5),
                hoverPen=_make_ref_pen('#38bdf8', Qt.SolidLine, 2.5),
                label='B', labelOpts={'position': 0.92, 'color': '#38bdf8'}),
        }
        for _w, _ln in self.ab_lines.items():
            _ln.setZValue(14)
            _ln.setVisible(False)
            _ln.sigPositionChanged.connect(
                lambda l, w=_w: self.page._on_ab_line_moved(w, float(l.value())))
            self.plot.addItem(_ln, ignoreBounds=True)

        self.hover_dots = pg.ScatterPlotItem(size=8, pxMode=True)
        self.hover_dots.setZValue(20)
        self.hover_dots.setVisible(False)
        self.plot.plotItem.vb.addItem(self.hover_dots, ignoreBounds=True)

        self.tooltip_lbl = QLabel(self.plot)
        self.tooltip_lbl.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        self.tooltip_lbl.setStyleSheet(
            'QLabel{background:rgba(15,20,25,0.93);border:1px solid #3d4d5c;'
            'border-radius:6px;padding:6px 10px;color:#d8e0e8;'
            'font-family:Consolas,"Microsoft YaHei",sans-serif;font-size:11px;}'
        )
        self.tooltip_lbl.hide()

        self.empty_card = QFrame(self.plot)
        self.empty_card.setObjectName('slotEmptyCard')
        self.empty_card.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        self.empty_card.setStyleSheet(
            'QFrame#slotEmptyCard{background:rgba(23,29,36,0.92);'
            'border:1px dashed #2a3540;border-radius:10px;}'
        )
        ec_lay = QVBoxLayout(self.empty_card)
        ec_lay.setContentsMargins(24, 16, 24, 16)
        ec_lay.setSpacing(6)
        self._ec_icon = QLabel('〜')
        self._ec_icon.setAlignment(Qt.AlignCenter)
        self._ec_icon.setStyleSheet('font-size:26px;color:#2f81f7;font-weight:bold;background:transparent;border:none;')
        ec_lay.addWidget(self._ec_icon)
        self._ec_title = QLabel('当前画布暂无曲线')
        self._ec_title.setAlignment(Qt.AlignCenter)
        self._ec_title.setStyleSheet('color:#d8e0e8;font-size:13px;font-weight:bold;background:transparent;border:none;')
        ec_lay.addWidget(self._ec_title)
        self._ec_desc = QLabel('双击左侧信号作图（Ctrl+双击=新页面），或点击左下角快捷按钮 / 右上角「常用模板」')
        self._ec_desc.setAlignment(Qt.AlignCenter)
        self._ec_desc.setStyleSheet('color:#7d8b99;font-size:11px;background:transparent;border:none;')
        ec_lay.addWidget(self._ec_desc)
        self.empty_card.adjustSize()

        self.proxy = pg.SignalProxy(
            self.plot.scene().sigMouseMoved,
            rateLimit=60,
            slot=lambda evt: self.page._on_slot_mouse_moved(self, evt))
        self.plot.installEventFilter(self.page)
        self.plot.viewport().installEventFilter(self.page)

        frame_lay.addWidget(self.plot)
        self.set_theme(getattr(self.page, '_theme', 'dark'))
        self.update_empty_overlay()

    def set_theme(self, theme='dark'):
        pt = get_plot_theme(theme)
        self.plot.setBackground(pt['plot_bg'])
        grid_on = getattr(getattr(self.page, 'chk_grid', None), 'isChecked', lambda: True)()
        self.plot.showGrid(x=grid_on, y=grid_on, alpha=pt['grid_alpha'] if grid_on else 0.0)
        self.plot.getAxis('right').setGrid(False)
        _style_axis(self.plot.getAxis('bottom'), pt['border'], pt['axis_text'])
        if not self.extra_axes:
            _style_axis(self.plot.getAxis('left'), pt['border'], pt['axis_text'])
        self.plot.setLabel('bottom', '时间', units='s', color=pt['axis_text'])
        _style_legend(self.legend, theme)
        self.vline.setPen(_make_vline_pen(pt['vline_rgba']))
        self.tooltip_lbl.setStyleSheet(
            'QLabel{background:%s;border:1px solid %s;'
            'border-radius:6px;padding:6px 10px;color:%s;'
            'font-family:Consolas,"Microsoft YaHei",sans-serif;font-size:11px;}'
            % (pt['tooltip_bg'], pt['tooltip_border'], pt['text'])
        )
        self.empty_card.setStyleSheet(
            'QFrame#slotEmptyCard{background:%s;border:1px dashed %s;border-radius:10px;}'
            % (pt['empty_bg'], pt['border'])
        )
        self._ec_icon.setStyleSheet(
            'font-size:26px;color:%s;font-weight:bold;background:transparent;border:none;'
            % pt['accent'])
        self._ec_title.setStyleSheet(
            'color:%s;font-size:13px;font-weight:bold;background:transparent;border:none;'
            % pt['text'])
        self._ec_desc.setStyleSheet(
            'color:%s;font-size:11px;background:transparent;border:none;'
            % pt['text_dim'])

    def layout_overlays(self):
        if self.empty_card.isVisible():
            self.empty_card.adjustSize()
            pw, ph = self.plot.width(), self.plot.height()
            cw, ch = self.empty_card.width(), self.empty_card.height()
            self.empty_card.move(max(12, (pw - cw) // 2), max(12, (ph - ch) // 2))

    def update_empty_overlay(self):
        has_curves = bool(self.curves)
        self.empty_card.setVisible(not has_curves)
        if not has_curves:
            self.layout_overlays()

    def hide_guide(self):
        self.vline.setVisible(False)
        self.hover_dots.setVisible(False)
        self.tooltip_lbl.hide()

    def set_active_style(self, active, multi_sub):
        pt = get_plot_theme(getattr(self.page, '_theme', 'dark'))
        if multi_sub and active:
            self.frame.setStyleSheet(
                'QFrame{border:2px solid %s;border-radius:4px;background:%s;}'
                % (pt['accent'], pt['plot_bg']))
        else:
            self.frame.setStyleSheet(
                'QFrame{border:1px solid %s;border-radius:3px;background:%s;}'
                % (pt['border'], pt['plot_bg']))

    def _clear_extra_axes(self):
        main_vb = self.plot.plotItem.vb
        for y_idx, (ax, vb, slot_fn) in list(self.extra_axes.items()):
            try:
                main_vb.sigResized.disconnect(slot_fn)
            except Exception:
                pass
            for ch in list(vb.addedItems):
                vb.removeItem(ch)
            if self.plot.scene() is not None:
                try:
                    self.plot.scene().removeItem(vb)
                except Exception:
                    pass
            if y_idx >= 3:
                try:
                    self.plot.plotItem.layout.removeItem(ax)
                except Exception:
                    pass
        self.extra_axes.clear()
        self.plot.hideAxis('right')
        left_ax = self.plot.getAxis('left')
        left_ax.setLabel('')
        try:
            left_ax.setTicks(None)
        except Exception:
            pass
        pt = get_plot_theme(getattr(self.page, '_theme', 'dark'))
        _style_axis(left_ax, pt['border'], pt['axis_text'])

    def _ensure_y_axis(self, y_idx, color, unit_label):
        if y_idx <= 1:
            if unit_label:
                ax = self.plot.getAxis('left')
                ax.setLabel(unit_label, color=color)
                ax.setTextPen(pg.mkPen(color))
            return self.plot.plotItem.vb

        if y_idx in self.extra_axes:
            return self.extra_axes[y_idx][1]

        main_vb = self.plot.plotItem.vb
        if y_idx == 2:
            self.plot.showAxis('right')
            ax = self.plot.getAxis('right')
        else:
            ax = pg.AxisItem('right')
            self.plot.plotItem.layout.addItem(ax, 2, 2 + (y_idx - 2))

        ax.setLabel(unit_label or ('Y%d' % y_idx), color=color)
        ax.setPen(pg.mkPen(color))
        ax.setTextPen(pg.mkPen(color))
        ax.setGrid(False)

        vb = pg.ViewBox()
        vb.setZValue(-10)
        vb.setAcceptedMouseButtons(Qt.NoButton)
        self.plot.scene().addItem(vb)
        ax.linkToView(vb)
        vb.setXLink(main_vb)

        def _sync_geom(*_args, _vb=vb, _mvb=main_vb):
            _vb.setGeometry(_mvb.sceneBoundingRect())
            _vb.linkedViewChanged(_mvb, _vb.XAxis)

        main_vb.sigResized.connect(_sync_geom)
        _sync_geom()
        self.extra_axes[y_idx] = (ax, vb, _sync_geom)
        return vb

    def _assign_y_indices(self, multi_y):
        group_map = {}
        out = []
        labels = {}
        colors = {}
        for _curve, meta, color, _t, _v in self.curves:
            manual = meta.get('y_axis')
            if manual and manual >= 1:
                yi = min(4, int(manual))
            elif not multi_y:
                yi = 1
            else:
                unit = meta.get('unit') or ''
                gkey = unit or ('__bit__' if meta.get('kind') == 'bit' else '__num__')
                if gkey not in group_map:
                    group_map[gkey] = min(4, len(group_map) + 1)
                yi = group_map[gkey]
            out.append(yi)
            if yi not in labels:
                labels[yi] = meta.get('unit') or ('状态' if meta.get('kind') == 'bit' else '')
            if yi not in colors:
                colors[yi] = color
        return out, labels, colors

    def _build_curve_item(self, meta, color, t, v, lw, show_pts, normalize=False):
        label = meta.get('label', meta.get('key', '?'))
        ax = meta.get('axis')
        if ax is not None:
            label = '%s %s' % (axis_tag(ax), label)
        pen = pg.mkPen(color=color, width=lw)
        kind = meta.get('kind', 'analog')
        yv = _normalize_values(v) if normalize else v
        # 不传 name：pyqtgraph 会在 PlotItem.addItem 时按 name 自动加一次图例，
        # 而这里统一由 PlotSlot.add_curve/rebuild 手动 legend.addItem（多Y轴曲线
        # 加到 extra_axes 的 ViewBox 上也靠手动添加）。两者叠加会导致图例重复。
        kw = dict(pen=pen, connect='finite')
        if kind == 'bit':
            kw['stepMode'] = 'right'
        curve = pg.PlotDataItem(t, yv, **kw)
        if show_pts:
            curve.setSymbol('s' if kind == 'bit' else 'o')
            curve.setSymbolSize(4)
            curve.setSymbolBrush(color)
        if meta.get('hidden'):
            curve.setVisible(False)
        return curve, label

    def add_curve(self, meta, t, v, color, lw, show_pts, multi_y, normalize=False):
        t_arr = np.asarray(t)
        v_arr = np.asarray(v)
        curve, label = self._build_curve_item(
            meta, color, t_arr, v_arr, lw, show_pts, normalize=normalize)
        self.curves.append((curve, meta, color, t_arr, v_arr))
        if multi_y or (meta.get('y_axis') and meta.get('y_axis') > 1):
            self.rebuild(lw, show_pts, multi_y, normalize=normalize)
            self.update_empty_overlay()
            return self.curves[-1][0]
        self.plot.addItem(curve)
        if self.legend is not None:
            self.legend.addItem(curve, label)
        self.update_empty_overlay()
        return curve

    def rebuild(self, lw, show_pts, multi_y, normalize=False):
        saved = [(m, c, t, v) for _cv, m, c, t, v in self.curves]
        for cv, _m, _c, _t, _v in self.curves:
            try:
                self.plot.removeItem(cv)
            except Exception:
                pass
            for _ax, vb, _fn in self.extra_axes.values():
                try:
                    vb.removeItem(cv)
                except Exception:
                    pass
        if self.legend is not None:
            self.legend.clear()
        self._clear_extra_axes()
        self.curves = []

        temp = [(None, m, c, t, v) for m, c, t, v in saved]
        self.curves = temp
        y_indices, labels, colors = self._assign_y_indices(multi_y)
        max_y = max(y_indices) if y_indices else 1
        self.curves = []

        for (m, c, t, v), yi in zip(saved, y_indices):
            vb = self._ensure_y_axis(
                yi,
                colors.get(yi, c),
                ('归一化(%)' if normalize else (labels.get(yi, '') if max_y > 1 else '')))
            curve, label = self._build_curve_item(
                m, c, t, v, lw, show_pts, normalize=normalize)
            vb.addItem(curve)
            if self.legend is not None:
                self.legend.addItem(curve, label)
            self.curves.append((curve, m, c, t, v))

    def remove_curve_obj(self, idx):
        if not (0 <= idx < len(self.curves)):
            return
        curve, _m, _c, _t, _v = self.curves.pop(idx)
        try:
            self.plot.removeItem(curve)
        except Exception:
            pass
        for _ax, vb, _fn in self.extra_axes.values():
            try:
                vb.removeItem(curve)
            except Exception:
                pass
        if self.legend is not None:
            try:
                self.legend.removeItem(curve)
            except Exception:
                pass
        self.update_empty_overlay()

    def apply_style(self, lw, show_pts):
        for curve, meta, color, _t, _v in self.curves:
            curve.setPen(pg.mkPen(color=color, width=lw))
            if show_pts:
                curve.setSymbol('s' if meta.get('kind') == 'bit' else 'o')
                curve.setSymbolSize(4)
                curve.setSymbolBrush(color)
            else:
                curve.setSymbol(None)

    def auto_range_y(self, visible_only=False, multi_y=False, normalize=False):
        if not self.curves:
            return
        main_vb = self.plot.plotItem.vb
        xmin, xmax = main_vb.viewRange()[0]
        y_indices, _, _ = self._assign_y_indices(multi_y)

        by_axis = {}
        for (_curve, meta, _color, t, v), yi in zip(self.curves, y_indices):
            if meta.get('hidden'):
                continue
            tt = np.asarray(t, dtype=np.float64)
            vv = _normalize_values(v) if normalize else np.asarray(v, dtype=np.float64)
            n = min(len(tt), len(vv))
            if not n:
                continue
            tt, vv = tt[:n], vv[:n]
            if visible_only:
                mask = (tt >= xmin) & (tt <= xmax) & np.isfinite(vv)
                sub = vv[mask]
                if not sub.size:
                    sub = vv[np.isfinite(vv)]
            else:
                sub = vv[np.isfinite(vv)]
            if sub.size:
                lst = by_axis.setdefault(yi, [])
                lst.append((float(sub.min()), float(sub.max())))

        is_multi = (len(by_axis) > 1 or bool(self.extra_axes)) and not normalize
        if not is_multi:
            try:
                self.plot.getAxis('left').setTicks(None)
            except Exception:
                pass
        for yi, pairs in by_axis.items():
            lo = min(p[0] for p in pairs)
            hi = max(p[1] for p in pairs)
            vb = main_vb if yi <= 1 else (
                self.extra_axes[yi][1] if yi in self.extra_axes else main_vb)
            if is_multi:
                base, top, _step, ticks = _compute_aligned_y_axis(
                    lo, hi, _ALIGNED_GRID_DIVS)
                vb.setYRange(base, top, padding=0)
                ax = self.plot.getAxis('left') if yi <= 1 else (
                    self.extra_axes[yi][0] if yi in self.extra_axes else None)
                if ax is not None:
                    ax.setTicks([ticks, []])
            else:
                if hi - lo < 1e-12:
                    lo -= 0.5
                    hi += 0.5
                pad = (hi - lo) * 0.05
                vb.setYRange(lo - pad, hi + pad, padding=0)

    def reset_view(self, multi_y=False, normalize=False):
        if not self.curves:
            return
        ctrl = getattr(self.plot.plotItem, 'ctrl', None)
        had_clip = None
        if ctrl is not None and hasattr(ctrl, 'clipToViewCheck'):
            had_clip = ctrl.clipToViewCheck.isChecked()
            ctrl.clipToViewCheck.setChecked(False)
        try:
            self.plot.enableAutoRange(axis='xy', enable=True)
            self.plot.autoRange()
        finally:
            self.plot.enableAutoRange(axis='xy', enable=False)
            if had_clip is not None:
                ctrl.clipToViewCheck.setChecked(had_clip)
        if self.extra_axes or normalize:
            self.auto_range_y(visible_only=False, multi_y=multi_y, normalize=normalize)

    def clear(self, show_legend=True, show_grid=True):
        for curve, _m, _c, _t, _v in self.curves:
            try:
                self.plot.removeItem(curve)
            except Exception:
                pass
        self.curves = []
        self._clear_extra_axes()
        # 显式清理并从场景摘除旧图例，防止多Y轴或已清空槽位残留条目
        if self.legend is not None:
            try:
                self.legend.clear()
                if self.legend.scene() is not None:
                    self.legend.scene().removeItem(self.legend)
            except Exception:
                pass
            self.plot.plotItem.legend = None
            self.legend = None
        theme_name = getattr(self.page, '_theme', 'dark')
        pt = get_plot_theme(theme_name)
        self.plot.clear()
        self.plot.setBackground(pt['plot_bg'])
        self.plot.showGrid(x=show_grid, y=show_grid, alpha=pt['grid_alpha'] if show_grid else 0.0)
        self.plot.getAxis('right').setGrid(False)
        self.plot.getAxis('bottom').enableAutoSIPrefix(False)
        self.plot.setLabel('bottom', '时间', units='s', color=pt['axis_text'])
        _style_axis(self.plot.getAxis('bottom'), pt['border'], pt['axis_text'])
        _style_axis(self.plot.getAxis('left'), pt['border'], pt['axis_text'])
        self.vline = pg.InfiniteLine(angle=90, movable=False, pen=_make_vline_pen(pt['vline_rgba']))
        self.vline.setZValue(15)
        self.vline.setVisible(False)
        self.plot.addItem(self.vline, ignoreBounds=True)
        self.trig_line = pg.InfiniteLine(
            angle=90, movable=False, pen=_make_ref_pen('#f5a524', Qt.DashLine),
            label='触发点', labelOpts={'position': 0.96, 'color': '#f5a524'})
        self.trig_line.setZValue(12)
        self.trig_line.setVisible(False)
        self.plot.addItem(self.trig_line, ignoreBounds=True)
        self.event_line = pg.InfiniteLine(
            angle=90, movable=False, pen=_make_ref_pen('#fb923c', Qt.SolidLine, 1.5),
            label='事件', labelOpts={'position': 0.88, 'color': '#fb923c'})
        self.event_line.setZValue(13)
        self.event_line.setVisible(False)
        self.plot.addItem(self.event_line, ignoreBounds=True)
        self.ab_lines = {
            'A': pg.InfiniteLine(
                angle=90, movable=True,
                pen=_make_ref_pen('#f5a524', Qt.DashDotLine, 1.5),
                hoverPen=_make_ref_pen('#f5a524', Qt.SolidLine, 2.5),
                label='A', labelOpts={'position': 0.92, 'color': '#f5a524'}),
            'B': pg.InfiniteLine(
                angle=90, movable=True,
                pen=_make_ref_pen('#38bdf8', Qt.DashDotLine, 1.5),
                hoverPen=_make_ref_pen('#38bdf8', Qt.SolidLine, 2.5),
                label='B', labelOpts={'position': 0.92, 'color': '#38bdf8'}),
        }
        for _w, _ln in self.ab_lines.items():
            _ln.setZValue(14)
            _ln.setVisible(False)
            _ln.sigPositionChanged.connect(
                lambda l, w=_w: self.page._on_ab_line_moved(w, float(l.value())))
            self.plot.addItem(_ln, ignoreBounds=True)
        self.hover_dots = pg.ScatterPlotItem(size=8, pxMode=True)
        self.hover_dots.setZValue(20)
        self.hover_dots.setVisible(False)
        self.plot.plotItem.vb.addItem(self.hover_dots, ignoreBounds=True)
        self.tooltip_lbl.hide()
        self.legend = self.plot.addLegend(offset=(10, 10))
        _style_legend(self.legend, theme_name)
        self.legend.setVisible(show_legend)
        self.update_empty_overlay()


class PlotPage(QWidget):
    """单个绘图页面（支持多子图与多Y轴）"""

    statsChanged = Signal()
    curvesChanged = Signal()

    @property
    def btn_del_sub(self):
        return self._mp.btn_del_sub if self._mp is not None else None

    @property
    def btn_exit_focus(self):
        return self._mp.btn_exit_focus if self._mp is not None else None

    def __init__(self, title='Page1', parent=None):
        super().__init__(parent)
        # 水平方向 Expanding，防止内部超长提示条撑大 sizeHint 干扰外层 QSplitter 分配。
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        self._mp = parent  # 所属 MultiPagePlot（子图按钮提升到共享栏后，通过它访问）
        self._theme = getattr(parent, '_theme', 'light')
        self.title = title
        self.curves = []          # [(curve_item, series_meta, color, t, v)]
        self._slots = []
        self._active_slot_idx = 0
        self._color_idx = 0
        self._hist = []           # [(xmin, xmax), ...]
        self._hist_idx = -1
        self._hist_lock = False
        self._auto_y_lock = False
        self._x_sync_lock = False
        self._shift_rect_active = False
        self._rdrag = None
        self._rdrag_suppress_ctx = False
        self._trigger_t = None
        self._event_t = None
        self._event_label = ''
        self._ab_mode = False
        self._ab_sync_lock = False
        self._cursor_a = None
        self._cursor_b = None
        self._last_hover_t = None
        self._stats_window_only = False
        self._stats_collapsed = False
        self._stats_rows = []
        self._shared_x = None
        self._focus_idx = None
        self.legend = None
        self._build_ui()

    def _build_ui(self):
        lay = QVBoxLayout(self)
        lay.setContentsMargins(2, 2, 2, 2)
        lay.setSpacing(2)

        # ---- 常用绘图工具栏 ----
        bar = QHBoxLayout()
        bar.setSpacing(4)

        pt = get_plot_theme(self._theme)
        mode_css = _mode_btn_css(self._theme)
        tool_css = _tool_btn_css(self._theme)

        self.btn_pan_mode = QPushButton('拖动')
        self.btn_pan_mode.setCheckable(True)
        self.btn_pan_mode.setChecked(True)
        self.btn_pan_mode.setToolTip('鼠标左键拖动画布（右键可缩放）')
        self.btn_pan_mode.setStyleSheet(mode_css)
        self.btn_pan_mode.clicked.connect(lambda: self.set_mouse_mode('pan'))
        bar.addWidget(self.btn_pan_mode)

        self.btn_zoom_mode = QPushButton('框选')
        self.btn_zoom_mode.setCheckable(True)
        self.btn_zoom_mode.setChecked(False)
        self.btn_zoom_mode.setToolTip('鼠标左键拖拽框选放大区域')
        self.btn_zoom_mode.setStyleSheet(mode_css)
        self.btn_zoom_mode.clicked.connect(lambda: self.set_mouse_mode('rect'))
        bar.addWidget(self.btn_zoom_mode)

        self._add_vsep(bar)

        self.btn_zoom_in = QPushButton('＋')
        self.btn_zoom_in.setToolTip('时间轴放大 2 倍')
        self.btn_zoom_in.setStyleSheet(tool_css)
        self.btn_zoom_in.clicked.connect(lambda: self.zoom_step(0.5))
        bar.addWidget(self.btn_zoom_in)

        self.btn_zoom_out = QPushButton('－')
        self.btn_zoom_out.setToolTip('时间轴缩小 2 倍')
        self.btn_zoom_out.setStyleSheet(tool_css)
        self.btn_zoom_out.clicked.connect(lambda: self.zoom_step(2.0))
        bar.addWidget(self.btn_zoom_out)

        self.btn_back = QPushButton('←')
        self.btn_back.setToolTip('回到上一个缩放视图')
        self.btn_back.setStyleSheet(tool_css)
        self.btn_back.setEnabled(False)
        self.btn_back.clicked.connect(lambda: self.goto_history(self._hist_idx - 1))
        bar.addWidget(self.btn_back)

        self.btn_fwd = QPushButton('→')
        self.btn_fwd.setToolTip('前进到下一个缩放视图')
        self.btn_fwd.setStyleSheet(tool_css)
        self.btn_fwd.setEnabled(False)
        self.btn_fwd.clicked.connect(lambda: self.goto_history(self._hist_idx + 1))
        bar.addWidget(self.btn_fwd)

        trig_wrap = QHBoxLayout()
        trig_wrap.setSpacing(2)
        self.btn_trigger = QPushButton('◎ 触发点')
        self.btn_trigger.setToolTip('一键缩放到故障触发点附近')
        self.btn_trigger.setStyleSheet(tool_css)
        self.btn_trigger.setEnabled(False)
        self.btn_trigger.clicked.connect(lambda: self.zoom_to_trigger(self._trig_half_win()))
        trig_wrap.addWidget(self.btn_trigger)
        self.cmb_trig_span = QComboBox()
        for _lbl, _val in (('±0.5s', 0.5), ('±1s', 1.0), ('±2s', 2.0), ('±5s', 5.0), ('±10s', 10.0), ('±30s', 30.0)):
            self.cmb_trig_span.addItem(_lbl, _val)
        self.cmb_trig_span.setCurrentIndex(4)
        self.cmb_trig_span.setToolTip('触发点聚焦半宽')
        trig_wrap.addWidget(self.cmb_trig_span)
        bar.addLayout(trig_wrap)

        self.btn_fit = QPushButton('复位视图')
        self.btn_fit.setToolTip('恢复 X/Y 全量范围')
        self.btn_fit.setStyleSheet(tool_css)
        self.btn_fit.clicked.connect(self.reset_view)
        bar.addWidget(self.btn_fit)

        self._add_vsep(bar)

        self.chk_auto = QCheckBox('自动Y')
        self.chk_auto.setChecked(True)
        self.chk_auto.setToolTip('Y 轴随 X 范围自动贴合当前可见数据')
        self.chk_auto.toggled.connect(self._on_auto_y_changed)
        bar.addWidget(self.chk_auto)

        self.chk_multi_y = QCheckBox('多Y轴')
        self.chk_multi_y.setChecked(False)
        self.chk_multi_y.setToolTip('按信号单位/类型自动分配多个独立 Y 轴')
        self.chk_multi_y.toggled.connect(self._on_multi_y_toggled)
        bar.addWidget(self.chk_multi_y)

        self.btn_ab_mode = QPushButton('‖ 双游标')
        self.btn_ab_mode.setCheckable(True)
        self.btn_ab_mode.setToolTip('开启后左键点击画布依次放置光标 A 与 B，计算 Δt 与 Δy')
        self.btn_ab_mode.setStyleSheet(mode_css)
        self.btn_ab_mode.toggled.connect(self._on_ab_mode_toggled)
        bar.addWidget(self.btn_ab_mode)

        self.btn_clear_ab = QPushButton('清游标')
        self.btn_clear_ab.setStyleSheet(tool_css)
        self.btn_clear_ab.setVisible(False)
        self.btn_clear_ab.clicked.connect(self.clear_ab_cursors)
        bar.addWidget(self.btn_clear_ab)

        # 次级显示选项收进弹出菜单，保持工具栏单行清爽
        self.btn_display = QPushButton('≡ 显示设置')
        self.btn_display.setStyleSheet(tool_css)
        self.display_menu = QMenu(self)
        disp_panel = QWidget(self.display_menu)
        dlay = QVBoxLayout(disp_panel)
        dlay.setContentsMargins(10, 8, 10, 8)
        dlay.setSpacing(6)

        self.chk_cross = QCheckBox('竖线读数')
        self.chk_cross.setChecked(True)
        self.chk_cross.setToolTip('悬停时显示 1px 细竖线')
        self.chk_cross.toggled.connect(self._on_crosshair_toggled)
        dlay.addWidget(self.chk_cross)

        self.chk_probe = QCheckBox('数据标签')
        self.chk_probe.setChecked(True)
        self.chk_probe.setToolTip('悬停时在曲线旁显示浮动数值标签')
        self.chk_probe.toggled.connect(self._on_probe_toggled)
        dlay.addWidget(self.chk_probe)

        self.chk_grid = QCheckBox('坐标网格')
        self.chk_grid.setChecked(True)
        self.chk_grid.toggled.connect(self._on_grid_toggled)
        dlay.addWidget(self.chk_grid)

        self.chk_legend = QCheckBox('显示图例')
        self.chk_legend.setChecked(True)
        self.chk_legend.toggled.connect(self._on_legend_toggled)
        dlay.addWidget(self.chk_legend)

        self.chk_trigger = QCheckBox('触发参考线')
        self.chk_trigger.setChecked(True)
        self.chk_trigger.toggled.connect(self._sync_trigger_lines)
        dlay.addWidget(self.chk_trigger)

        self.chk_pts = QCheckBox('显示数据点')
        self.chk_pts.toggled.connect(self._apply_style)
        dlay.addWidget(self.chk_pts)

        self.chk_sync_x = QCheckBox('同步X轴')
        self.chk_sync_x.setChecked(True)
        self.chk_sync_x.setToolTip('开启后，切换/新建子图时沿用同一 X 轴时间窗口')
        self.chk_sync_x.toggled.connect(self._on_sync_x_toggled)
        dlay.addWidget(self.chk_sync_x)

        self.chk_norm = QCheckBox('0~100% 归一化')
        self.chk_norm.toggled.connect(self._on_norm_toggled)
        dlay.addWidget(self.chk_norm)

        lw_row = QHBoxLayout()
        lw_row.addWidget(QLabel('曲线线宽'))
        self.cmb_lw = QComboBox()
        for w in ('1', '1.5', '2', '2.5', '3'):
            self.cmb_lw.addItem(w)
        self.cmb_lw.setCurrentText('1.5')
        self.cmb_lw.currentTextChanged.connect(self._apply_style)
        lw_row.addWidget(self.cmb_lw)
        dlay.addLayout(lw_row)

        disp_act = QWidgetAction(self.display_menu)
        disp_act.setDefaultWidget(disp_panel)
        self.display_menu.addAction(disp_act)
        self.btn_display.setMenu(self.display_menu)
        bar.addWidget(self.btn_display)

        self._add_vsep(bar)

        # 「+ 子图 / - 子图 / 退出全屏」已提升到 MultiPagePlot 共享页签栏，
        # 此处不再放置，避免工具栏过于拥挤导致右侧「清空」按钮被挤出窗口。

        bar.addStretch(1)

        self.lbl_info = QLabel('无曲线')
        self.lbl_info.setStyleSheet('color:%s;font-size:12px;' % pt['text_dim'])
        bar.addWidget(self.lbl_info)

        self.btn_png = QPushButton('导出图片')
        self.btn_png.setToolTip('将当前绘图导出为 PNG 图片')
        self.btn_png.setStyleSheet(tool_css)
        self.btn_png.clicked.connect(self.export_png)
        bar.addWidget(self.btn_png)

        self.btn_clear = QPushButton('清空')
        self.btn_clear.setStyleSheet(tool_css)
        self.btn_clear.clicked.connect(self.clear)
        bar.addWidget(self.btn_clear)

        lay.addLayout(bar)

        # ---- 光标实时读数栏 ----
        self.lbl_cursor = QLabel('滚轮=缩时间 · 右键拖=缩Y轴 · Shift+滚轮=缩Y轴 · 左键=拖动 · Shift+左键=框选 · 双击=复位')
        self.lbl_cursor.setStyleSheet(
            'color:%s; background:%s; border:1px solid %s;'
            'border-radius:4px; padding:3px 8px; font-family:Consolas,monospace;'
            'font-size:11px;' % (pt['cursor_fg'], pt['cursor_bg'], pt['border'])
        )
        lay.addWidget(self.lbl_cursor)

        # ---- A/B 双游标读数条 ----
        self.lbl_ab = QLabel('')
        self.lbl_ab.setStyleSheet(
            'color:%s; background:%s; border:1px solid %s;'
            'border-radius:4px; padding:3px 10px; font-family:Consolas,monospace; font-size:11px;'
            % (pt['ab_fg'], pt['ab_bg'], pt['ab_border'])
        )
        self.lbl_ab.setVisible(False)
        lay.addWidget(self.lbl_ab)

        # ---- 绘图区（支持上下堆叠多个共享 X 轴的子图）----
        # 统计表已抽到顶层「曲线统计」tab（StatsPanel），不再内嵌在绘图页下方。
        # 这些属性由 StatsPanel.attach_page() 注入共享控件引用，计算逻辑仍在本页。
        self._main_split = QSplitter(Qt.Vertical)
        split = self._main_split
        self.plot_split = QSplitter(Qt.Vertical)
        split.addWidget(self.plot_split)

        slot0 = _PlotSlot(self, 0)
        slot0.plot.plotItem.vb.sigXRangeChanged.connect(
            lambda _vb, r, s=slot0: self._on_slot_x_changed(s, r))
        self._slots.append(slot0)
        self.plot_split.addWidget(slot0.frame)
        self.plot = slot0.plot
        self.legend = slot0.legend
        self.vline = slot0.vline
        self._update_slot_styles()

        # 由顶层 StatsPanel 注入：tbl / chk_stats_win / lbl_stats_win
        self.tbl = None
        self.chk_stats_win = None
        self.lbl_stats_win = None
        lay.addWidget(split, 1)

    def _slot_for_event_obj(self, obj):
        for i, sl in enumerate(self._slots):
            if obj is sl.plot or obj is sl.plot.viewport():
                return i, sl
        return -1, None

    def eventFilter(self, obj, event):
        et = event.type()
        idx, sl = self._slot_for_event_obj(obj)
        if sl is None:
            return super().eventFilter(obj, event)
        if et == QEvent.Resize and obj is sl.plot:
            sl.layout_overlays()
        if et == QEvent.Leave:
            for s in self._slots:
                s.hide_guide()
            if self._rdrag is not None:
                self._rdrag = None
            if self._shift_rect_active:
                self._shift_rect_active = False
                if self.btn_pan_mode.isChecked():
                    for s in self._slots:
                        s.plot.plotItem.vb.setMouseMode(pg.ViewBox.PanMode)
        elif et == QEvent.FocusOut:
            self._rdrag = None
        elif et == QEvent.MouseButtonPress:
            self._set_active_slot(idx)
            if event.button() == Qt.RightButton and obj is sl.plot.viewport() and self.curves:
                self._start_right_drag(sl, event)
                return True
            if event.button() == Qt.LeftButton and obj is sl.plot.viewport():
                pos = sl.plot.mapToScene(event.position().toPoint())
                vb = sl.plot.plotItem.vb
                for ln in sl.ab_lines.values():
                    if ln.isVisible():
                        sc_x = vb.mapViewToScene(QPointF(float(ln.value()), 0.0)).x()
                        if abs(sc_x - pos.x()) <= 10.0:
                            # 命中 A/B 游标线时放行给 pyqtgraph 直接拖动
                            return super().eventFilter(obj, event)
            if (self._ab_mode and event.button() == Qt.LeftButton
                    and not (event.modifiers() & Qt.ShiftModifier)
                    and self.curves and obj is sl.plot.viewport()):
                pos = sl.plot.mapToScene(event.position().toPoint())
                mp = sl.plot.plotItem.vb.mapSceneToView(pos)
                if self._cursor_a is None or (self._cursor_a is not None and self._cursor_b is not None):
                    self.set_ab_cursor('A', float(mp.x()))
                else:
                    self.set_ab_cursor('B', float(mp.x()))
                return True
            if (event.button() == Qt.LeftButton
                    and (event.modifiers() & Qt.ShiftModifier)
                    and self.btn_pan_mode.isChecked()):
                self._shift_rect_active = True
                for s in self._slots:
                    s.plot.plotItem.vb.setMouseMode(pg.ViewBox.RectMode)
        elif et == QEvent.MouseMove:
            if self._rdrag is not None and obj is self._rdrag['slot'].plot.viewport():
                self._move_right_drag(event)
                return True
        elif et == QEvent.MouseButtonRelease:
            if event.button() == Qt.RightButton and self._rdrag is not None:
                self._end_right_drag(event)
                return True
            if self._shift_rect_active:
                self._shift_rect_active = False
                if self.btn_pan_mode.isChecked():
                    for s in self._slots:
                        s.plot.plotItem.vb.setMouseMode(pg.ViewBox.PanMode)
        elif et == QEvent.ContextMenu:
            if self._rdrag_suppress_ctx:
                self._rdrag_suppress_ctx = False
                event.accept()
                return True
            if obj is sl.plot.viewport():
                menu = QMenu(self)
                has_curves = bool(self.curves)
                hover_t = self._last_hover_t

                act_rect = QAction('框选放大', menu)
                act_rect.setCheckable(True)
                act_rect.setChecked(self.btn_zoom_mode.isChecked())
                act_rect.triggered.connect(lambda: self.set_mouse_mode('rect'))
                menu.addAction(act_rect)

                act_pan = QAction('平移拖拽', menu)
                act_pan.setCheckable(True)
                act_pan.setChecked(self.btn_pan_mode.isChecked())
                act_pan.triggered.connect(lambda: self.set_mouse_mode('pan'))
                menu.addAction(act_pan)

                act_rst = QAction('复位视图', menu)
                act_rst.setEnabled(has_curves)
                act_rst.triggered.connect(self.reset_view)
                menu.addAction(act_rst)

                act_autoy = QAction('自适应 Y 轴', menu)
                act_autoy.setEnabled(has_curves)
                act_autoy.triggered.connect(self._auto_range_y_visible)
                menu.addAction(act_autoy)

                menu.addSeparator()

                act_ab = QAction('双游标测差', menu)
                act_ab.setCheckable(True)
                act_ab.setChecked(self._ab_mode)
                act_ab.triggered.connect(self.btn_ab_mode.toggle)
                menu.addAction(act_ab)

                act_a = QAction('设为光标 A', menu)
                act_a.setEnabled(hover_t is not None and has_curves)
                act_a.triggered.connect(lambda _=False, t=hover_t: self.set_ab_cursor('A', t))
                menu.addAction(act_a)

                act_b = QAction('设为光标 B', menu)
                act_b.setEnabled(hover_t is not None and has_curves)
                act_b.triggered.connect(lambda _=False, t=hover_t: self.set_ab_cursor('B', t))
                menu.addAction(act_b)

                act_clr_ab = QAction('清除 A/B 双游标', menu)
                act_clr_ab.setEnabled(self._cursor_a is not None or self._cursor_b is not None)
                act_clr_ab.triggered.connect(self.clear_ab_cursors)
                menu.addAction(act_clr_ab)

                menu.addSeparator()

                act_png = QAction('导出 PNG', menu)
                act_png.setEnabled(has_curves)
                act_png.triggered.connect(self.export_png)
                menu.addAction(act_png)

                act_clr = QAction('清空当前页曲线', menu)
                act_clr.setEnabled(has_curves)
                act_clr.triggered.connect(self.clear)
                menu.addAction(act_clr)

                vb_menu = sl.plot.plotItem.vb.getMenu(None)
                if vb_menu is not None:
                    vb_menu.setTitle('更多坐标轴选项')
                    menu.addMenu(vb_menu)
                menu.popup(event.globalPos())
                event.accept()
                return True
        elif et == QEvent.MouseButtonDblClick:
            if event.button() == Qt.LeftButton:
                # 双击画布：多子图时切换该子图全屏；单子图时复位视图
                if len(self._slots) > 1:
                    self._set_active_slot(idx)
                    self.toggle_sub_focus(idx)
                else:
                    self.reset_view()
                return True
        elif et == QEvent.Wheel and obj is sl.plot.viewport():
            if self._handle_slot_wheel(sl, event):
                return True
        return super().eventFilter(obj, event)

    def _start_right_drag(self, slot, event):
        pos = slot.plot.mapToScene(event.position().toPoint())
        main_vb = slot.plot.plotItem.vb
        vbs = [main_vb] + [ax_vb[1] for ax_vb in slot.extra_axes.values()]
        items = []
        for vb in vbs:
            ymin, ymax = vb.viewRange()[1]
            mp = vb.mapSceneToView(pos)
            items.append((vb, float(ymin), float(ymax), float(mp.y())))
        self._rdrag = {
            'slot': slot,
            'start_pos': event.position().toPoint(),
            'moved': False,
            'items': items,
        }
        event.accept()

    def _move_right_drag(self, event):
        rd = self._rdrag
        if not rd:
            return
        if not (event.buttons() & Qt.RightButton):
            self._rdrag = None
            return
        pt = event.position().toPoint()
        dy = pt.y() - rd['start_pos'].y()
        dx = pt.x() - rd['start_pos'].x()
        if not rd['moved'] and (abs(dx) + abs(dy)) < 6:
            return
        rd['moved'] = True
        if self.chk_auto.isChecked():
            self.chk_auto.setChecked(False)
        factor = math.exp(dy * 0.008)
        self._auto_y_lock = True
        try:
            slot = rd['slot']
            is_multi = bool(slot.extra_axes)
            vb_to_ax = {slot.plot.plotItem.vb: slot.plot.getAxis('left')}
            for _yi, (ax_item, evb, _fn) in slot.extra_axes.items():
                vb_to_ax[evb] = ax_item
            for vb, y0, y1, anchor in rd['items']:
                ny0 = anchor - (anchor - y0) * factor
                ny1 = anchor + (y1 - anchor) * factor
                if ny1 - ny0 > 1e-9:
                    vb.setYRange(ny0, ny1, padding=0)
                    if is_multi and vb in vb_to_ax:
                        step = (ny1 - ny0) / _ALIGNED_GRID_DIVS
                        ticks = [
                            (_clean_axis_float(ny0 + i * step),
                             _format_axis_tick(ny0 + i * step, step))
                            for i in range(_ALIGNED_GRID_DIVS + 1)
                        ]
                        vb_to_ax[vb].setTicks([ticks, []])
        finally:
            self._auto_y_lock = False
        event.accept()

    def _end_right_drag(self, event):
        rd = self._rdrag
        self._rdrag = None
        if rd and rd['moved']:
            self._rdrag_suppress_ctx = True
        elif rd:
            self._rdrag_suppress_ctx = False
        event.accept()

    def _handle_slot_wheel(self, slot, event):
        if not self.curves:
            return False
        delta = event.angleDelta().y()
        if delta == 0:
            return False
        dy = max(-240, min(240, -delta))
        factor = pow(1.0022, dy)
        pos = slot.plot.mapToScene(event.position().toPoint())
        if not slot.plot.sceneBoundingRect().contains(pos):
            return False
        vb = slot.plot.plotItem.vb
        mp = vb.mapSceneToView(pos)
        mods = event.modifiers()
        only_y = bool(mods & Qt.ShiftModifier) and not (mods & Qt.ControlModifier)
        both_xy = bool(mods & Qt.ControlModifier)

        if not only_y:
            xmin, xmax = vb.viewRange()[0]
            nx0 = mp.x() - (mp.x() - xmin) * factor
            nx1 = mp.x() + (xmax - mp.x()) * factor
            if nx1 - nx0 > 1e-6:
                vb.setXRange(nx0, nx1, padding=0)

        if only_y or both_xy:
            vbs = [vb] + [ax_vb[1] for ax_vb in slot.extra_axes.values()]
            scaled_any = False
            is_multi = bool(slot.extra_axes)
            vb_to_ax = {vb: slot.plot.getAxis('left')}
            for _yi, (ax_item, evb, _fn) in slot.extra_axes.items():
                vb_to_ax[evb] = ax_item
            for target_vb in vbs:
                y_mp = target_vb.mapSceneToView(pos)
                ymin, ymax = target_vb.viewRange()[1]
                ny0 = y_mp.y() - (y_mp.y() - ymin) * factor
                ny1 = y_mp.y() + (ymax - y_mp.y()) * factor
                if ny1 - ny0 > 1e-9:
                    if not scaled_any:
                        if self.chk_auto.isChecked():
                            self.chk_auto.setChecked(False)
                        self._auto_y_lock = True
                        scaled_any = True
                    target_vb.setYRange(ny0, ny1, padding=0)
                    if is_multi and target_vb in vb_to_ax:
                        step = (ny1 - ny0) / _ALIGNED_GRID_DIVS
                        ticks = [
                            (_clean_axis_float(ny0 + i * step),
                             _format_axis_tick(ny0 + i * step, step))
                            for i in range(_ALIGNED_GRID_DIVS + 1)
                        ]
                        vb_to_ax[target_vb].setTicks([ticks, []])
            if scaled_any:
                self._auto_y_lock = False
        event.accept()
        return True

    def _trig_half_win(self):
        v = self.cmb_trig_span.currentData() if hasattr(self, 'cmb_trig_span') else 10.0
        return float(v) if v else 10.0

    def set_theme(self, theme):
        self._theme = 'light' if theme == 'light' else 'dark'
        tool_css = _tool_btn_css(self._theme)
        for b in (self.btn_new_page, self.btn_add_sub, self.btn_del_sub,
                  self.btn_exit_focus, self.btn_tpl):
            b.setStyleSheet(tool_css)
        if getattr(self, 'stats_panel', None) is not None:
            self.stats_panel.set_theme(self._theme)
        for p in self.pages:
            p.set_theme(self._theme)
        self._rebuild_tabs()

    def set_trigger_time(self, t):
        self._trigger_t = float(t) if t is not None and np.isfinite(t) else None
        self.btn_trigger.setEnabled(self._trigger_t is not None)
        self._sync_trigger_lines()

    def _sync_trigger_lines(self, *_args):
        on = (
            self._trigger_t is not None
            and getattr(self, 'chk_trigger', None) is not None
            and self.chk_trigger.isChecked()
        )
        for sl in self._slots:
            if on:
                sl.trig_line.setPos(self._trigger_t)
                sl.trig_line.setVisible(True)
            else:
                sl.trig_line.setVisible(False)

    def set_event_marker(self, t, label=''):
        self._event_t = float(t) if t is not None and np.isfinite(t) else None
        self._event_label = str(label or '').strip()
        self._sync_event_lines()

    def clear_event_marker(self):
        self._event_t = None
        self._event_label = ''
        self._sync_event_lines()

    def _sync_event_lines(self):
        txt = self._event_label or '事件'
        for sl in self._slots:
            if self._event_t is not None:
                sl.event_line.setPos(self._event_t)
                lbl = getattr(sl.event_line, 'label', None)
                if lbl is not None and hasattr(lbl, 'setFormat'):
                    lbl.setFormat(txt.replace('{', '{{').replace('}', '}}'))
                sl.event_line.setVisible(True)
            else:
                sl.event_line.setVisible(False)

    def zoom_to_trigger(self, half_win=10.0):
        if self._trigger_t is None or not self.curves:
            return
        vb = self.plot.plotItem.vb
        vb.setXRange(self._trigger_t - half_win, self._trigger_t + half_win, padding=0)

    def _on_ab_mode_toggled(self, on):
        self._ab_mode = bool(on)
        if self._ab_mode and self.curves and self._cursor_a is None and self._cursor_b is None:
            xmin, xmax = self._slots[0].plot.plotItem.vb.viewRange()[0]
            span = xmax - xmin
            if span > 0:
                self.set_ab_cursor('A', xmin + span * 0.35)
                self.set_ab_cursor('B', xmin + span * 0.65)

    def _on_ab_line_moved(self, which, t_val):
        if self._ab_sync_lock or not np.isfinite(t_val):
            return
        self.set_ab_cursor(which, float(t_val))

    def set_ab_cursor(self, which, t_val):
        if t_val is None or not np.isfinite(t_val):
            return
        if which == 'A':
            self._cursor_a = float(t_val)
        else:
            self._cursor_b = float(t_val)
        self._ab_sync_lock = True
        try:
            for sl in self._slots:
                if self._cursor_a is not None:
                    sl.ab_lines['A'].setPos(self._cursor_a)
                    sl.ab_lines['A'].setVisible(True)
                if self._cursor_b is not None:
                    sl.ab_lines['B'].setPos(self._cursor_b)
                    sl.ab_lines['B'].setVisible(True)
        finally:
            self._ab_sync_lock = False
        self._update_ab_label()

    def clear_ab_cursors(self):
        self._cursor_a = None
        self._cursor_b = None
        self._ab_mode = False
        if hasattr(self, 'btn_ab_mode'):
            self.btn_ab_mode.setChecked(False)
        for sl in self._slots:
            for ln in sl.ab_lines.values():
                ln.setVisible(False)
        self._update_ab_label()

    def _update_ab_label(self):
        self._update_stats_dynamic()
        has_any = self._cursor_a is not None or self._cursor_b is not None
        if hasattr(self, 'btn_clear_ab'):
            self.btn_clear_ab.setVisible(has_any)
        if not has_any or not self.curves:
            self.lbl_ab.setVisible(False)
            self.lbl_ab.setText('')
            return
        parts = []
        if self._cursor_a is not None:
            parts.append('A: %.4fs' % self._cursor_a)
        if self._cursor_b is not None:
            parts.append('B: %.4fs' % self._cursor_b)
        if self._cursor_a is not None and self._cursor_b is not None:
            dt = self._cursor_b - self._cursor_a
            parts.append('Δt = %.4fs (%.1f ms)' % (dt, dt * 1000.0))
        for _cv, meta, _c, t, v in self.curves[:5]:
            if meta.get('hidden') or not len(t) or not len(v):
                continue
            va = self._sample_at(t, v, self._cursor_a) if self._cursor_a is not None else None
            vb_v = self._sample_at(t, v, self._cursor_b) if self._cursor_b is not None else None
            nm = meta.get('label', meta.get('key', '?'))
            if meta.get('axis'):
                nm = '%s%s' % (axis_tag(meta['axis']), nm)
            unit = meta.get('unit', '')
            if va is not None and vb_v is not None:
                dy = vb_v - va
                parts.append('%s Δy=%+.4g%s' % (nm, dy, (' ' + unit) if unit else ''))
            elif va is not None:
                parts.append('%s=%.4g' % (nm, va))
            elif vb_v is not None:
                parts.append('%s=%.4g' % (nm, vb_v))
        self.lbl_ab.setText('  |  '.join(parts))
        self.lbl_ab.setVisible(True)

    @staticmethod
    def _sample_at(t, v, target_t):
        idx = int(np.searchsorted(t, target_t))
        if idx >= len(t):
            idx = len(t) - 1
        elif idx > 0 and abs(target_t - t[idx - 1]) < abs(t[idx] - target_t):
            idx -= 1
        val = float(v[idx])
        return val if np.isfinite(val) else None

    @staticmethod
    def _add_vsep(layout):
        sep = QFrame()
        sep.setFrameShape(QFrame.VLine)
        sep.setFrameShadow(QFrame.Sunken)
        layout.addWidget(sep)

    # ---------------- 子图管理 ----------------
    def _active_slot(self):
        if not self._slots:
            return None
        idx = min(max(self._active_slot_idx, 0), len(self._slots) - 1)
        self._active_slot_idx = idx
        return self._slots[idx]

    def _set_active_slot(self, idx):
        if not (0 <= idx < len(self._slots)) or idx == self._active_slot_idx:
            return
        self._active_slot_idx = idx
        self._update_slot_styles()
        self._update_focus_button()

    def _update_slot_styles(self):
        multi = len(self._slots) > 1
        for i, sl in enumerate(self._slots):
            sl.index = i
            sl.set_active_style(i == self._active_slot_idx, multi)
            is_last = (i == len(self._slots) - 1)
            sl.plot.showAxis('bottom', True)
            sl.plot.getAxis('bottom').setStyle(showValues=is_last)
            if is_last:
                sl.plot.setLabel('bottom', '时间', units='s')
            else:
                sl.plot.setLabel('bottom', '')
        if self._mp is not None:
            self._mp.btn_del_sub.setEnabled(multi)

    def add_subplot(self):
        idx = len(self._slots)
        sl = _PlotSlot(self, idx)
        sl.plot.plotItem.vb.sigXRangeChanged.connect(
            lambda _vb, r, s=sl: self._on_slot_x_changed(s, r))
        is_rect = self.btn_zoom_mode.isChecked()
        sl.plot.plotItem.vb.setMouseMode(
            pg.ViewBox.RectMode if is_rect else pg.ViewBox.PanMode)
        pt = get_plot_theme(getattr(self, '_theme', 'dark'))
        grid_on = self.chk_grid.isChecked()
        sl.plot.showGrid(x=grid_on, y=grid_on, alpha=pt['grid_alpha'] if grid_on else 0.0)
        sl.plot.getAxis('right').setGrid(False)
        if sl.legend is not None:
            sl.legend.setVisible(self.chk_legend.isChecked())
        # 与主图保持当前 X 范围一致（同步X轴开启时沿用共享窗口）
        xmin, xmax = self._slots[0].plot.plotItem.vb.viewRange()[0]
        if self.chk_sync_x.isChecked() and self._shared_x:
            xmin, xmax = self._shared_x
        sl.plot.plotItem.vb.setXRange(xmin, xmax, padding=0)
        self._slots.append(sl)
        self.plot_split.addWidget(sl.frame)
        self._active_slot_idx = idx
        if self._focus_idx is not None:
            sl.frame.setVisible(False)
        self._update_slot_styles()
        self._sync_trigger_lines()
        self._sync_event_lines()
        if self._cursor_a is not None:
            sl.ab_lines['A'].setPos(self._cursor_a)
            sl.ab_lines['A'].setVisible(True)
        if self._cursor_b is not None:
            sl.ab_lines['B'].setPos(self._cursor_b)
            sl.ab_lines['B'].setVisible(True)
        return sl

    def remove_active_subplot(self):
        if len(self._slots) <= 1:
            return
        idx = self._active_slot_idx
        if idx == 0:
            # 保持 slot[0] 为主图，若删首图则把内容保留并删最后一个空/对应槽
            pass
        if idx == 0:
            # 将 slot1 的曲线迁入 slot0，再移除 slot1，确保 self.plot / sigXRangeChanged 不断开
            s0, s1 = self._slots[0], self._slots[1]
            moved = [(m, c, t, v) for _cv, m, c, t, v in s1.curves]
            s0.clear(self.chk_legend.isChecked(), show_grid=self.chk_grid.isChecked())
            self.legend = s0.legend
            self.vline = s0.vline
            lw = float(self.cmb_lw.currentText())
            pts = self.chk_pts.isChecked()
            my = self.chk_multi_y.isChecked()
            norm = self.chk_norm.isChecked()
            for m, c, t, v in moved:
                s0.add_curve(m, t, v, c, lw, pts, my, normalize=norm)
            if self._cursor_a is not None:
                s0.ab_lines['A'].setPos(self._cursor_a)
                s0.ab_lines['A'].setVisible(True)
            if self._cursor_b is not None:
                s0.ab_lines['B'].setPos(self._cursor_b)
                s0.ab_lines['B'].setVisible(True)
            rm = self._slots.pop(1)
        else:
            rm = self._slots.pop(idx)
            self._active_slot_idx = max(0, idx - 1)
        rm.clear(False)
        rm.frame.hide()
        rm.frame.setParent(None)
        rm.frame.deleteLater()
        if self._focus_idx is not None:
            if len(self._slots) <= 1:
                self._focus_idx = None
                for s in self._slots:
                    s.frame.setVisible(True)
            else:
                self._focus_idx = min(self._focus_idx, len(self._slots) - 1)
                for i, s in enumerate(self._slots):
                    s.frame.setVisible(i == self._focus_idx)
            self._update_focus_button()
        self._sync_curves()
        self._update_slot_styles()
        self._sync_trigger_lines()
        self._sync_event_lines()
        self._refresh_stats()
        self._update_info_label()
        self._update_ab_label()
        self.curvesChanged.emit()

    def _sync_curves(self):
        out = []
        for sl in self._slots:
            out.extend(sl.curves)
        self.curves = out

    def _update_info_label(self):
        n = len(self.curves)
        if not n:
            self.lbl_info.setText('无曲线')
            return
        xmin, xmax = self._slots[0].plot.plotItem.vb.viewRange()[0]
        span = max(0.0, float(xmax - xmin))
        sp_txt = '%.1fs' % span if span >= 100 else ('%.2fs' % span if span >= 10 else '%.3fs' % span)
        self.lbl_info.setText('%d 条曲线 · 窗宽 %s' % (n, sp_txt))

    # ---------------- 工具栏交互 ----------------
    def set_mouse_mode(self, mode):
        is_rect = (mode != 'pan')
        for sl in self._slots:
            sl.plot.plotItem.vb.setMouseMode(
                pg.ViewBox.RectMode if is_rect else pg.ViewBox.PanMode)
        self.btn_zoom_mode.setChecked(is_rect)
        self.btn_pan_mode.setChecked(not is_rect)

    def zoom_step(self, factor):
        if not self.curves:
            return
        vb = self.plot.plotItem.vb
        xmin, xmax = vb.viewRange()[0]
        center = (xmin + xmax) * 0.5
        half = (xmax - xmin) * 0.5 * factor
        if half <= 1e-9:
            return
        vb.setXRange(center - half, center + half, padding=0)

    def _on_multi_y_toggled(self, on):
        if on and self.chk_norm.isChecked():
            self.chk_norm.setChecked(False)
        lw = float(self.cmb_lw.currentText())
        pts = self.chk_pts.isChecked()
        norm = self.chk_norm.isChecked()
        for sl in self._slots:
            sl.rebuild(lw, pts, on, normalize=norm)
        self._sync_curves()
        if self.chk_auto.isChecked():
            self._auto_range_y_visible()

    def _on_norm_toggled(self, on):
        if on and self.chk_multi_y.isChecked():
            self.chk_multi_y.setChecked(False)
        lw = float(self.cmb_lw.currentText())
        pts = self.chk_pts.isChecked()
        my = self.chk_multi_y.isChecked()
        for sl in self._slots:
            sl.rebuild(lw, pts, my, normalize=on)
        self._sync_curves()
        self._auto_range_y_visible()

    def _toggle_stats_panel(self):
        """兼容旧调用：统计面板现已移至顶层 tab，此处仅切换统计表可见性。"""
        self._stats_collapsed = not self._stats_collapsed
        if self.tbl is not None:
            self.tbl.setVisible(not self._stats_collapsed)

    def _on_stats_win_toggled(self, on):
        self._stats_window_only = bool(on)
        self._refresh_stats()

    def _on_crosshair_toggled(self, on):
        if not on:
            for sl in self._slots:
                sl.vline.setVisible(False)

    def _on_probe_toggled(self, on):
        if not on:
            for sl in self._slots:
                sl.hover_dots.setVisible(False)
                sl.tooltip_lbl.hide()

    def _on_grid_toggled(self, on):
        pt = get_plot_theme(getattr(self, '_theme', 'dark'))
        for sl in self._slots:
            sl.plot.showGrid(x=on, y=on, alpha=pt['grid_alpha'] if on else 0.0)
            sl.plot.getAxis('right').setGrid(False)

    def _on_legend_toggled(self, on):
        for sl in self._slots:
            if sl.legend is not None:
                sl.legend.setVisible(on)

    def export_png(self, path=None):
        if not self.curves:
            return
        if not path:
            path, _ = QFileDialog.getSaveFileName(
                self, '导出绘图为 PNG', '%s.png' % self.title, 'PNG 图片 (*.png)')
        if not path:
            return
        self.plot_split.grab().save(path, 'PNG')

    # ---------------- 缩放历史 ----------------
    def _hist_reset(self):
        self._hist = []
        self._hist_idx = -1
        self._update_hist_buttons()

    def _hist_push(self, xmin, xmax):
        if self._hist_lock or not self.curves:
            return
        if self._hist_idx >= 0:
            c0, c1 = self._hist[self._hist_idx]
            if abs(c0 - xmin) < 1e-9 and abs(c1 - xmax) < 1e-9:
                return
        self._hist = self._hist[:self._hist_idx + 1]
        self._hist.append((float(xmin), float(xmax)))
        if len(self._hist) > 50:
            self._hist = self._hist[-50:]
        self._hist_idx = len(self._hist) - 1
        self._update_hist_buttons()

    def _update_hist_buttons(self):
        self.btn_back.setEnabled(self._hist_idx > 0)
        self.btn_fwd.setEnabled(0 <= self._hist_idx < len(self._hist) - 1)

    def goto_history(self, idx):
        if not (0 <= idx < len(self._hist)):
            return
        self._hist_idx = idx
        xmin, xmax = self._hist[idx]
        self._hist_lock = True
        try:
            self.plot.plotItem.vb.setXRange(xmin, xmax, padding=0)
        finally:
            self._hist_lock = False
        self._update_hist_buttons()

    def _on_slot_x_changed(self, src_slot, rng):
        if self._x_sync_lock or not self.curves:
            return
        xmin, xmax = float(rng[0]), float(rng[1])
        self._x_sync_lock = True
        try:
            for sl in self._slots:
                if sl is not src_slot:
                    sl.plot.plotItem.vb.setXRange(xmin, xmax, padding=0)
        finally:
            self._x_sync_lock = False
        self._hist_push(xmin, xmax)
        if getattr(self, 'chk_sync_x', None) is not None and self.chk_sync_x.isChecked():
            self._shared_x = (xmin, xmax)
        self._update_info_label()
        if self.chk_auto.isChecked() and not self._auto_y_lock:
            self._auto_range_y_visible()
        if self._stats_window_only:
            self._refresh_stats()

    def _on_x_range_changed(self, _vb, rng):
        self._on_slot_x_changed(self._slots[0], rng)

    def _on_sync_x_toggled(self, on):
        """同步X轴：开启时记录当前窗口，切换/新建子图时沿用。"""
        if on:
            self._shared_x = tuple(self._slots[0].plot.plotItem.vb.viewRange()[0])
        else:
            self._shared_x = None

    def _apply_shared_x(self, slot):
        """把共享 X 窗口应用到新子图（同步X轴开启时）。"""
        if not (getattr(self, 'chk_sync_x', None) and self.chk_sync_x.isChecked()):
            return
        xr = self._shared_x
        if not xr:
            xr = tuple(self._slots[0].plot.plotItem.vb.viewRange()[0])
        self._x_sync_lock = True
        try:
            slot.plot.plotItem.vb.setXRange(float(xr[0]), float(xr[1]), padding=0)
        finally:
            self._x_sync_lock = False

    # ---------------- 子图全屏 ----------------
    def toggle_sub_focus(self, idx=None):
        """双击画布 / 按钮：只显示一个子图（全屏），再次调用恢复全部。"""
        if idx is None:
            idx = self._active_slot_idx
        if self._focus_idx is not None:
            self._focus_idx = None
            for sl in self._slots:
                sl.frame.setVisible(True)
        else:
            if len(self._slots) <= 1:
                return
            self._focus_idx = max(0, min(idx, len(self._slots) - 1))
            for i, sl in enumerate(self._slots):
                sl.frame.setVisible(i == self._focus_idx)
        self._update_focus_button()

    def _update_focus_button(self):
        btn = getattr(self._mp, 'btn_exit_focus', None)
        if btn is None:
            return
        on = self._focus_idx is not None
        btn.setVisible(on)
        if on:
            btn.setText('退出全屏 (子图%d)' % (self._focus_idx + 1))

    # ---------------- 曲线管理 ----------------
    def add_curve(self, series_meta, t, v, axis=None):
        """
        series_meta: dict(label, unit, key, axis)
        返回曲线项
        """
        color = CURVE_COLORS[self._color_idx % len(CURVE_COLORS)]
        self._color_idx += 1

        meta = dict(series_meta)
        meta['axis'] = series_meta.get('axis', axis)
        lw = float(self.cmb_lw.currentText())
        pts = self.chk_pts.isChecked()
        my = self.chk_multi_y.isChecked()
        norm = self.chk_norm.isChecked()

        sl = self._active_slot()
        curve = sl.add_curve(meta, t, v, color, lw, pts, my, normalize=norm)
        self._sync_curves()
        self._refresh_legend_names()
        self._refresh_stats()
        self._update_info_label()
        self._sync_trigger_lines()
        self._sync_event_lines()
        if self.chk_auto.isChecked():
            self._auto_range_y()
        self.curvesChanged.emit()
        return curve

    def remove_curve(self, idx):
        if not (0 <= idx < len(self.curves)):
            return
        rem = idx
        for sl in self._slots:
            if rem < len(sl.curves):
                sl.remove_curve_obj(rem)
                if self.chk_multi_y.isChecked() or self.chk_norm.isChecked() or sl.extra_axes:
                    sl.rebuild(float(self.cmb_lw.currentText()),
                               self.chk_pts.isChecked(),
                               self.chk_multi_y.isChecked(),
                               normalize=self.chk_norm.isChecked())
                break
            rem -= len(sl.curves)
        self._sync_curves()
        self._refresh_stats()
        self._update_info_label()
        self._update_ab_label()
        if self.chk_auto.isChecked():
            self._auto_range_y_visible()
        self.curvesChanged.emit()

    def _toggle_curve_hidden(self, flat_idx):
        rem = flat_idx
        for sl in self._slots:
            if rem < len(sl.curves):
                curve, meta, _c, _t, _v = sl.curves[rem]
                hid = not bool(meta.get('hidden'))
                meta['hidden'] = hid
                curve.setVisible(not hid)
                break
            rem -= len(sl.curves)
        self._refresh_stats()
        self._update_ab_label()
        if self.chk_auto.isChecked():
            self._auto_range_y_visible()

    def _move_curve_next_sub(self, flat_idx):
        if len(self._slots) <= 1:
            return
        rem = flat_idx
        src_idx = -1
        item = None
        for i, sl in enumerate(self._slots):
            if rem < len(sl.curves):
                src_idx = i
                _, meta, color, t, v = sl.curves[rem]
                sl.remove_curve_obj(rem)
                if self.chk_multi_y.isChecked() or self.chk_norm.isChecked() or sl.extra_axes:
                    sl.rebuild(float(self.cmb_lw.currentText()),
                               self.chk_pts.isChecked(),
                               self.chk_multi_y.isChecked(),
                               normalize=self.chk_norm.isChecked())
                item = (meta, color, t, v)
                break
            rem -= len(sl.curves)
        if item is None:
            return
        dst_sl = self._slots[(src_idx + 1) % len(self._slots)]
        meta, color, t, v = item
        dst_sl.add_curve(
            meta, t, v, color, float(self.cmb_lw.currentText()),
            self.chk_pts.isChecked(), self.chk_multi_y.isChecked(),
            normalize=self.chk_norm.isChecked())
        self._sync_curves()
        self._refresh_stats()
        self._update_info_label()
        self._update_ab_label()
        if self.chk_auto.isChecked():
            self._auto_range_y_visible()
        self.curvesChanged.emit()

    def _set_curve_y_axis(self, flat_idx, y_axis):
        rem = flat_idx
        for sl in self._slots:
            if rem < len(sl.curves):
                sl.curves[rem][1]['y_axis'] = y_axis
                sl.rebuild(float(self.cmb_lw.currentText()),
                           self.chk_pts.isChecked(),
                           self.chk_multi_y.isChecked() or y_axis > 1,
                           normalize=self.chk_norm.isChecked())
                break
            rem -= len(sl.curves)
        self._sync_curves()
        self._refresh_stats()
        self._auto_range_y_visible()

    def _on_table_context_menu(self, pos):
        row = self.tbl.rowAt(pos.y())
        if row < 0 or row >= len(self.curves):
            return
        menu = QMenu(self)
        _cv, meta, _c, _t, _v = self.curves[row]
        act_vis = QAction('显示该曲线' if meta.get('hidden') else '临时隐藏该曲线', menu)
        act_vis.triggered.connect(lambda: self._toggle_curve_hidden(row))
        menu.addAction(act_vis)
        if len(self._slots) > 1:
            act_mv = QAction('移到下一个子图', menu)
            act_mv.triggered.connect(lambda: self._move_curve_next_sub(row))
            menu.addAction(act_mv)
        menu.addSeparator()
        for yi in (1, 2, 3, 4):
            act_y = QAction('指定到 Y%d 轴' % yi, menu)
            act_y.triggered.connect(lambda _=False, r=row, y=yi: self._set_curve_y_axis(r, y))
            menu.addAction(act_y)
        menu.addSeparator()
        act_del = QAction('移除该曲线', menu)
        act_del.triggered.connect(lambda: self.remove_curve(row))
        menu.addAction(act_del)
        menu.exec(self.tbl.viewport().mapToGlobal(pos))

    def _on_auto_y_changed(self, on):
        """切换「自动Y轴」：开启时立即按当前可见数据缩放一次"""
        if on:
            self._auto_range_y_visible()

    def _auto_range_y(self):
        """把所有子图各 Y 轴缩放到全量有效数值范围（留 5% 余量）。"""
        self._auto_y_lock = True
        try:
            my = self.chk_multi_y.isChecked()
            norm = self.chk_norm.isChecked()
            for sl in self._slots:
                sl.auto_range_y(visible_only=False, multi_y=my, normalize=norm)
        finally:
            self._auto_y_lock = False

    def _auto_range_y_visible(self):
        """按当前可见 X 轴范围自适应各子图 Y 轴（留 5% 余量）。"""
        if not self.curves:
            return
        self._auto_y_lock = True
        try:
            my = self.chk_multi_y.isChecked()
            norm = self.chk_norm.isChecked()
            for sl in self._slots:
                sl.auto_range_y(visible_only=True, multi_y=my, normalize=norm)
        finally:
            self._auto_y_lock = False

    def _refresh_legend_names(self):
        """图例项名称在 add_curve 时已带轴标签，此处无需二次改名。"""
        return

    def _apply_style(self):
        w = float(self.cmb_lw.currentText())
        show_pts = self.chk_pts.isChecked()
        for sl in self._slots:
            sl.apply_style(w, show_pts)

    # 统计表列索引（与 Web 版 statsTable 一致）
    STAT_COLS = ['信号', '单位', 'Y轴', '实时值', '游标A', '游标B', 'ΔX', 'ΔY',
                 'ΔY/ΔX', '均值', '最大', '最小', '标准差', 'RMS', '点数', '操作']
    COL_LIVE, COL_A, COL_B, COL_DX, COL_DY, COL_SLOPE = 3, 4, 5, 6, 7, 8
    COL_OPS = 15

    def _clear_stats_widgets(self):
        if self.tbl is None:
            return
        for r in range(self.tbl.rowCount()):
            w = self.tbl.cellWidget(r, self.COL_OPS)
            self.tbl.removeCellWidget(r, self.COL_OPS)
            if w is not None:
                w.hide()
                w.setParent(None)
                w.deleteLater()

    def _refresh_stats(self):
        if self.tbl is None:          # 顶层统计面板尚未注入
            return
        self._clear_stats_widgets()
        self.tbl.clearContents()
        self.tbl.setRowCount(len(self.curves))
        self._stats_rows = []
        multi_sub = len(self._slots) > 1
        win_only = bool(self._stats_window_only and self.curves)
        if win_only:
            xmin, xmax = self._slots[0].plot.plotItem.vb.viewRange()[0]
            if self.lbl_stats_win is not None:
                self.lbl_stats_win.setText('· 窗口 [%.2fs ~ %.2fs]' % (xmin, xmax))
        else:
            xmin, xmax = None, None
            if self.lbl_stats_win is not None:
                self.lbl_stats_win.setText('')

        has_a = self._cursor_a is not None
        has_b = self._cursor_b is not None
        d_x = (self._cursor_b - self._cursor_a) if (has_a and has_b) else None
        multi_y = self.chk_multi_y.isChecked()

        row = 0
        flat = 0
        for sl in self._slots:
            y_idx, _yl, _yc = sl._assign_y_indices(multi_y)
            for ci, (curve, meta, color, t, v) in enumerate(sl.curves):
                if win_only:
                    mask = (t >= xmin) & (t <= xmax) & np.isfinite(v)
                    vv = v[mask]
                else:
                    vv = v[np.isfinite(v)]
                label = meta.get('label', meta.get('key', '?'))
                ax = meta.get('axis')
                if ax:
                    label = '%s %s' % (axis_tag(ax), label)
                if multi_sub:
                    label = '[图%d] %s' % (sl.index + 1, label)
                if meta.get('hidden'):
                    label = '[隐藏] ' + label

                cur_yi = meta.get('y_axis') or (y_idx[ci] if ci < len(y_idx) else 1)
                cells = [label, meta.get('unit', ''), 'Y%d' % cur_yi]
                cells += ['—'] * 6          # 实时值 / A / B / ΔX / ΔY / ΔY÷ΔX
                if len(vv):
                    rms = float(np.sqrt(np.mean(np.square(vv.astype('float64')))))
                    cells += ['%.6g' % vv.mean(), '%.6g' % vv.max(),
                              '%.6g' % vv.min(), '%.6g' % vv.std(ddof=0),
                              '%.6g' % rms]
                else:
                    cells += ['', '', '', '', '']
                cells.append(str(len(vv)))
                cells.append('')            # 操作列用 cellWidget
                for c, txt in enumerate(cells):
                    item = QTableWidgetItem(txt)
                    item.setFlags(item.flags() & ~Qt.ItemIsEditable)
                    if c == 0:
                        item.setForeground(QColor('#55606b' if meta.get('hidden') else color))
                    if 3 <= c <= 14:
                        item.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
                    self.tbl.setItem(row, c, item)
                self.tbl.setCellWidget(
                    row, self.COL_OPS,
                    self._make_stat_ops(flat, bool(meta.get('hidden')), cur_yi, multi_sub))
                self._stats_rows.append((row, t, v))
                row += 1
                flat += 1

        self._update_stats_dynamic()
        self.statsChanged.emit()

    def _make_stat_ops(self, flat_idx, hidden, y_axis=1, multi_sub=False):
        """操作列：Y轴选择 / 显隐 / 跨子图移动 / 移除（与 Web 版一致）。"""
        pt = get_plot_theme(getattr(self, '_theme', 'dark'))
        w = QWidget()
        lay = QHBoxLayout(w)
        lay.setContentsMargins(2, 1, 2, 1)
        lay.setSpacing(3)

        cmb_y = QComboBox()
        cmb_y.setFixedSize(46, 19)
        cmb_y.setStyleSheet(
            'QComboBox{background:%s;border:1px solid %s;border-radius:3px;'
            'color:%s;font-size:10px;padding:0 3px;}'
            % (pt['panel_bg'], pt['border'], pt['ops_fg']))
        for yi in (1, 2, 3, 4):
            cmb_y.addItem('Y%d' % yi, yi)
        cmb_y.setCurrentIndex(max(0, min(3, int(y_axis or 1) - 1)))
        cmb_y.setToolTip('指定曲线绑定的 Y 轴')
        cmb_y.currentIndexChanged.connect(
            lambda iv, i=flat_idx, cb=cmb_y: self._set_curve_y_axis(i, cb.itemData(iv)))
        lay.addWidget(cmb_y)

        b_eye = QPushButton('隐' if hidden else '显')
        b_eye.setFixedSize(22, 19)
        b_eye.setToolTip('显示该曲线' if hidden else '临时隐藏该曲线')
        b_eye.setStyleSheet(
            'QPushButton{background:%s;border:1px solid %s;border-radius:3px;'
            'font-size:10px;color:%s;padding:0;}'
            'QPushButton:hover{border-color:%s;color:%s;}'
            % (pt['ops_bg'], pt['border'],
               pt['text_dim'] if hidden else pt['ops_eye_on'],
               pt['accent'], pt['text']))
        b_eye.clicked.connect(lambda _=False, i=flat_idx: self._toggle_curve_hidden(i))
        lay.addWidget(b_eye)

        if multi_sub:
            b_mv = QPushButton('↕')
            b_mv.setFixedSize(20, 19)
            b_mv.setToolTip('移到下一个子图')
            b_mv.setStyleSheet(
                'QPushButton{background:%s;border:1px solid %s;border-radius:3px;'
                'font-size:10px;color:%s;padding:0;}'
                'QPushButton:hover{border-color:%s;color:%s;}'
                % (pt['ops_bg'], pt['border'], pt['ops_fg'], pt['accent'], pt['text']))
            b_mv.clicked.connect(lambda _=False, i=flat_idx: self._move_curve_next_sub(i))
            lay.addWidget(b_mv)

        b_del = QPushButton('×')
        b_del.setFixedSize(20, 19)
        b_del.setToolTip('从当前子图移除该曲线')
        b_del.setStyleSheet(
            'QPushButton{background:transparent;border:1px solid %s;border-radius:3px;'
            'font-size:11px;color:%s;padding:0;}'
            'QPushButton:hover{background:#e5484d;border-color:#e5484d;color:#ffffff;}'
            % (pt['border'], pt['ops_fg']))
        b_del.clicked.connect(lambda _=False, i=flat_idx: self.remove_curve(i))
        lay.addWidget(b_del)
        return w

    def _update_stats_dynamic(self):
        """只刷新动态列：实时值 / 游标A / 游标B / ΔX / ΔY / ΔY÷ΔX。"""
        rows = getattr(self, '_stats_rows', None)
        if not rows or self.tbl is None:
            return
        has_a = self._cursor_a is not None
        has_b = self._cursor_b is not None
        d_x = (self._cursor_b - self._cursor_a) if (has_a and has_b) else None
        hover_t = self._last_hover_t
        for row, t, v in rows:
            def _put(col, txt):
                it = self.tbl.item(row, col)
                if it is None:
                    it = QTableWidgetItem()
                    it.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
                    self.tbl.setItem(row, col, it)
                it.setText(txt)

            live = self._sample_at(t, v, hover_t) if (hover_t is not None and len(t)) else None
            va = self._sample_at(t, v, self._cursor_a) if (has_a and len(t)) else None
            vb = self._sample_at(t, v, self._cursor_b) if (has_b and len(t)) else None
            d_y = (vb - va) if (va is not None and vb is not None) else None
            slope = (d_y / d_x) if (d_y is not None and d_x is not None
                                    and abs(d_x) > 1e-12) else None
            _put(self.COL_LIVE, '—' if live is None else '%.4f' % live)
            _put(self.COL_A, '—' if va is None else '%.4f' % va)
            _put(self.COL_B, '—' if vb is None else '%.4f' % vb)
            _put(self.COL_DX, '—' if d_x is None else '%.4f' % d_x)
            _put(self.COL_DY, '—' if d_y is None else ('%+.4f' % d_y))
            _put(self.COL_SLOPE, '—' if slope is None else '%.4f' % slope)

    def _on_slot_mouse_moved(self, slot, evt):
        pos = evt[0]
        if not slot.plot.sceneBoundingRect().contains(pos):
            for sl in self._slots:
                sl.hide_guide()
            return
        mp = slot.plot.plotItem.vb.mapSceneToView(pos)
        x = mp.x()
        self._last_hover_t = float(x)
        self._update_stats_dynamic()
        show_guide = self.chk_cross.isChecked()
        for sl in self._slots:
            if show_guide:
                sl.vline.setPos(x)
                sl.vline.setVisible(True)
            else:
                sl.vline.setVisible(False)
            if sl is not slot:
                sl.hover_dots.setVisible(False)
                sl.tooltip_lbl.hide()

        target_curves = slot.curves or self.curves
        if not target_curves:
            slot.hover_dots.setVisible(False)
            slot.tooltip_lbl.hide()
            self.lbl_cursor.setText('t = %.3f s  |  y = %.4g' % (x, mp.y()))
            return

        pt = get_plot_theme(getattr(self, '_theme', 'dark'))
        parts = ['t = %.3f s' % x]
        tip_rows = [
            '<div style="font-weight:bold;color:%s;margin-bottom:3px;'
            'border-bottom:1px solid %s;padding-bottom:2px;">'
            't = %.3f s</div>' % (pt['tooltip_head'], pt['border'], x)
        ]
        dots = []
        norm_on = self.chk_norm.isChecked()
        y_indices, _, _ = slot._assign_y_indices(self.chk_multi_y.isChecked())
        shown = 0
        for c_idx, (curve, meta, color, t, v) in enumerate(target_curves):
            if meta.get('hidden'):
                continue
            if not len(t) or not len(v):
                continue
            idx = int(np.searchsorted(t, x))
            if idx >= len(t):
                idx = len(t) - 1
            elif idx > 0 and abs(x - t[idx - 1]) < abs(t[idx] - x):
                idx -= 1
            val = v[idx] if idx < len(v) else np.nan
            nm = meta.get('label', meta.get('key', '?'))
            if meta.get('axis'):
                nm = '%s %s' % (axis_tag(meta['axis']), nm)
            unit = meta.get('unit', '')
            if np.isfinite(val):
                if shown < 5:
                    parts.append('%s=%.4g%s' % (nm, float(val), unit))
                if shown < 10:
                    tip_rows.append(
                        '<div><span style="color:%s;">●</span> '
                        '<span style="color:%s;">%s</span>: '
                        '<b style="color:%s;">%.4g</b>'
                        '<span style="color:%s;">%s</span></div>'
                        % (color, pt['text'], html.escape(nm), pt['tooltip_head'],
                           float(val), pt['text_dim'],
                           (' ' + html.escape(unit)) if unit else '')
                    )
                shown += 1
                if slot.curves and c_idx < len(y_indices) and y_indices[c_idx] == 1:
                    yd = (float(curve.yData[idx])
                          if (norm_on and curve.yData is not None and idx < len(curve.yData))
                          else float(val))
                    if np.isfinite(yd):
                        dots.append({
                            'pos': (float(t[idx]), yd),
                            'brush': pg.mkBrush(pt['dot_fill']),
                            'pen': pg.mkPen(color, width=2.0),
                        })
        if shown > 5:
            parts.append('…(+%d)' % (shown - 5))
        self.lbl_cursor.setText('  |  '.join(parts))

        show_probe = getattr(self, 'chk_probe', None) is None or self.chk_probe.isChecked()
        if show_probe and len(tip_rows) > 1:
            if dots:
                slot.hover_dots.setData(dots)
                slot.hover_dots.setVisible(True)
            else:
                slot.hover_dots.setVisible(False)
            slot.tooltip_lbl.setText(''.join(tip_rows))
            slot.tooltip_lbl.adjustSize()
            vp_pos = slot.plot.mapFromScene(pos)
            tw, th = slot.tooltip_lbl.width(), slot.tooltip_lbl.height()
            pw, ph = slot.plot.width(), slot.plot.height()
            tx = vp_pos.x() + 14
            if tx + tw > pw - 8:
                tx = max(6, vp_pos.x() - tw - 14)
            ty = max(6, min(vp_pos.y() - th * 0.35, ph - th - 6))
            slot.tooltip_lbl.move(int(tx), int(ty))
            slot.tooltip_lbl.show()
        else:
            slot.hover_dots.setVisible(False)
            slot.tooltip_lbl.hide()

    def set_theme(self, theme):
        self._theme = 'light' if theme == 'light' else 'dark'
        pt = get_plot_theme(self._theme)
        mode_css = _mode_btn_css(self._theme)
        tool_css = _tool_btn_css(self._theme)
        for b in (self.btn_pan_mode, self.btn_zoom_mode, self.btn_ab_mode):
            b.setStyleSheet(mode_css)
        for b in (self.btn_zoom_in, self.btn_zoom_out, self.btn_back, self.btn_fwd,
                  self.btn_trigger, self.btn_fit, self.btn_clear_ab, self.btn_display,
                  self.btn_png, self.btn_clear):
            b.setStyleSheet(tool_css)
        self.lbl_info.setStyleSheet('color:%s;font-size:12px;' % pt['text_dim'])
        self.lbl_cursor.setStyleSheet(
            'color:%s; background:%s; border:1px solid %s;'
            'border-radius:4px; padding:3px 8px; font-family:Consolas,monospace;'
            'font-size:11px;' % (pt['cursor_fg'], pt['cursor_bg'], pt['border'])
        )
        self.lbl_ab.setStyleSheet(
            'color:%s; background:%s; border:1px solid %s;'
            'border-radius:4px; padding:3px 10px; font-family:Consolas,monospace; font-size:11px;'
            % (pt['ab_fg'], pt['ab_bg'], pt['ab_border'])
        )
        for sl in self._slots:
            sl.set_theme(self._theme)
        self._update_slot_styles()
        self._refresh_stats()

    def reset_view(self):
        """
        复位视图到全部数据范围。

        注意：clipToView=True 时 autoRange 会以"当前可见数据"为界裁剪 X 轴，
        首次调用往往只覆盖开头几个点（实测 X 塌缩为 0..1.24 而非 0..1200）。
        因此这里临时关闭裁剪，取得完整边界后再恢复。
        """
        if not self.curves:
            return
        self._auto_y_lock = True
        self._x_sync_lock = True
        try:
            my = self.chk_multi_y.isChecked()
            norm = self.chk_norm.isChecked()
            for sl in self._slots:
                sl.reset_view(multi_y=my, normalize=norm)
            if len(self._slots) > 1:
                tmin, tmax = None, None
                for _cv, _m, _c, t, _v in self.curves:
                    tt = np.asarray(t, dtype=np.float64)
                    tt = tt[np.isfinite(tt)]
                    if tt.size:
                        lo, hi = float(tt.min()), float(tt.max())
                        tmin = lo if tmin is None else min(tmin, lo)
                        tmax = hi if tmax is None else max(tmax, hi)
                if tmin is not None and tmax is not None:
                    pad = (tmax - tmin) * 0.02 if tmax > tmin else 0.5
                    for sl in self._slots:
                        sl.plot.plotItem.vb.setXRange(tmin - pad, tmax + pad, padding=0)
        finally:
            self._x_sync_lock = False
            self._auto_y_lock = False
        xmin, xmax = self._slots[0].plot.plotItem.vb.viewRange()[0]
        self._hist_push(float(xmin), float(xmax))
        self.chk_auto.setChecked(True)

    def clear(self):
        # 只清空各子图中的曲线，保留已有子图结构（对齐 Web 版「清空」语义）。
        grid_on = self.chk_grid.isChecked()
        for sl in self._slots:
            sl.clear(self.chk_legend.isChecked(), show_grid=grid_on)
        self._active_slot_idx = 0
        self._color_idx = 0
        self.legend = self._slots[0].legend
        self.vline = self._slots[0].vline
        self._sync_curves()
        self._update_slot_styles()
        self._sync_trigger_lines()
        self.clear_event_marker()
        self.clear_ab_cursors()
        self._clear_stats_widgets()
        if self.tbl is not None:
            self.tbl.clearContents()
            self.tbl.setRowCount(0)
        self._update_info_label()
        self.lbl_cursor.setText('滚轮=缩时间 · 右键拖=缩Y轴 · Shift+滚轮=缩Y轴 · 左键=拖动 · Shift+左键=框选 · 双击=复位')
        self._hist_reset()
        self.curvesChanged.emit()

    def curve_keys(self):
        return [m.get('key') for _, m, _, _, _ in self.curves]

    def export_template_spec(self):
        return {
            'name': self.title,
            'multi_y': bool(self.chk_multi_y.isChecked()),
            'subplots': [
                {
                    'curves': [
                        {
                            'axis': m.get('axis'),
                            'key': str(m.get('key', '')).split('@')[0],
                            'y_axis': m.get('y_axis'),
                        }
                        for _cv, m, _c, _t, _v in sl.curves
                    ]
                }
                for sl in self._slots
            ],
        }


BUILTIN_DESKTOP_TEMPLATES = [
    {
        'id': '__pos_speed__',
        'name': '三轴位置 + 实际速度（双子图）',
        'builtin': True,
        'multi_y': False,
        'subplots': [
            {'curves': [{'axis': a, 'key': 'gPitPosEnc1[%d]' % (a - 1)} for a in (1, 2, 3)]},
            {'curves': [{'axis': a, 'key': 'gPitSpeed[%d]' % (a - 1)} for a in (1, 2, 3)]},
        ],
    },
    {
        'id': '__cur_bus__',
        'name': '三轴驱动电流 + 母线电压（双子图）',
        'builtin': True,
        'multi_y': False,
        'subplots': [
            {'curves': [{'axis': a, 'key': 'gPitDrvCurrentInv[%d]' % (a - 1)} for a in (1, 2, 3)]},
            {'curves': [{'axis': a, 'key': 'gPitch%dDCBusVoltage' % a} for a in (1, 2, 3)]},
        ],
    },
    {
        'id': '__pos_set__',
        'name': '三轴编码器位置 vs 给定对比',
        'builtin': True,
        'multi_y': False,
        'subplots': [
            {'curves': (
                [{'axis': a, 'key': 'gPitPosEnc1[%d]' % (a - 1)} for a in (1, 2, 3)]
                + [{'axis': a, 'key': 'PitBladePosSetVal[%d]' % (a - 1)} for a in (1, 2, 3)]
            )},
        ],
    },
]


class StatsPanel(QWidget):
    """顶层「曲线统计」面板（对齐 Web 版 data-tab=stats）。

    统计表本身由本面板持有，PlotPage 保留统计计算逻辑；切页时通过
    attach(page) 把表格/控件引用注入该页，再触发它重算，因此不同绘图页
    共用同一张表，展示的一直是当前活动页的曲线统计。
    """

    # 与 Web 版 statsTable / PlotPage 一致
    STAT_COLS = ['信号', '单位', 'Y轴', '实时值', '游标A', '游标B', 'ΔX', 'ΔY',
                 'ΔY/ΔX', '均值', '最大', '最小', '标准差', 'RMS', '点数', '操作']
    COL_LIVE, COL_A, COL_B, COL_DX, COL_DY, COL_SLOPE = 3, 4, 5, 6, 7, 8
    COL_OPS = 15

    def __init__(self, parent=None):
        super().__init__(parent)
        self._page = None
        self._build()

    def _build(self):
        lay = QVBoxLayout(self)
        lay.setContentsMargins(2, 2, 2, 2)
        lay.setSpacing(2)

        hdr = QHBoxLayout()
        hdr.setContentsMargins(2, 0, 2, 0)
        self._theme = getattr(self.parent(), '_theme', 'light')
        pt = get_plot_theme(self._theme)
        self.lbl_title = QLabel('曲线统计')
        self.lbl_title.setStyleSheet('font-weight:bold;color:%s;' % pt['text'])
        hdr.addWidget(self.lbl_title)
        # 与 Web 版一致：「仅统计当前窗口」复选框放在统计标题栏
        self.lbl_stats_win = QLabel('')
        self.lbl_stats_win.setStyleSheet('color:%s;font-size:11px;' % pt['text_dim'])
        hdr.addWidget(self.lbl_stats_win)
        hdr.addStretch(1)
        self.chk_stats_win = QCheckBox('仅统计当前窗口')
        hdr.addWidget(self.chk_stats_win)
        lay.addLayout(hdr)

        self.tbl = QTableWidget(0, len(self.STAT_COLS))
        self.tbl.setHorizontalHeaderLabels(self.STAT_COLS)
        self.tbl.horizontalHeader().setSectionResizeMode(0, QHeaderView.Stretch)
        for c in range(1, len(self.STAT_COLS)):
            self.tbl.horizontalHeader().setSectionResizeMode(
                c, QHeaderView.ResizeToContents)
        self.tbl.setAlternatingRowColors(True)
        self.tbl.verticalHeader().setDefaultSectionSize(24)
        self.tbl.verticalHeader().setVisible(False)
        self.tbl.setContextMenuPolicy(Qt.CustomContextMenu)
        lay.addWidget(self.tbl, 1)

    def attach(self, page):
        """绑定一个绘图页：注入共享控件引用并刷新统计。"""
        if page is None:
            return
        prev = self._page
        if prev is not None and prev is not page:
            # 断开旧页的复选框连接，避免切页后旧页误刷共享表格
            try:
                self.chk_stats_win.toggled.disconnect(prev._on_stats_win_toggled)
            except (RuntimeError, TypeError):
                pass
            try:
                self.tbl.customContextMenuRequested.disconnect(
                    prev._on_table_context_menu)
            except (RuntimeError, TypeError):
                pass
        self._page = page
        page.tbl = self.tbl
        page.chk_stats_win = self.chk_stats_win
        page.lbl_stats_win = self.lbl_stats_win
        # 复选框状态跟随页面自身保存的统计窗口开关
        self.chk_stats_win.blockSignals(True)
        self.chk_stats_win.setChecked(bool(getattr(page, '_stats_window_only', False)))
        self.chk_stats_win.blockSignals(False)
        try:
            self.chk_stats_win.toggled.connect(page._on_stats_win_toggled)
        except (RuntimeError, TypeError):
            pass
        try:
            self.tbl.customContextMenuRequested.connect(page._on_table_context_menu)
        except (RuntimeError, TypeError):
            pass
        page._refresh_stats()

    def refresh(self):
        """当前活动页数据变化时重绘统计表。"""
        if self._page is not None:
            self._page._refresh_stats()

    def set_theme(self, theme):
        self._theme = 'light' if theme == 'light' else 'dark'
        pt = get_plot_theme(self._theme)
        self.lbl_title.setStyleSheet('font-weight:bold;color:%s;' % pt['text'])
        self.lbl_stats_win.setStyleSheet('color:%s;font-size:11px;' % pt['text_dim'])
        self.refresh()

    def refresh_dynamic(self):
        if self._page is not None:
            self._page._update_stats_dynamic()


class MultiPagePlot(QWidget):
    """多页面绘图容器"""

    templateApplied = Signal(object)
    curvesChanged = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        # 水平方向用 Expanding：避免绘图页内部超长控件（游标提示条、pyqtgraph 画布）
        # 撑出过大的 sizeHint，导致左侧信号树在 QSplitter 重排时被压缩。
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        self._theme = 'light'
        self.pages = []
        self._counter = 0
        self._trigger_t = None
        # 顶层「曲线统计」面板，由主窗口加入 info tabs；
        # 绘图页保留统计计算，表格由本面板统一持有。
        self.stats_panel = StatsPanel(self)
        self._build_ui()
        self.new_page()

    @staticmethod
    def _add_vsep(layout):
        sep = QFrame()
        sep.setFrameShape(QFrame.VLine)
        sep.setFrameShadow(QFrame.Sunken)
        layout.addWidget(sep)

    @staticmethod
    def _tpl_path():
        return os.path.join(os.path.expanduser('~'), '.pitch_analyzer_templates.json')

    def _load_user_templates(self):
        p = self._tpl_path()
        try:
            if os.path.isfile(p):
                with open(p, 'r', encoding='utf-8') as f:
                    arr = json.load(f)
                return arr if isinstance(arr, list) else []
        except Exception:
            pass
        return []

    def _save_user_templates(self, items):
        try:
            with open(self._tpl_path(), 'w', encoding='utf-8') as f:
                json.dump(items, f, ensure_ascii=False, indent=2)
        except Exception:
            pass

    def _build_ui(self):
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)

        # ---- 页签栏 ----
        bar = QHBoxLayout()
        bar.setContentsMargins(4, 4, 4, 2)
        bar.setSpacing(4)

        self.tabbar = QHBoxLayout()
        self.tabbar.setSpacing(2)
        bar.addLayout(self.tabbar)

        tool_css = _tool_btn_css(self._theme)
        # 「+ 新建页」紧贴页面标签（对齐 Web 版 pagebar：Page1 … +新建页）
        self.btn_new_page = QPushButton('+ 新建页')
        self.btn_new_page.setToolTip('新建一个独立绘图页面')
        self.btn_new_page.setStyleSheet(tool_css)
        self.btn_new_page.clicked.connect(self.new_page)
        bar.addWidget(self.btn_new_page)

        self._add_vsep(bar)

        # 子图操作提升到共享页签栏（操作当前活动页），避免绘图工具栏过于拥挤。
        self.btn_add_sub = QPushButton('+ 子图')
        self.btn_add_sub.setToolTip('在当前页下方增加一个共享时间轴的子绘图')
        self.btn_add_sub.setStyleSheet(tool_css)
        self.btn_add_sub.clicked.connect(self._on_add_sub_clicked)
        bar.addWidget(self.btn_add_sub)

        self.btn_del_sub = QPushButton('- 子图')
        self.btn_del_sub.setToolTip('删除当前页选中的子绘图')
        self.btn_del_sub.setStyleSheet(tool_css)
        self.btn_del_sub.setEnabled(False)
        self.btn_del_sub.clicked.connect(self._on_del_sub_clicked)
        bar.addWidget(self.btn_del_sub)

        self.btn_exit_focus = QPushButton('退出全屏')
        self.btn_exit_focus.setStyleSheet(tool_css)
        self.btn_exit_focus.setToolTip('退出当前子图全屏，恢复显示全部子图')
        self.btn_exit_focus.setVisible(False)
        self.btn_exit_focus.clicked.connect(self._on_exit_focus_clicked)
        bar.addWidget(self.btn_exit_focus)

        bar.addStretch(1)

        self.btn_tpl = QPushButton('常用模板')
        self.btn_tpl.setToolTip('保存或套用常用分析视图模板')
        self.btn_tpl.setStyleSheet(tool_css)
        self.tpl_menu = QMenu(self)
        self.tpl_menu.aboutToShow.connect(self._rebuild_tpl_menu)
        self.btn_tpl.setMenu(self.tpl_menu)
        bar.addWidget(self.btn_tpl)

        lay.addLayout(bar)

        self.stack_host = QWidget()
        self.stack_lay = QVBoxLayout(self.stack_host)
        self.stack_lay.setContentsMargins(0, 0, 0, 0)
        lay.addWidget(self.stack_host, 1)

        self._current = -1

    # ---------- 页面管理 ----------
    def set_theme(self, theme):
        self._theme = 'light' if theme == 'light' else 'dark'
        tool_css = _tool_btn_css(self._theme)
        for b in (self.btn_new_page, self.btn_add_sub, self.btn_del_sub,
                  self.btn_exit_focus, self.btn_tpl):
            b.setStyleSheet(tool_css)
        if getattr(self, 'stats_panel', None) is not None:
            self.stats_panel.set_theme(self._theme)
        for p in self.pages:
            p.set_theme(self._theme)
        self._rebuild_tabs()

    def set_trigger_time(self, t):
        self._trigger_t = float(t) if t is not None and np.isfinite(t) else None
        for p in self.pages:
            p.set_trigger_time(self._trigger_t)

    def new_page(self, title=None):
        self._counter += 1
        title = title or ('Page%d' % self._counter)
        page = PlotPage(title, self)
        page.set_trigger_time(self._trigger_t)
        page.curvesChanged.connect(self.curvesChanged.emit)
        page.hide()
        self.stack_lay.addWidget(page)
        self.pages.append(page)
        self._rebuild_tabs()
        self.set_current(len(self.pages) - 1)
        return page

    def _on_add_sub_clicked(self):
        p = self.current_page()
        if p is not None:
            p.add_subplot()
            p._update_slot_styles()

    def _on_del_sub_clicked(self):
        p = self.current_page()
        if p is not None:
            p.remove_active_subplot()

    def _on_exit_focus_clicked(self):
        p = self.current_page()
        if p is not None:
            p.toggle_sub_focus()

    def close_current_page(self):
        self.close_page_at(self._current)

    def set_current(self, idx):
        if not (0 <= idx < len(self.pages)):
            return
        for i, p in enumerate(self.pages):
            p.setVisible(i == idx)
        self._current = idx
        self._rebuild_tabs()
        self._sync_sub_buttons()
        # 顶层「曲线统计」跟随当前活动页
        if getattr(self, 'stats_panel', None) is not None:
            self.stats_panel.attach(self.current_page())

    def _sync_sub_buttons(self):
        """切页后同步共享子图按钮状态（- 子图 enabled / 退出全屏 visible）。"""
        p = self.current_page()
        if p is not None:
            self.btn_del_sub.setEnabled(len(p._slots) > 1)
            p._update_focus_button()
        else:
            self.btn_del_sub.setEnabled(False)
            self.btn_exit_focus.setVisible(False)

    def current_page(self):
        if 0 <= self._current < len(self.pages):
            return self.pages[self._current]
        return None

    def rename_page(self, idx, new_title=None):
        if not (0 <= idx < len(self.pages)):
            return
        pg = self.pages[idx]
        if new_title is None:
            txt, ok = QInputDialog.getText(self, '重命名页签', '请输入页签名称：', text=pg.title)
            if not ok or not txt.strip():
                return
            new_title = txt.strip()
        pg.title = new_title
        self._rebuild_tabs()

    def close_page_at(self, idx):
        if not (0 <= idx < len(self.pages)):
            return
        if len(self.pages) <= 1:
            self.pages[0].clear()
            self.curvesChanged.emit()
            return
        cur = self._current
        page = self.pages.pop(idx)
        self.stack_lay.removeWidget(page)
        page.deleteLater()
        if idx < cur:
            next_idx = cur - 1
        elif idx > cur:
            next_idx = cur
        else:
            next_idx = min(idx, len(self.pages) - 1)
        self._rebuild_tabs()
        self.set_current(next_idx)
        self.curvesChanged.emit()

    def _save_current_template(self):
        pg = self.current_page()
        if not pg or not pg.curves:
            return
        txt, ok = QInputDialog.getText(self, '保存视图模板', '请输入模板名称：', text=pg.title)
        if not ok or not txt.strip():
            return
        spec = pg.export_template_spec()
        spec['name'] = txt.strip()
        spec['id'] = 'u_%d' % len(self._load_user_templates())
        items = self._load_user_templates()
        items.append(spec)
        self._save_user_templates(items)

    def _rebuild_tpl_menu(self):
        m = self.tpl_menu
        m.clear()
        act_save = QAction('＋ 保存当前页为常用模板', m)
        pg = self.current_page()
        act_save.setEnabled(bool(pg and pg.curves))
        act_save.triggered.connect(self._save_current_template)
        m.addAction(act_save)
        m.addSeparator()
        for tpl in BUILTIN_DESKTOP_TEMPLATES + self._load_user_templates():
            prefix = '[内置] ' if tpl.get('builtin') else '[自定义] '
            act = QAction(prefix + tpl.get('name', '模板'), m)
            act.triggered.connect(lambda _=False, t=tpl: self.templateApplied.emit(t))
            m.addAction(act)

    def _on_tab_menu(self, idx, btn, pos):
        menu = QMenu(btn)
        act_rn = QAction('重命名页签', menu)
        act_rn.triggered.connect(lambda: self.rename_page(idx))
        menu.addAction(act_rn)
        act_cl = QAction('关闭此页', menu)
        act_cl.triggered.connect(lambda: self.close_page_at(idx))
        menu.addAction(act_cl)
        menu.exec(btn.mapToGlobal(pos))

    def _rebuild_tabs(self):
        # 清空：必须立即 hide + setParent(None)，否则 deleteLater 之前
        # 旧按钮仍以默认 640x480 尺寸浮在窗口上，会遮挡绘图区
        # （实测表现为一块蓝色大按钮盖住曲线）。
        while self.tabbar.count():
            item = self.tabbar.takeAt(0)
            w = item.widget()
            if w:
                w.hide()
                w.setParent(None)
                w.deleteLater()
        pt = get_plot_theme(getattr(self, '_theme', 'dark'))
        for i, p in enumerate(self.pages):
            act = (i == self._current)
            wrap = QFrame()
            wrap.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed)
            wrap.setStyleSheet(
                'QFrame{background:%s;border:1px solid %s;border-radius:5px;}'
                % (pt['accent'] if act else pt['tab_idle_bg'],
                   pt['accent'] if act else pt['border'])
            )
            wlay = QHBoxLayout(wrap)
            wlay.setContentsMargins(3, 1, 3, 1)
            wlay.setSpacing(2)

            btn = QPushButton(p.title)
            btn.setCheckable(True)
            btn.setChecked(act)
            btn.setMinimumWidth(56)
            btn.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed)
            btn.setToolTip('右键可重命名/关闭页签')
            btn.setContextMenuPolicy(Qt.CustomContextMenu)
            btn.customContextMenuRequested.connect(
                lambda pos, k=i, b=btn: self._on_tab_menu(k, b, pos))
            btn.setStyleSheet(
                'QPushButton{background:transparent;border:none;padding:2px 6px;'
                'color:%s;font-weight:%s;}'
                % ('#ffffff' if act else pt['tab_idle_fg'], 'bold' if act else 'normal')
            )
            btn.clicked.connect(lambda _=False, k=i: self.set_current(k))
            wlay.addWidget(btn)

            xbtn = QPushButton('×')
            xbtn.setFixedSize(16, 16)
            xbtn.setToolTip('关闭此页')
            xbtn.setStyleSheet(
                'QPushButton{background:transparent;border:none;border-radius:3px;'
                'font-size:12px;padding:0;color:%s;}'
                'QPushButton:hover{background:rgba(229,72,77,0.35);color:%s;}'
                % ('#dbeafe' if act else pt['text_dim'],
                   '#ffffff' if act else pt['tab_x_hover'])
            )
            xbtn.clicked.connect(lambda _=False, k=i: self.close_page_at(k))
            wlay.addWidget(xbtn)

            self.tabbar.addWidget(wrap)

    # ---------- 便捷 ----------
    def plot_on_current(self, series_meta, t, v, axis=None):
        page = self.current_page()
        if page is None:
            page = self.new_page()
        return page.add_curve(series_meta, t, v, axis=axis)

    def all_curve_keys(self):
        out = {}
        for p in self.pages:
            for k in p.curve_keys():
                if k:
                    out[k] = out.get(k, 0) + 1
        return out
