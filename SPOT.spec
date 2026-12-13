# -*- mode: python ; coding: utf-8 -*-
import os
import re
from PyInstaller.utils.hooks import collect_all

ROOT = os.path.abspath(SPECPATH)
SRC = os.path.join(ROOT, 'src')

_ver = 'V2.5.0'
try:
    with open(os.path.join(SRC, 'paths.py'), 'r', encoding='utf-8') as _f:
        _m = re.search(r"APP_VERSION\s*=\s*['\"]([^'\"]+)['\"]", _f.read())
        if _m:
            _raw = _m.group(1).strip()
            _ver = ('V' + _raw[1:]) if _raw.lower().startswith('v') else ('V' + _raw)
except Exception:
    pass

datas = [
    (os.path.join(ROOT, 'web'), 'web'),
    (os.path.join(ROOT, 'resources'), 'resources'),
]
# samples 目录用于「样本通道校验」；目录不存在时跳过，避免打包直接报错
_samples = os.path.join(ROOT, 'samples')
if os.path.isdir(_samples):
    datas.append((_samples, 'samples'))

# 把当前 Git 提交号写进包里：打包版没有 .git，界面上的提交号徽标靠它
_build_info_ok = False
try:
    import subprocess as _sp
    _commit = _sp.run(['git', 'rev-parse', '--short', 'HEAD'], cwd=ROOT,
                      capture_output=True, text=True, timeout=10).stdout.strip()
except Exception:
    _commit = ''
if _commit:
    try:
        with open(os.path.join(SRC, '_build_info.py'), 'w', encoding='utf-8') as _bf:
            _bf.write('# -*- coding: utf-8 -*-\n# 构建时自动生成，请勿提交\nCOMMIT = %r\n' % _commit)
        _build_info_ok = True
    except Exception:
        pass
binaries = []
hiddenimports = ['uvicorn.logging', 'uvicorn.loops.auto', 'uvicorn.protocols.http.auto', 'uvicorn.protocols.websockets.auto', 'uvicorn.lifespan.on', 'webview.platforms.edgechromium', 'webview.platforms.winforms']
tmp_ret = collect_all('uvicorn')
datas += tmp_ret[0]; binaries += tmp_ret[1]; hiddenimports += tmp_ret[2]
tmp_ret = collect_all('webview')
datas += tmp_ret[0]; binaries += tmp_ret[1]; hiddenimports += tmp_ret[2]
if _build_info_ok:
    hiddenimports.append('_build_info')


a = Analysis(
    [os.path.join(SRC, 'web_desktop.py')],
    pathex=[SRC],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=['PySide6', 'PyQt5', 'PyQt6', 'qtpy', 'shiboken6', 'tkinter', 'pyqtgraph'],
    noarchive=False,
    optimize=0,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name=f'SPOT_{_ver}',
    icon=os.path.join(ROOT, 'resources', 'icons', 'SPOT.ico'),
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    upx_exclude=[],
    runtime_tmpdir=None,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
)
