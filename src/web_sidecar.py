# -*- coding: utf-8 -*-
"""
web_sidecar.py —— Electron 壳使用的 Python 后端 sidecar

只做一件事：启动 FastAPI 服务，监听 127.0.0.1，供 Electron 窗口加载。
桌面版免密码：直接替换鉴权函数，打开主界面。
"""

import os
import sys
import argparse

import user_data


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--host', default='127.0.0.1')
    ap.add_argument('--port', type=int, default=0)
    args = ap.parse_args()

    bundle_root = user_data.bundle_root()
    user_root = user_data.user_root(bundle_root)
    user_data.prepare_runtime(bundle_root, user_root)
    user_data.init_frozen_paths(bundle_root, user_root)

    # 桌面版仅允许在本地回环地址上启用免认证，禁止绑定非回环地址时跳过鉴权
    host_norm = str(args.host or '').strip().lower()
    if host_norm not in ('127.0.0.1', 'localhost', '::1'):
        raise SystemExit('安全限制：sidecar 仅允许监听本地回环地址，拒绝 --host %r' % args.host)

    os.environ['PITCH_DESKTOP_MODE'] = '1'
    import web_app

    # 桌面版只监听本地回环，打开即进入主界面，不需要密码，并隐藏退出登录按钮。
    web_app._is_authenticated = lambda request: (
        request.client is None
        or str(getattr(request.client, 'host', '') or '').lower() in ('127.0.0.1', '::1', 'localhost', 'testclient')
    )

    import uvicorn

    port = args.port or user_data.free_port()
    print('SIDECAR_PORT=%d' % port, flush=True)

    uvicorn.run(
        web_app.app,
        host=args.host,
        port=port,
        log_level='warning',
        access_log=False,
    )


if __name__ == '__main__':
    main()
