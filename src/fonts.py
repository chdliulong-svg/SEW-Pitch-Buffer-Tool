# -*- coding: utf-8 -*-
"""
fonts.py —— 字体加载（解决 PySide6 自 6.x 起不再内置字体的问题）

PySide6 6.x 之后的发行包不再携带字体，若系统字体目录未被 Qt 识别，
会出现「可用字体数 = 0」→ 所有文字不渲染（截图空白、界面无字）。

本模块在启动时主动加载 Windows 系统字体目录。
"""

import os
import sys
import glob

from PySide6.QtGui import QFontDatabase


# 常见 Windows 字体目录
FONT_DIRS = [
    os.path.join(os.environ.get('WINDIR', r'C:\Windows'), 'Fonts'),
    os.path.join(os.environ.get('LOCALAPPDATA', ''), r'Microsoft\Windows\Fonts'),
]

# 优先尝试的中文字体文件（按优先级）
PREFER_FONTS = [
    'msyh.ttc', 'msyhbd.ttc', 'msyh.ttf',      # 微软雅黑
    'simhei.ttf',                              # 黑体
    'simsun.ttc',                              # 宋体
    'Deng.ttf', 'DengXian.ttf',                # 等线
    'segoeui.ttf', 'arial.ttf',                # 西文兜底
]


def ensure_fonts(verbose=False):
    """
    确保 Qt 至少能识别到字体。
    返回加载的字体族数量（0 表示失败）。
    """
    fams = QFontDatabase.families()
    if fams:
        return len(fams)

    loaded = 0
    # 1) 先逐个加载优先字体，快
    for fd in FONT_DIRS:
        if not os.path.isdir(fd):
            continue
        for name in PREFER_FONTS:
            p = os.path.join(fd, name)
            if os.path.exists(p):
                fid = QFontDatabase.addApplicationFont(p)
                if fid >= 0:
                    loaded += 1
        if loaded:
            break

    # 2) 若仍无字体，扫描整个字体目录（数量大，作为兜底）
    if not QFontDatabase.families():
        for fd in FONT_DIRS:
            if not os.path.isdir(fd):
                continue
            for p in glob.glob(os.path.join(fd, '*.tt[fc]')) + \
                     glob.glob(os.path.join(fd, '*.otf')):
                if QFontDatabase.addApplicationFont(p) >= 0:
                    loaded += 1

    fams = QFontDatabase.families()
    if verbose:
        print('字体加载: 尝试 %d 个文件, 可用字体族 %d' % (loaded, len(fams)))
        if fams:
            print('  示例:', fams[:8])
    return len(fams)


def best_ui_font():
    """返回一个可用的界面字体族名"""
    fams = QFontDatabase.families()
    for cand in ('Microsoft YaHei', '微软雅黑', 'SimHei', '黑体',
                 'DengXian', '等线', 'SimSun', '宋体',
                 'Segoe UI', 'Arial', 'DejaVu Sans'):
        for f in fams:
            if cand.lower() in f.lower():
                return f
    return fams[0] if fams else ''


if __name__ == '__main__':
    from PySide6.QtWidgets import QApplication
    app = QApplication(sys.argv)
    n = ensure_fonts(verbose=True)
    print('UI 字体:', best_ui_font())
    sys.exit(0 if n else 1)
