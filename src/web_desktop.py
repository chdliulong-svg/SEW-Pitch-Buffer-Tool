# -*- coding: utf-8 -*-
"""
web_desktop.py —— 用 pywebview 把 Web 版封装为桌面程序

启动流程：
    1. 在后台线程启动 FastAPI/uvicorn（复用 web_app.py）
    2. 用系统 WebView2 打开本地页面
    3. 关闭窗口时停止内置服务

打包后，可写数据（上传缓存、用户映射、供应商配置、输出）放在：
    %%APPDATA%%\\SPOT
"""

import os
import sys
import time
import threading
import urllib.request

import user_data

# 仅在远程桌面（RDP）或显式指定 SPOT_DISABLE_GPU=1 时禁用 GPU，本地物理桌面保留硬件加速
os.environ.setdefault('QTWEBENGINE_DISABLE_SANDBOX', '1')
if os.environ.get('SPOT_DISABLE_GPU') == '1' or (
    os.environ.get('SESSIONNAME', '').upper().startswith('RDP-')
):
    os.environ.setdefault(
        'QTWEBENGINE_CHROMIUM_FLAGS',
        '--no-sandbox --disable-gpu --enable-unsafe-swiftshader',
    )
else:
    os.environ.setdefault('QTWEBENGINE_CHROMIUM_FLAGS', '--no-sandbox')


def _fix_webview_dlls(bundle_root):
    """
    pywebview 打包成 onefile 后会在 _MEIPASS 根目录找 WebView2 DLL，
    但 --collect-all webview 会把它们放在 webview/lib 下。
    这里在导入 webview 前补齐到根目录，避免控件初始化失败导致空白窗口。
    """
    if not getattr(sys, 'frozen', False):
        return

    lib_dir = os.path.join(bundle_root, 'webview', 'lib')
    runtime = 'win-x64'
    candidates = [
        (os.path.join(lib_dir, 'Microsoft.Web.WebView2.Core.dll'),
         'Microsoft.Web.WebView2.Core.dll'),
        (os.path.join(lib_dir, 'Microsoft.Web.WebView2.WinForms.dll'),
         'Microsoft.Web.WebView2.WinForms.dll'),
        (os.path.join(lib_dir, 'WebBrowserInterop.x64.dll'),
         'WebBrowserInterop.x64.dll'),
        (os.path.join(lib_dir, 'WebBrowserInterop.x86.dll'),
         'WebBrowserInterop.x86.dll'),
        (os.path.join(lib_dir, 'runtimes', runtime, 'native', 'WebView2Loader.dll'),
         'WebView2Loader.dll'),
    ]
    for src, name in candidates:
        user_data.copy_file_if_missing(src, os.path.join(bundle_root, name))


def _wait_health(port, timeout=20.0):
    url = 'http://127.0.0.1:%d/api/health' % port
    deadline = time.time() + timeout
    last_err = None
    while time.time() < deadline:
        try:
            with urllib.request.urlopen(url, timeout=0.5) as resp:
                if resp.status == 200:
                    return True
        except Exception as exc:
            last_err = exc
        time.sleep(0.1)
    raise RuntimeError('内置 Web 服务启动失败: %s' % last_err)


def main():
    bundle_root = user_data.bundle_root()
    user_root = user_data.user_root(bundle_root)

    user_data.prepare_runtime(bundle_root, user_root)
    _fix_webview_dlls(bundle_root)

    # 先修正可写路径，再导入 web_app（它在 import 时就会用到这些路径）
    paths = user_data.init_frozen_paths(bundle_root, user_root)

    # 桌面版只监听 127.0.0.1，跳过登录页，打开即进入主界面，并隐藏退出登录按钮。
    os.environ['PITCH_DESKTOP_MODE'] = '1'
    import web_app
    web_app._is_authenticated = lambda request: (
        request.client is None
        or str(getattr(request.client, 'host', '') or '').lower() in ('127.0.0.1', '::1', 'localhost', 'testclient')
    )

    import uvicorn
    import webview

    port = user_data.free_port()
    config = uvicorn.Config(
        web_app.app,
        host='127.0.0.1',
        port=port,
        log_level='warning',
        access_log=False,
    )
    server = uvicorn.Server(config)
    thread = threading.Thread(target=server.run, name='web-desktop-server', daemon=True)
    thread.start()
    _wait_health(port)

    title = '%s — Web 桌面版' % paths.APP_TITLE
    url = 'http://127.0.0.1:%d/' % port

    log_path = os.path.join(user_root, 'desktop_web.log')
    try:
        with open(log_path, 'w', encoding='utf-8') as log:
            log.write('bundle_root=%s\n' % bundle_root)
            log.write('user_root=%s\n' % user_root)
            log.write('web_dir=%s\n' % web_app.WEB_DIR)
            log.write('static_dir=%s\n' % web_app.STATIC_DIR)
            log.write('url=%s\n' % url)
    except Exception:
        pass

    window = webview.create_window(
        title,
        url,
        width=1440,
        height=900,
        min_size=(1024, 680),
        resizable=True,
        background_color='#E2E8F0',
    )

    def _apply_windows_frame_colors():
        """为 Windows 10/11 桌面窗口设置深色标题栏与品牌蓝外边框，避免浅色主题下四周全白混淆。"""
        if sys.platform != 'win32':
            return
        try:
            import ctypes
            from ctypes import wintypes
            user32 = ctypes.windll.user32
            dwm = ctypes.windll.dwmapi
            pid = os.getpid()
            # COLORREF 格式为 0x00BBGGRR
            c_border = ctypes.c_int(0x00EB6325)   # #2563EB 品牌蓝外边框
            c_caption = ctypes.c_int(0x003B291E)  # #1E293B 深石板标题栏
            c_text = ctypes.c_int(0x00FCFAF8)     # #F8FAFC 标题文字

            hwnds = []
            EnumProc = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

            def _cb(hwnd, _lp):
                wpid = wintypes.DWORD()
                user32.GetWindowThreadProcessId(hwnd, ctypes.byref(wpid))
                if wpid.value == pid and user32.IsWindowVisible(hwnd):
                    hwnds.append(hwnd)
                return True

            user32.EnumWindows(EnumProc(_cb), 0)
            for hwnd in hwnds:
                for attr, val in ((34, c_border), (35, c_caption), (36, c_text)):
                    dwm.DwmSetWindowAttribute(
                        ctypes.c_void_p(hwnd),
                        ctypes.c_uint(attr),
                        ctypes.byref(val),
                        ctypes.sizeof(val),
                    )
        except Exception:
            pass

    def _diagnose():
        _apply_windows_frame_colors()
        diag_path = os.path.join(user_root, 'desktop_web_diag.log')
        def _write(line):
            try:
                with open(diag_path, 'a', encoding='utf-8') as diag:
                    diag.write(line + '\n')
            except Exception:
                pass
        try:
            os.remove(diag_path)
        except Exception:
            pass
        _write('callback_started')
        try:
            loaded = window.events.loaded.wait(15)
            _write('loaded=%s' % loaded)
            if loaded:
                _apply_windows_frame_colors()
                text = window.evaluate_js(
                    "document.body ? document.body.innerText.slice(0,300) : 'NO_BODY'")
                _write('innerText=%s' % text)
            else:
                _write('innerText=SKIPPED_NOT_LOADED')
        except Exception as exc:
            _write('diag_error=%r' % exc)

    storage_path = os.path.join(user_root, 'webview_data')
    try:
        webview.start(
            func=_diagnose,
            gui='edgechromium',
            private_mode=False,
            storage_path=storage_path,
        )
    except Exception:
        import traceback
        try:
            with open(os.path.join(user_root, 'desktop_web_error.log'), 'w', encoding='utf-8') as ef:
                ef.write(traceback.format_exc())
        except Exception:
            pass
        raise
    finally:
        server.should_exit = True
        if thread.is_alive():
            thread.join(timeout=3)


if __name__ == '__main__':
    main()
