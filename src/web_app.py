# -*- coding: utf-8 -*-
"""
web_app.py —— SPOT Web 版后端

复用桌面版解码内核（buffer_decoder / buffer_map / vendor_faults），提供 REST API：

    GET  /                      前端页面（需鉴权）
    GET  /login                 鉴权登录页面
    GET  /config                配置管理页面（需鉴权）
    POST /api/login             密码鉴权登录
    POST /api/logout            退出登录
    POST /api/upload            上传 .sec 文件 → 返回 session_id + 概览
    GET  /api/session/{sid}     会话概览（meta / 分组统计 / 事件）
    GET  /api/signals/{sid}     信号清单（三轴分组的树状数据）
    POST /api/series            取一个或多个信号的时序数据（用于绘图）
    GET  /api/events/{sid}      事件列表
    POST /api/samples/load      加载服务器 samples 目录下的样本
    GET  /api/samples           列出可用样本

启动：
    python web_app.py --port 8080
或：
    uvicorn web_app:app --host 0.0.0.0 --port 8080
"""

import os
import sys
import json
import math
import hmac
import hashlib
import logging
import secrets
import time
import uuid
import asyncio
import argparse
import threading
import traceback
import copy
import urllib.parse

# 保证 src 目录在 sys.path 中
_SRC = os.path.dirname(os.path.abspath(__file__))
if _SRC not in sys.path:
    sys.path.insert(0, _SRC)

import numpy as np
from fastapi import FastAPI, UploadFile, File, Form, HTTPException, Request
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import (
    JSONResponse, FileResponse, HTMLResponse, StreamingResponse, RedirectResponse,
)
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel
from starlette.concurrency import run_in_threadpool

import paths
import buffer_map as BM
import vendor_faults as VF
import bit_tables_io as BTI
from buffer_decoder import decode_sec, read_raw_table, read_sec_raw, resolve_trigger_index


# ============================================================
# 配置
# ============================================================
# PyInstaller 打包后，web/ 会解压到 sys._MEIPASS/web，
# 而模块 __file__ 可能仍指向源码目录，因此优先使用 _MEIPASS。
if getattr(sys, 'frozen', False) and getattr(sys, '_MEIPASS', None):
    WEB_DIR = os.path.join(sys._MEIPASS, 'web')
else:
    WEB_DIR = os.path.dirname(_SRC) + os.sep + 'web'
STATIC_DIR = os.path.join(WEB_DIR, 'static')

UPLOAD_DIR = paths.out_path('_uploads')
os.makedirs(UPLOAD_DIR, exist_ok=True)

# 会话缓存（内存）：sid -> {'result':..., 'path':..., 'created':...}
SESSIONS = {}
SESSIONS_LOCK = threading.Lock()
MAPPINGS_LOCK = threading.Lock()
SESSION_TTL = 3600 * 6      # 6 小时过期
MAX_SESSIONS = 32           # 最多保留 32 个活跃会话（超出按 LRU 淘汰）
MAX_SESSION_MEM_MB = int(os.environ.get('PITCH_MAX_SESSION_MEM_MB', '1024'))

MAX_UPLOAD_MB = 200

# 鉴权配置（默认密码 1234，可通过环境变量 PITCH_AUTH_PASSWORD 覆盖）
AUTH_PASSWORD = os.environ.get('PITCH_AUTH_PASSWORD', '1234')
AUTH_COOKIE_NAME = 'pitch_auth'
# 默认记住 365 天；服务重启后凭证依然有效（持久化到本地文件）
try:
    AUTH_TTL = int(float(os.environ.get('PITCH_AUTH_TTL_DAYS', '365')) * 86400)
except Exception:
    AUTH_TTL = 365 * 86400
MAX_AUTH_TOKENS = 1024
AUTH_LOCK = threading.Lock()
_LAST_AUTH_CLEANUP = 0.0
_AUTH_CLEANUP_INTERVAL = 300.0
_LOGIN_FAILS = {}  # ip -> [fail_count, lock_until]


def _pwd_fingerprint():
    return hashlib.sha256(('spot_pwd_v1:' + AUTH_PASSWORD).encode('utf-8')).hexdigest()[:16]


def _auth_store_path():
    """凭证持久化文件位置（用户可写目录，打包后同样有效）。"""
    base = os.environ.get('PITCH_AUTH_STORE_DIR')
    if not base:
        base = os.environ.get('LOCALAPPDATA') or os.path.join(
            os.path.expanduser('~'), '.local', 'share')
        base = os.path.join(base, paths.DATA_DIR_NAME)
    try:
        os.makedirs(base, exist_ok=True)
    except Exception:
        return None
    return os.path.join(base, 'auth_tokens.json')


def _load_auth_tokens():
    p = _auth_store_path()
    if not p or not os.path.isfile(p):
        return {}
    try:
        with open(p, 'r', encoding='utf-8') as f:
            data = json.load(f)
        now = time.time()
        fp = _pwd_fingerprint()
        out = {}
        for k, v in (data or {}).items():
            if not isinstance(v, dict):
                continue
            if v.get('pfp') != fp:
                continue
            try:
                ts = float(v.get('ts', 0))
            except Exception:
                continue
            if now - ts <= AUTH_TTL:
                out[str(k)] = {'ts': ts, 'pfp': fp}
        return out
    except Exception:
        return {}


def _save_auth_tokens_locked():
    p = _auth_store_path()
    if not p:
        return
    try:
        tmp = p + '.tmp'
        with open(tmp, 'w', encoding='utf-8') as f:
            json.dump(AUTH_TOKENS, f)
        os.replace(tmp, p)
    except Exception:
        pass


AUTH_TOKENS = _load_auth_tokens()


_PUBLIC_PATHS = {'/login', '/api/login', '/api/logout', '/api/health',
                 '/favicon.ico', '/logo.png'}


def _safe_next(next_url: str | None) -> str:
    n = (next_url or '').strip()
    if n.startswith('/') and not n.startswith('//'):
        return n
    return '/'


def _cleanup_auth_tokens_locked(now=None):
    now = now if now is not None else time.time()
    fp = _pwd_fingerprint()
    changed = False
    dead = []
    for k, entry in AUTH_TOKENS.items():
        if not isinstance(entry, dict) or entry.get('pfp') != fp or (now - float(entry.get('ts', 0))) > AUTH_TTL:
            dead.append(k)
    for k in dead:
        AUTH_TOKENS.pop(k, None)
        changed = True
    if len(AUTH_TOKENS) > MAX_AUTH_TOKENS:
        overflow = len(AUTH_TOKENS) - MAX_AUTH_TOKENS
        oldest = sorted(
            AUTH_TOKENS.items(),
            key=lambda kv: float(kv[1].get('ts', 0)) if isinstance(kv[1], dict) else 0.0,
        )[:overflow]
        for k, _ in oldest:
            AUTH_TOKENS.pop(k, None)
            changed = True
    if changed:
        _save_auth_tokens_locked()


def _is_authenticated(request: Request) -> bool:
    global _LAST_AUTH_CLEANUP
    tok = request.cookies.get(AUTH_COOKIE_NAME)
    if not tok:
        return False
    now = time.time()
    fp = _pwd_fingerprint()
    with AUTH_LOCK:
        if now - _LAST_AUTH_CLEANUP >= _AUTH_CLEANUP_INTERVAL:
            _LAST_AUTH_CLEANUP = now
            _cleanup_auth_tokens_locked(now)
        entry = AUTH_TOKENS.get(tok)
        if not isinstance(entry, dict) or entry.get('pfp') != fp:
            return False
        if (now - float(entry.get('ts', 0))) > AUTH_TTL:
            AUTH_TOKENS.pop(tok, None)
            _save_auth_tokens_locked()
            return False
        entry['ts'] = now
        return True


app = FastAPI(title=paths.APP_NAME_FULL, version=paths.APP_VERSION)
app.add_middleware(GZipMiddleware, minimum_size=1024)


@app.middleware('http')
async def _auth_and_cache_middleware(request: Request, call_next):
    p = request.url.path
    if request.method != 'OPTIONS' and p not in _PUBLIC_PATHS and not p.startswith('/static/'):
        if not _is_authenticated(request):
            if p.startswith('/api/'):
                return JSONResponse({'detail': '未登录或会话已过期'}, status_code=401)
            nxt = p + (('?' + request.url.query) if request.url.query else '')
            target = '/login' if nxt == '/' else ('/login?next=' + urllib.parse.quote(nxt, safe='/?=&'))
            return RedirectResponse(url=target, status_code=302)
    resp = await call_next(request)
    if p in ('/', '/config', '/login'):
        resp.headers['Cache-Control'] = 'no-store, must-revalidate'
    elif p.startswith('/static/') and 'v' in request.query_params:
        resp.headers['Cache-Control'] = 'public, max-age=86400'
    return resp


# ============================================================
# 工具函数
# ============================================================
def _remove_upload_file(v, active_paths=None):
    try:
        p = v.get('path') if v else None
        if not p or '_uploads' not in p:
            return
        ap = os.path.abspath(p)
        if active_paths and ap in active_paths:
            return
        if os.path.isfile(ap):
            os.remove(ap)
    except Exception:
        pass


_LAST_SWEEP = 0.0
_SWEEP_INTERVAL = 600.0


def _sweep_orphan_uploads(active_paths, max_age=SESSION_TTL):
    """清理 _uploads 目录中不在活跃会话中且超过 max_age 的孤儿文件"""
    if not os.path.isdir(UPLOAD_DIR):
        return
    now = time.time()
    for fn in os.listdir(UPLOAD_DIR):
        p = os.path.join(UPLOAD_DIR, fn)
        if not os.path.isfile(p) or os.path.abspath(p) in active_paths:
            continue
        try:
            if max_age <= 0 or (now - os.path.getmtime(p)) > max_age:
                os.remove(p)
        except Exception:
            pass


def _active_session_paths():
    with SESSIONS_LOCK:
        return {
            os.path.abspath(v['path'])
            for v in SESSIONS.values()
            if v.get('path')
        }


def _sweep_download_caches(active_paths):
    try:
        import hf_data
        hf_data.cleanup_hf_cache(protected_paths=active_paths)
    except Exception:
        pass
    try:
        import online_buffer
        online_buffer.cleanup_online_cache(protected_paths=active_paths)
    except Exception:
        pass


def _estimate_result_bytes(res):
    """估算 BufferResult 占用的内存字节数，用于会话内存预算 LRU 淘汰。"""
    total = 0
    try:
        if getattr(res, 't', None) is not None and hasattr(res.t, 'nbytes'):
            total += int(res.t.nbytes)
        for ax_sigs in (getattr(res, 'axes', None) or {}).values():
            for sig in ax_sigs.values():
                v = getattr(sig, 'v', None)
                if v is not None and hasattr(v, 'nbytes'):
                    total += int(v.nbytes)
        ts = getattr(res, 'time_strings', None)
        if isinstance(ts, list):
            total += len(ts) * 72
    except Exception:
        pass
    return total


def _run_disk_cleanup_async(removed_items, active_paths, do_sweep):
    """在锁外后台线程执行磁盘清理，避免阻塞 SESSIONS_LOCK。"""
    def _worker():
        for rv in removed_items:
            _remove_upload_file(rv, active_paths=active_paths)
        if do_sweep:
            _sweep_orphan_uploads(active_paths, max_age=SESSION_TTL)
            _sweep_download_caches(active_paths)
    if removed_items or do_sweep:
        threading.Thread(target=_worker, name='spot-disk-cleanup', daemon=True).start()


def _cleanup_sessions_locked():
    global _LAST_SWEEP
    now = time.time()
    removed = []
    dead = [k for k, v in SESSIONS.items() if now - v['created'] > SESSION_TTL]
    for k in dead:
        removed.append(SESSIONS.pop(k, None))
    if len(SESSIONS) > MAX_SESSIONS:
        overflow = len(SESSIONS) - MAX_SESSIONS
        oldest = sorted(SESSIONS.items(), key=lambda kv: kv[1]['created'])[:overflow]
        for k, _ in oldest:
            removed.append(SESSIONS.pop(k, None))
    # 内存预算控制：至少保留最近 2 个会话，其余按 LRU 淘汰直到低于上限
    max_bytes = max(128, MAX_SESSION_MEM_MB) * 1024 * 1024
    total_bytes = sum(int(v.get('mem_bytes', 0)) for v in SESSIONS.values())
    if total_bytes > max_bytes and len(SESSIONS) > 2:
        for k, _ in sorted(SESSIONS.items(), key=lambda kv: kv[1]['created']):
            if total_bytes <= max_bytes or len(SESSIONS) <= 2:
                break
            ev = SESSIONS.pop(k, None)
            if ev is not None:
                total_bytes -= int(ev.get('mem_bytes', 0))
                removed.append(ev)
    active_paths = {
        os.path.abspath(v['path'])
        for v in SESSIONS.values()
        if v.get('path')
    }
    do_sweep = False
    if now - _LAST_SWEEP >= _SWEEP_INTERVAL:
        _LAST_SWEEP = now
        do_sweep = True
    return removed, active_paths, do_sweep


# 服务启动时清理上次遗留的 _uploads 孤儿文件及过期下载缓存
_sweep_orphan_uploads(set(), max_age=0)
_sweep_download_caches(set())


def _get_session(sid):
    with SESSIONS_LOCK:
        removed, active_paths, do_sweep = _cleanup_sessions_locked()
        s = SESSIONS.get(sid)
        if s is not None:
            s['created'] = time.time()     # 续期
    _run_disk_cleanup_async(removed, active_paths, do_sweep)
    if s is None:
        raise HTTPException(404, '会话不存在或已过期，请重新上传文件')
    return s


def _sig_to_json(sig):
    """信号元信息（不含数据）"""
    meta = dict(sig.meta or {})
    n = len(sig.v) if sig.v is not None else 0
    is_bits = False
    changed = False
    if isinstance(sig.v, np.ndarray) and sig.v.dtype.kind in 'fiu' and n:
        try:
            finite = sig.v[np.isfinite(sig.v)]
            if len(finite):
                is_bits = bool(finite.min() >= 0 and finite.max() <= 1)
                changed = bool(float(finite.max() - finite.min()) > 1e-12)
        except Exception:
            is_bits = False
    elif isinstance(sig.v, np.ndarray) and n:
        try:
            changed = len(set(str(x) for x in sig.v)) > 1
        except Exception:
            changed = False
    # 触发放：只有故障位才判断
    triggered = False
    if meta.get('code') and meta.get('level') and isinstance(sig.v, np.ndarray) \
            and sig.v.dtype.kind in 'fiu' and n:
        triggered = bool(np.any(sig.v > 0))

    return {
        'key': sig.key,
        'label': sig.label,
        'unit': sig.unit,
        'group': sig.group,
        'source': sig.source,
        'n': n,
        'isBit': is_bits,
        'changed': changed,
        'bit': meta.get('bit'),
        'parent': meta.get('parent'),
        'code': meta.get('code'),
        'level': meta.get('level'),
        'segment': meta.get('segment'),
        'triggered': triggered,
        # 该故障位所属段(L/H)在记录期内是否真有对应帧；
        # False = 恒为0属「无数据」，不是「无故障」
        'observed': meta.get('observed'),
        'tripMax': meta.get('tripMax'),
        'note': meta.get('note'),
    }


def _is_numeric(sig):
    return (isinstance(sig.v, np.ndarray)
            and sig.v.dtype.kind in 'fiu'
            and len(sig.v) > 0)


# ============================================================
# 静态资源与首页
# ============================================================
if os.path.isdir(STATIC_DIR):
    app.mount('/static', StaticFiles(directory=STATIC_DIR), name='static')


# ---- 图标：浏览器 favicon 与页面 logo 都取 resources/icons ----
def _icon_response(filename, media_type):
    p = paths.icon_path(filename)
    if not os.path.isfile(p):
        raise HTTPException(404, '缺少图标: resources/icons/%s' % filename)
    return FileResponse(
        p,
        media_type=media_type,
        headers={'Cache-Control': 'public, max-age=604800'},
    )


@app.get('/favicon.ico', include_in_schema=False)
def favicon():
    return _icon_response('SPOT.ico', 'image/x-icon')


@app.get('/logo.png', include_in_schema=False)
def logo_png():
    return _icon_response('SPOT.png', 'image/png')


def _render_html_with_mtime(filename):
    import re
    p = os.path.join(WEB_DIR, filename)
    if not os.path.isfile(p):
        return HTMLResponse('<h1>缺少 web/%s</h1>' % filename, status_code=500)
    with open(p, 'r', encoding='utf-8') as f:
        html = f.read()

    def _repl(m):
        attr, path_part = m.group(1), m.group(2)
        if 'vendor/' in path_part:
            return m.group(0)
        rel = path_part[len('/static/'):]
        fp = os.path.join(STATIC_DIR, *rel.split('/'))
        ver = int(os.path.getmtime(fp)) if os.path.isfile(fp) else 0
        return '%s="%s?v=%d"' % (attr, path_part, ver)

    html = re.sub(r'(src|href)="(/static/[^"?]+\.(?:js|css))(?:\?v=[^"]*)?"', _repl, html)

    # 图标也带版本号：浏览器会把「这个地址没有图标」缓存住，地址不变就一直不显示
    for attr_name, url, icon_file in (('href', '/favicon.ico', 'SPOT.ico'),
                                      ('href', '/logo.png', 'SPOT.png'),
                                      ('src', '/logo.png', 'SPOT.png')):
        fp = paths.icon_path(icon_file)
        if not os.path.isfile(fp):
            continue
        ver = int(os.path.getmtime(fp))
        html = re.sub(r'%s="%s(?:\?v=\d+)?"' % (attr_name, re.escape(url)),
                      '%s="%s?v=%d"' % (attr_name, url, ver), html)

    # 版本徽标以 paths.APP_VERSION 为准，避免发版时漏改 HTML 里写死的版本号
    html = re.sub(r'(id="appVersion"[^>]*>)v\d+(?:\.\d+)+(<)',
                  lambda m: m.group(1) + paths.APP_VERSION + m.group(2), html)
    # Git 提交号：取不到就留空，CSS 的 :empty 会把它整块隐藏
    if paths.APP_COMMIT:
        html = re.sub(r'(id="appCommit"[^>]*>)(?:[^<]*)(<)',
                      lambda m: m.group(1) + paths.APP_COMMIT + m.group(2), html)
    return HTMLResponse(html)


@app.get('/login', response_class=HTMLResponse)
def login_page(request: Request, next: str | None = None):
    if _is_authenticated(request):
        return RedirectResponse(url=_safe_next(next), status_code=302)
    return _render_html_with_mtime('login.html')


class LoginReq(BaseModel):
    password: str


@app.post('/api/login')
def login(request: Request, req: LoginReq):
    ip = (request.client.host if request.client else '') or 'local'
    now = time.time()
    with AUTH_LOCK:
        rec = _LOGIN_FAILS.get(ip)
        if rec and now < rec[1]:
            wait_s = max(1, int(math.ceil(rec[1] - now)))
            raise HTTPException(429, '登录尝试过于频繁，请 %d 秒后再试' % wait_s)
    pwd = req.password or ''
    if not hmac.compare_digest(pwd, AUTH_PASSWORD):
        with AUTH_LOCK:
            cnt = (_LOGIN_FAILS.get(ip, [0, 0.0])[0]) + 1
            lock_until = (now + min(60.0, float(2 ** (cnt - 4)))) if cnt >= 5 else 0.0
            _LOGIN_FAILS[ip] = [cnt, lock_until]
        raise HTTPException(401, '密码错误，请重试')
    token = secrets.token_urlsafe(32)
    fp = _pwd_fingerprint()
    with AUTH_LOCK:
        _LOGIN_FAILS.pop(ip, None)
        _cleanup_auth_tokens_locked(now)
        AUTH_TOKENS[token] = {'ts': now, 'pfp': fp}
        _save_auth_tokens_locked()
    resp = JSONResponse({'ok': True})
    resp.set_cookie(
        key=AUTH_COOKIE_NAME,
        value=token,
        max_age=AUTH_TTL,
        httponly=True,
        samesite='lax',
        path='/',
    )
    return resp


@app.post('/api/logout')
def logout(request: Request):
    tok = request.cookies.get(AUTH_COOKIE_NAME)
    if tok:
        with AUTH_LOCK:
            if AUTH_TOKENS.pop(tok, None) is not None:
                _save_auth_tokens_locked()
    resp = JSONResponse({'ok': True})
    resp.delete_cookie(key=AUTH_COOKIE_NAME, path='/')
    return resp


@app.get('/', response_class=HTMLResponse)
def index():
    return _render_html_with_mtime('index.html')


@app.get('/config', response_class=HTMLResponse)
def config_page():
    return _render_html_with_mtime('config.html')


# ============================================================
# 上传 / 解码
# ============================================================
def _decode_and_register(path, display_name, mapping_config=None, vendor=None):
    """解码并把结果登记为会话（先在锁外解码，再持锁注册并执行 LRU 清理）"""
    try:
        res = decode_sec(path, mapping_config=mapping_config, vendor=vendor)
    except Exception as exc:
        logging.exception('解码 Buffer 文件失败: %s', display_name)
        raise HTTPException(500, '解码失败（%s）' % type(exc).__name__)

    sid = uuid.uuid4().hex[:16]
    mem_bytes = _estimate_result_bytes(res)
    with SESSIONS_LOCK:
        SESSIONS[sid] = {
            'result': res,
            'path': path,
            'name': display_name,
            'created': time.time(),
            'mem_bytes': mem_bytes,
            '_lock': threading.RLock(),
        }
        removed, active_paths, do_sweep = _cleanup_sessions_locked()
    _run_disk_cleanup_async(removed, active_paths, do_sweep)
    return sid, res


def _overview(res, sid, name):
    meta = res.meta
    n_sig = sum(len(res.axes.get(a, {})) for a in (1, 2, 3))
    dur = float(res.t[-1] - res.t[0]) if len(res.t) else 0.0
    groups = {1: {}, 2: {}, 3: {}}
    for a in (1, 2, 3):
        for k, s in res.axes.get(a, {}).items():
            g = s.group
            d = groups[a].setdefault(g, {'total': 0, 'triggered': 0})
            d['total'] += 1
            if (s.meta or {}).get('code') and _is_numeric(s):
                if np.any(s.v > 0):
                    d['triggered'] += 1

    ep = meta.get('error_point')
    ti = resolve_trigger_index(meta, len(res.t))
    trig_t = None
    if ti is not None and np.isfinite(res.t[ti]):
        trig_t = float(res.t[ti])

    return {
        'sessionId': sid,
        'fileName': name,
        'mappingConfig': meta.get('mapping_config', paths.DEFAULT_MAPPING_NAME),
        'meta': {
            'source': meta.get('source', 'sec'),
            'header': meta.get('header', ''),
            'trigger': meta.get('trigger', ''),
            'errorPoint': ep,
            'triggerTime': trig_t,
            'totalLines': meta.get('total_lines'),
            'rowBytes': meta.get('row_bytes'),
            'nChannels': meta.get('n_channels'),
            'duration': dur,
            'nRows': int(len(res.t)),
            'placeholderRows': meta.get('placeholder_rows', []),
        },
        'pitchSignalCount': n_sig,
        'signalCounts': {a: len(res.axes.get(a, {})) for a in (1, 2, 3)},
        'groupCounts': groups,
        'eventCount': len(res.events),
        # 各轴故障字段的帧覆盖情况：hasH=False 表示 H 段 12 位属无数据
        'pfuCoverage': meta.get('pfu_coverage', {}),
        'warnings': res.warnings,
    }


@app.post('/api/upload')
async def upload(file: UploadFile = File(...), mapping: str | None = Form(None)):
    name = file.filename or 'upload.sec'
    low = name.lower()
    if not low.endswith(('.sec', '.csv', '.parquet')):
        raise HTTPException(400, '请上传 .sec、主控 buffer 解密 .csv 或高频 .parquet 文件')

    sid_tmp = uuid.uuid4().hex[:8]
    safe = ''.join(c for c in name if c.isalnum() or c in '._-')[:80]
    dst = os.path.join(UPLOAD_DIR, '%s_%s' % (sid_tmp, safe))

    total = 0
    try:
        with open(dst, 'wb') as f:
            while True:
                chunk = await file.read(1024 * 1024)
                if not chunk:
                    break
                total += len(chunk)
                if total > MAX_UPLOAD_MB * 1024 * 1024:
                    f.close()
                    os.remove(dst)
                    raise HTTPException(
                        413, '文件过大 (>%d MB)' % MAX_UPLOAD_MB)
                f.write(chunk)
    except Exception:
        if os.path.isfile(dst):
            try:
                os.remove(dst)
            except Exception:
                pass
        raise
    finally:
        await file.close()

    # CSV 只接受「主控 buffer 解密宽表」（首列 Timestamp），避免把普通表格当数据解析
    if low.endswith('.csv'):
        import csv_source
        if not csv_source.is_buffer_csv(dst):
            try:
                os.remove(dst)
            except Exception:
                pass
            raise HTTPException(
                400, 'CSV 格式不支持：需要主控 buffer 解密宽表（首列为 Timestamp）')

    try:
        sid, res = await run_in_threadpool(
            _decode_and_register, dst, name, mapping_config=mapping)
    except Exception:
        if os.path.isfile(dst):
            try:
                os.remove(dst)
            except Exception:
                pass
        raise
    return JSONResponse(_overview(res, sid, name))


# ============================================================
# 在线 Buffer 获取（D2X 索引查询 + FTP 下载）
# ============================================================
class OnlineQueryReq(BaseModel):
    startDate: str
    endDate: str
    platform: str = ''
    fault: str = '变桨'
    excludeFault: str = '润滑'
    faultMode: str = 'or'
    farm: str = ''


class OnlineOpenReq(BaseModel):
    month: str
    platform: str
    timesFault: str
    farm: str
    filename: str
    mapping: str | None = None


@app.get('/api/online/platforms')
async def online_platforms():
    import online_buffer
    return await run_in_threadpool(online_buffer.fetch_platforms)


@app.post('/api/online/query')
async def online_query(req: OnlineQueryReq):
    import online_buffer
    try:
        res = await run_in_threadpool(
            online_buffer.query_pitch_buffers,
            req.startDate, req.endDate,
            req.platform, req.fault, req.farm,
            req.excludeFault, req.faultMode,
        )
        return JSONResponse(res)
    except online_buffer.OnlineBufferError as exc:
        raise HTTPException(exc.status_code, str(exc))


@app.get('/api/online/cache')
def online_cache_status():
    import online_buffer
    prot = _active_session_paths()
    return JSONResponse(online_buffer.get_online_cache_stats(protected_paths=prot))


class CacheClearReq(BaseModel):
    mode: str = 'all'       # 'all' | 'expired'
    farmId: str = ''
    filename: str = ''


@app.post('/api/online/cache/clear')
def online_cache_clear(req: CacheClearReq | None = None):
    import online_buffer
    prot = _active_session_paths()
    mode = req.mode if req is not None else 'all'
    res = online_buffer.clear_online_cache(protected_paths=prot, mode=mode)
    res['stats'] = online_buffer.get_online_cache_stats(protected_paths=prot)
    return JSONResponse(res)


@app.post('/api/online/open')
async def online_open(req: OnlineOpenReq):
    import online_buffer
    try:
        local_path, file_size, cached = await run_in_threadpool(
            online_buffer.download_buffer_from_ftp,
            req.month, req.platform, req.timesFault, req.farm, req.filename,
        )
    except online_buffer.OnlineBufferError as exc:
        raise HTTPException(exc.status_code, str(exc))

    if req.filename.lower().endswith('.csv'):
        import csv_source
        if not csv_source.is_buffer_csv(local_path):
            raise HTTPException(
                400, 'CSV 格式不支持：需要主控 buffer 解密宽表（首列为 Timestamp）')

    sid, res = await run_in_threadpool(
        _decode_and_register, local_path, req.filename, mapping_config=req.mapping)
    ov = _overview(res, sid, req.filename)
    ov['onlineSource'] = {
        'ftpPath': '%s/%s/%s/%s/%s/%s' % (
            online_buffer._cfg()['ftp_root'].rstrip('/'),
            req.month, req.platform, req.timesFault, req.farm, req.filename,
        ),
        'fileSize': file_size,
        'cached': cached,
    }
    return JSONResponse(ov)


# ============================================================
# 高频文件（HF）获取（D2X showFarmNums / 完整度 / 旧新双链路 FTP）
# ============================================================
class HFFarmsReq(BaseModel):
    userId: str = ''


class HFCompletenessReq(BaseModel):
    userId: str = ''
    farmId: str
    startDate: str
    endDate: str


class HFHoursReq(BaseModel):
    userId: str = ''
    farmId: str
    wtId: str
    startDate: str
    endDate: str


class HFParseNameReq(BaseModel):
    text: str


class HFFetchReq(BaseModel):
    userId: str = ''
    mode: str = 'new'             # 'new' (整小时新网关，默认) | 'legacy' (10分钟/整小时)
    farmId: str = ''
    wtId: str = ''
    day: str = ''
    hour: str = ''
    rangeIdx: int | None = None   # 0~5 为 10 分钟段，None 为整小时
    filename: str = ''            # 若填写则按文件名解析参数
    hours: list[dict] | None = None  # 批量模式：[{"day":"2026-05-15","hour":"12"}, ...]


@app.post('/api/hf/farms')
async def hf_farms(req: HFFarmsReq | None = None):
    import hf_data
    try:
        uid = req.userId if req is not None else ''
        res = await run_in_threadpool(hf_data.fetch_farms, uid)
        res['parquetEngine'] = hf_data.parquet_engine_available()
        return JSONResponse(res)
    except hf_data.HFDataError as exc:
        raise HTTPException(exc.status_code, str(exc))
    except Exception as exc:
        logging.getLogger(__name__).exception('HF farms 接口异常')
        raise HTTPException(502, '加载风场列表异常: %s' % exc)


@app.post('/api/hf/completeness')
async def hf_completeness(req: HFCompletenessReq):
    import hf_data
    try:
        res = await run_in_threadpool(
            hf_data.fetch_completeness, req.userId, req.farmId, req.startDate, req.endDate)
        return JSONResponse(res)
    except hf_data.HFDataError as exc:
        raise HTTPException(exc.status_code, str(exc))
    except Exception as exc:
        logging.getLogger(__name__).exception('HF completeness 接口异常')
        raise HTTPException(502, '查询风场机组与完整度异常: %s' % exc)


@app.post('/api/hf/hours')
async def hf_hours(req: HFHoursReq):
    import hf_data
    try:
        res = await run_in_threadpool(
            hf_data.fetch_hour_list, req.userId, req.farmId, req.wtId, req.startDate, req.endDate)
        return JSONResponse(res)
    except hf_data.HFDataError as exc:
        raise HTTPException(exc.status_code, str(exc))
    except Exception as exc:
        logging.getLogger(__name__).exception('HF hours 接口异常')
        raise HTTPException(502, '查询可用小时列表异常: %s' % exc)


@app.post('/api/hf/parse_name')
def hf_parse_name(req: HFParseNameReq):
    import hf_data
    try:
        return JSONResponse(hf_data.parse_hf_filename(req.text))
    except hf_data.HFDataError as exc:
        raise HTTPException(exc.status_code, str(exc))


@app.post('/api/hf/fetch')
async def hf_fetch(req: HFFetchReq):
    import hf_data
    mode = 'legacy' if str(req.mode or '').strip().lower() == 'legacy' else 'new'
    try:
        all_files = []
        errors = []
        if req.hours:
            if len(req.hours) > 24:
                raise hf_data.HFDataError('单次批量下载最多支持 24 个小时文件', 400)
            valid_items = []
            for item in req.hours:
                d_s = str((item or {}).get('day') or '').strip()
                h_s = str((item or {}).get('hour') or '').strip()
                if d_s and h_s != '':
                    valid_items.append((d_s, h_s))
            sem = asyncio.Semaphore(4)

            async def _fetch_one(d_s, h_s):
                async with sem:
                    try:
                        if mode == 'new':
                            got = await run_in_threadpool(
                                hf_data.fetch_hf_new_hour, req.userId, req.farmId, req.wtId, d_s, h_s)
                        else:
                            t_st, t_ed = hf_data.build_time_window(d_s, h_s, None)
                            got = await run_in_threadpool(
                                hf_data.fetch_hf_legacy, req.userId, req.farmId, req.wtId, t_st, t_ed)
                        return got, None
                    except hf_data.HFDataError as exc:
                        return [], '%s %s时: %s' % (d_s, str(h_s).zfill(2), exc)

            batch_res = await asyncio.gather(*(_fetch_one(d_s, h_s) for d_s, h_s in valid_items))
            for got, err_msg in batch_res:
                if got:
                    all_files.extend(got)
                if err_msg:
                    errors.append(err_msg)
            if not all_files and errors:
                raise hf_data.HFDataError('；'.join(errors[:3]), 502)
        elif (req.filename or '').strip():
            parsed = hf_data.parse_hf_filename(req.filename)
            if mode == 'new':
                all_files = await run_in_threadpool(
                    hf_data.fetch_hf_new_hour,
                    req.userId, parsed['farmId'], parsed['wtId'], parsed['day'], parsed['hour'])
            else:
                all_files = await run_in_threadpool(
                    hf_data.fetch_hf_legacy,
                    req.userId, parsed['farmId'], parsed['wtId'], parsed['timeStart'], parsed['timeEnd'])
        else:
            if mode == 'new':
                all_files = await run_in_threadpool(
                    hf_data.fetch_hf_new_hour,
                    req.userId, req.farmId, req.wtId, req.day, req.hour)
            else:
                t_st, t_ed = hf_data.build_time_window(req.day, req.hour, req.rangeIdx)
                all_files = await run_in_threadpool(
                    hf_data.fetch_hf_legacy,
                    req.userId, req.farmId, req.wtId, t_st, t_ed)

        return JSONResponse({
            'ok': True,
            'mode': mode,
            'files': all_files,
            'errors': errors,
            'parquetEngine': hf_data.parquet_engine_available(),
        })
    except hf_data.HFDataError as exc:
        raise HTTPException(exc.status_code, str(exc))
    except Exception as exc:
        logging.getLogger(__name__).exception('HF fetch 接口异常')
        raise HTTPException(502, '获取高频文件异常: %s' % exc)


class HFOpenReq(BaseModel):
    farmId: str
    filename: str
    mapping: str | None = None


@app.post('/api/hf/open')
async def hf_open_cached(req: HFOpenReq):
    """解码已缓存的 HF .parquet 文件并注册为绘图会话。"""
    import hf_data
    try:
        fpath = hf_data.resolve_cached_hf_file(req.farmId, req.filename)
    except hf_data.HFDataError as exc:
        raise HTTPException(exc.status_code, str(exc))
    sid, res = await run_in_threadpool(
        _decode_and_register, fpath, req.filename, mapping_config=req.mapping)
    ov = _overview(res, sid, req.filename)
    ov['hfSource'] = {
        'farmId': req.farmId,
        'filename': req.filename,
        'fileSize': int(os.path.getsize(fpath)),
        'downloadUrl': '/api/hf/file/%s/%s' % (
            urllib.parse.quote(req.farmId, safe=''),
            urllib.parse.quote(req.filename, safe=''),
        ),
    }
    return JSONResponse(ov)


@app.get('/api/hf/cache')
def hf_cache_list():
    import hf_data
    prot = _active_session_paths()
    stats = hf_data.get_hf_cache_stats(protected_paths=prot)
    stats['parquetEngine'] = hf_data.parquet_engine_available()
    return JSONResponse(stats)


@app.post('/api/hf/cache/clear')
def hf_cache_clear(req: CacheClearReq | None = None):
    import hf_data
    prot = _active_session_paths()
    try:
        if req is not None and (req.farmId or '').strip() and (req.filename or '').strip():
            res = hf_data.delete_cached_hf_file(req.farmId.strip(), req.filename.strip(), protected_paths=prot)
        else:
            mode = req.mode if req is not None else 'all'
            res = hf_data.clear_hf_cache(protected_paths=prot, mode=mode)
    except hf_data.HFDataError as exc:
        raise HTTPException(exc.status_code, str(exc))
    res['stats'] = hf_data.get_hf_cache_stats(protected_paths=prot)
    return JSONResponse(res)


@app.get('/api/hf/file/{farm_id}/{filename}')
def hf_download_file(farm_id: str, filename: str):
    import hf_data
    try:
        fpath = hf_data.resolve_cached_hf_file(farm_id, filename)
    except hf_data.HFDataError as exc:
        raise HTTPException(exc.status_code, str(exc))
    ascii_fb = ''.join(ch if (32 <= ord(ch) < 127 and ch not in '"\\\r\n;') else '_' for ch in filename).strip() or 'hf_data.parquet'
    encoded = urllib.parse.quote(filename, safe='')
    return FileResponse(
        fpath,
        media_type='application/octet-stream',
        headers={'Content-Disposition': f'attachment; filename="{ascii_fb}"; filename*=UTF-8\'\'{encoded}'},
    )


class ReloadReq(BaseModel):
    mapping: str | None = None
    vendor: str | dict | None = None


@app.post('/api/reload/{sid}')
def reload_session(sid: str, req: ReloadReq):
    """使用新的映射配置或驱动器供应商重新解码当前会话的原始文件"""
    s = _get_session(sid)
    p = s['path']
    if not os.path.isfile(p):
        raise HTTPException(404, '原始文件已不可用')
    new_sid, res = _decode_and_register(
        p, s['name'], mapping_config=req.mapping, vendor=req.vendor)
    if new_sid != sid:
        with SESSIONS_LOCK:
            old = SESSIONS.pop(sid, None)
            active_paths = {
                os.path.abspath(v['path'])
                for v in SESSIONS.values()
                if v.get('path')
            }
            if old is not None:
                _remove_upload_file(old, active_paths=active_paths)
    return JSONResponse(_overview(res, new_sid, s['name']))


# ============================================================
# 会话概览 / 信号清单 / 事件
# ============================================================
@app.get('/api/session/{sid}')
def session_info(sid: str):
    s = _get_session(sid)
    return JSONResponse(_overview(s['result'], sid, s['name']))


@app.delete('/api/session/{sid}')
def close_session(sid: str):
    """关闭并释放指定文件会话及其临时上传文件"""
    with SESSIONS_LOCK:
        old = SESSIONS.pop(sid, None)
        active_paths = {
            os.path.abspath(v['path'])
            for v in SESSIONS.values()
            if v.get('path')
        }
        if old is not None:
            _remove_upload_file(old, active_paths=active_paths)
    return {'ok': True, 'closed': old is not None}


@app.get('/api/mappings')
def list_mappings():
    """列出所有可用的映射配置文件"""
    return {
        'default': paths.DEFAULT_MAPPING_NAME,
        'mappings': paths.list_mapping_configs(),
    }


def _safe_mapping_name(name: str) -> str:
    import re
    clean = (name or '').strip()
    if not re.fullmatch(r'[A-Za-z0-9_-]{1,64}', clean):
        raise HTTPException(400, '配置名仅允许字母、数字、下划线和短横线（1~64字符）')
    return clean


@app.get('/api/mappings/meta')
def mapping_meta():
    """返回配置编辑器所需的可用分组、位表与枚举表"""
    bit_tables = []
    for name in sorted(BM.BIT_TABLES.keys()):
        title, sub, _w = BTI.TABLE_META.get(name, (name, '', 16))
        bit_tables.append({
            'id': name,
            'label': ('%s · %s' % (title, sub)) if sub else title,
            'short': True,
        })
    return {
        # groups 为内置默认分组，供「新建配置」时填充；已载入的配置以其
        # 自身的 groups 为准（见 /config 的分组定义卡片）
        'groups': [{'id': g['id'], 'label': g['label']} for g in BM.DEFAULT_GROUPS],
        'bitTables': bit_tables,
        'enumTables': sorted(BM.ENUM_TABLES.keys()),
    }


@app.get('/api/mappings/{name}')
def get_mapping(name: str):
    clean = _safe_mapping_name(name)
    p = os.path.join(paths.MAPPINGS_DIR, clean + '.json')
    if not os.path.isfile(p):
        raise HTTPException(404, '配置不存在: %s' % clean)
    with open(p, 'r', encoding='utf-8') as f:
        data = json.load(f)
    return JSONResponse(data)


class CheckSampleReq(BaseModel):
    sampleName: str | None = None
    config: dict


@app.post('/api/mappings/check_sample')
def check_mapping_against_sample(req: CheckSampleReq):
    """用样本文件头通道快速检查配置覆盖情况"""
    from buffer_decoder import read_sec_raw
    sname = req.sampleName
    if not sname and os.path.isdir(paths.SAMPLES_DIR):
        secs = sorted(f for f in os.listdir(paths.SAMPLES_DIR) if f.lower().endswith('.sec'))
        sname = secs[0] if secs else None
    if not sname:
        raise HTTPException(404, 'samples 目录下没有可用的 .sec 样本文件')
    safe_sname = os.path.basename(str(sname).strip())
    if not safe_sname or safe_sname != str(sname).strip() or '..' in safe_sname:
        raise HTTPException(400, '非法样本文件名')
    samples_root = os.path.abspath(paths.SAMPLES_DIR)
    sp = os.path.abspath(os.path.join(samples_root, safe_sname))
    if os.path.commonpath([samples_root, sp]) != samples_root or not os.path.isfile(sp):
        raise HTTPException(404, '样本不存在: %s' % safe_sname)
    sname = safe_sname

    cols, meta = read_sec_raw(sp)
    codes = set(meta.get('codes', cols.keys()))
    cat = BM.build_catalog(list(codes), req.config)
    matched_keys = sorted({item['key'] for item in cat if not item['key'].startswith('PFU32_')})

    expected_keys = []
    for spec in req.config.get('axis_signals', []):
        tmpl = (spec.get('key_template') or '').strip()
        if not tmpl:
            continue
        for ax in (1, 2, 3):
            expected_keys.append(tmpl.format(axis=ax, ai=ax - 1, axis_suffix='' if ax == 1 else str(ax)))
    for spec in req.config.get('global_signals', []):
        if spec.get('key'):
            expected_keys.append(spec['key'])
    for spec in req.config.get('其他', req.config.get('other', [])):
        if spec.get('axis') == 'per_axis':
            tmpl = (spec.get('key_template') or '').strip()
            if not tmpl:
                continue
            for ax in (1, 2, 3):
                expected_keys.append(tmpl.format(axis=ax, ai=ax - 1, axis_suffix='' if ax == 1 else str(ax)))
        elif spec.get('key'):
            expected_keys.append(spec['key'])

    missing = [k for k in expected_keys if k not in codes]
    return {
        'sampleName': sname,
        'totalChannels': len(codes),
        'catalogCount': len(cat),
        'matchedKeys': matched_keys,
        'missingKeys': missing,
        'allSampleChannels': sorted(codes),
    }


class SaveMappingReq(BaseModel):
    config: dict


@app.post('/api/mappings/{name}')
def save_mapping(name: str, req: SaveMappingReq):
    clean = _safe_mapping_name(name)
    cfg = req.config
    if not isinstance(cfg, dict):
        raise HTTPException(400, '配置内容必须是 JSON 对象')
    if not isinstance(cfg.get('axis_signals', []), list):
        raise HTTPException(400, 'axis_signals 必须是列表')
    if not isinstance(cfg.get('global_signals', []), list):
        raise HTTPException(400, 'global_signals 必须是列表')
    if not isinstance(cfg.get('fault_word_channels', {}), dict):
        raise HTTPException(400, 'fault_word_channels 必须是对象')
    other_val = cfg.get('其他', cfg.get('other', []))
    if not isinstance(other_val, list):
        raise HTTPException(400, '其他 必须是列表')

    cfg = dict(cfg)
    cfg['name'] = clean
    os.makedirs(paths.MAPPINGS_DIR, exist_ok=True)
    p = os.path.join(paths.MAPPINGS_DIR, clean + '.json')
    tmp_p = '%s.tmp.%s' % (p, uuid.uuid4().hex[:6])
    with MAPPINGS_LOCK:
        try:
            with open(tmp_p, 'w', encoding='utf-8') as f:
                json.dump(cfg, f, ensure_ascii=False, indent=2)
            os.replace(tmp_p, p)
        except Exception:
            if os.path.isfile(tmp_p):
                try:
                    os.remove(tmp_p)
                except Exception:
                    pass
            raise
    return {
        'ok': True,
        'name': clean,
        'mappings': paths.list_mapping_configs(),
    }


@app.delete('/api/mappings/{name}')
def delete_mapping(name: str):
    clean = _safe_mapping_name(name)
    if clean == paths.DEFAULT_MAPPING_NAME:
        raise HTTPException(400, '默认配置 %s 不允许删除' % clean)
    p = os.path.join(paths.MAPPINGS_DIR, clean + '.json')
    with MAPPINGS_LOCK:
        if not os.path.isfile(p):
            raise HTTPException(404, '配置不存在: %s' % clean)
        os.remove(p)
    return {
        'ok': True,
        'deleted': clean,
        'mappings': paths.list_mapping_configs(),
    }


class VendorFaultSaveReq(BaseModel):
    name: str
    frame_mode: str = 'l30'
    bits: list[dict]
    frames: dict | None = None


@app.get('/api/vendor_faults')
def list_vendor_faults():
    """列出所有驱动器故障字供应商协议配置"""
    return {'vendors': VF.list_vendor_specs()}


@app.get('/api/vendor_faults/{key}')
def get_vendor_faults(key: str):
    spec = VF.export_vendor_spec(key)
    if spec is None:
        raise HTTPException(404, '供应商故障字配置不存在: %s' % key)
    return spec


@app.post('/api/vendor_faults/{key}')
def save_vendor_faults(key: str, req: VendorFaultSaveReq):
    try:
        spec = VF.save_vendor_spec(key, req.name, req.frame_mode, req.bits, frames=req.frames)
    except ValueError as e:
        raise HTTPException(400, str(e))
    return {'ok': True, 'spec': spec, 'vendors': VF.list_vendor_specs()}


@app.delete('/api/vendor_faults/{key}')
def reset_vendor_faults(key: str):
    spec = VF.reset_vendor_spec(key)
    return {'ok': True, 'spec': spec, 'vendors': VF.list_vendor_specs()}


# ---------------- 状态字 / 控制字位表（可编辑） ----------------

class BitTableSaveReq(BaseModel):
    rows: list[dict]


@app.get('/api/bit_tables')
def list_bit_tables():
    """列出全部位表 / 枚举表摘要"""
    return {'tables': BTI.list_tables()}


@app.get('/api/bit_tables/{name}')
def get_bit_table(name: str):
    tbl = BTI.get_table(name)
    if tbl is None:
        raise HTTPException(404, '位表不存在: %s' % name)
    return tbl


@app.post('/api/bit_tables/{name}')
def save_bit_table(name: str, req: BitTableSaveReq):
    try:
        tbl = BTI.save_table(name, req.rows)
    except ValueError as e:
        raise HTTPException(400, str(e))
    if tbl is None:
        raise HTTPException(404, '位表不存在: %s' % name)
    return {'ok': True, 'table': tbl, 'tables': BTI.list_tables()}


@app.delete('/api/bit_tables/{name}')
def reset_bit_table(name: str):
    tbl = BTI.reset_table(name)
    if tbl is None:
        raise HTTPException(404, '位表不存在: %s' % name)
    return {'ok': True, 'table': tbl, 'tables': BTI.list_tables()}


@app.get('/api/signals/{sid}')
def signals(sid: str):
    """返回三轴+主控的信号清单（按 group 分组）"""
    s = _get_session(sid)
    res = s['result']

    # 分组顺序与显示名取自本次解码所用的映射配置（支持在 /config 自定义）
    try:
        _cfg = BM.load_mapping_config(res.meta.get('mapping_config') or None)
    except Exception:
        _cfg = None
    axis_order = BM.group_ids(_cfg, 'axis')
    glob_order = BM.group_ids(_cfg, 'global')
    group_labels = BM.group_labels(_cfg)
    # 信号里出现但配置未列出的分组补在后面，避免分组被「吞掉」
    present = set()
    for _ax in (1, 2, 3, 0):
        for _sig in res.axes.get(_ax, {}).values():
            present.add(_sig.group)
    axes_out = []
    for axis in (1, 2, 3, 0):
        sigs = res.axes.get(axis, {})
        if not sigs:
            continue
        by_group = {}
        for k, sig in sigs.items():
            by_group.setdefault(sig.group, []).append(_sig_to_json(sig))

        base = glob_order if axis == 0 else axis_order
        order = [g for g in base if g in by_group] + sorted(set(by_group) - set(base))
        groups = []
        for g in order:
            lst = by_group.get(g, [])
            if not lst:
                continue
            if g == 'fault':
                lst.sort(key=lambda x: x['key'])
            elif g == 'state':
                def _state_rank(x):
                    k = x['key']
                    if k.startswith('guPit_StatWord'):
                        return (0, k)
                    if 'Status1' in k:
                        return (1, k)
                    if 'Status2' in k:
                        return (2, k)
                    if 'Status3' in k and not k.endswith('_manufacture'):
                        return (3, k)
                    if k.endswith('_manufacture'):
                        return (4, k)
                    if 'SwitchDeviceState' in k:
                        return (99, k)
                    return (10, k)
                lst.sort(key=_state_rank)
            elif g == 'ctrl':
                def _ctrl_rank(x):
                    k = x['key']
                    if 'CtrlWord1' in k:
                        return (1, k)
                    if 'CtrlWord2' in k:
                        return (2, k)
                    if 'CtrlWord3' in k:
                        return (3, k)
                    return (10, k)
                lst.sort(key=_ctrl_rank)
            item = {
                'group': g,
                'groupLabel': group_labels.get(g, BM.GROUP_LABEL.get(g, g)),
                'signals': lst,
            }
            if g == 'fault':
                bits_list = [x for x in lst if x.get('code') and x.get('level')]
                item['total'] = len(bits_list)
                item['triggered'] = sum(1 for x in bits_list if x['triggered'])
                # 无对应帧承载的故障位（恒0但无数据），前端需区别标注
                item['noData'] = sum(1 for x in bits_list
                                     if x.get('observed') is False)
            groups.append(item)

        axes_out.append({
            'axis': axis,
            'axisLabel': ('轴%d' % axis) if axis else '主控',
            'signalCount': len(sigs),
            'groups': groups,
        })

    return JSONResponse({
        'axes': axes_out,
        'groupLabels': group_labels,
        'sourceLabels': BM.SOURCE_LABEL,
    })


@app.get('/api/events/{sid}')
def events(sid: str):
    s = _get_session(sid)
    def _ser(lst):
        res_list = []
        for e in lst:
            res_list.append({
                'axis': e.get('axis'),
                'kind': e.get('kind'),
                'code': e.get('code', ''),
                'signal': e.get('signal', ''),
                'signals': e.get('signals'),
                'edge': e.get('edge', ''),
                'desc': e.get('desc', ''),
                'level': e.get('level', ''),
                't': e.get('t'),
                'text': e.get('text', ''),
                'endT': e.get('end_t'),
                'idx': e.get('idx'),
                'endIdx': e.get('end_idx'),
            })
        return res_list

    res = s['result']
    t_arr = getattr(res, 't', None)
    t_min = float(t_arr[0]) if t_arr is not None and len(t_arr) else 0.0
    t_max = float(t_arr[-1]) if t_arr is not None and len(t_arr) else 0.0
    raw_segs = getattr(res, 'mode_segments', None) or {}
    mode_segs = {str(k): v for k, v in raw_segs.items()}
    return JSONResponse({
        'events': _ser(res.events),
        'modeSegments': mode_segs,
        'tMin': t_min,
        'tMax': t_max,
        'checks': _ser(getattr(res, 'checks', [])),
        'checkSummary': getattr(res, 'check_summary', []),
        'commQuality': getattr(res, 'comm_quality', None),
    })


# ============================================================
# 时序数据
# ============================================================
class SeriesKeyReq(BaseModel):
    axis: int = 0
    key: str = ''


class SeriesReq(BaseModel):
    sessionId: str
    keys: list[SeriesKeyReq]  # [{'axis':1,'key':'gPitPosEnc1[0]'}, ...]
    maxPoints: int = 20000
    start: float | None = None
    end: float | None = None


def _downsample_indices(sel, series_vals, maxp):
    """
    向量化降采样索引选择：按段保留「首 / 尾 / 峰 / 谷」，保证尖峰与故障跳变不丢。
    """
    n = len(sel)
    maxp = max(200, int(maxp))
    if n <= maxp:
        return sel

    k = max(1, len(series_vals))
    nseg = max(40, maxp // (4 * k))
    nseg = min(nseg, n)

    # 均匀分块（按步长切片，向量化求每块 argmin / argmax）
    step = n // nseg
    if step <= 1:
        return sel
    n_blocks = n // step
    usable = n_blocks * step
    offsets = (np.arange(n_blocks, dtype=np.int64) * step)

    parts = [
        np.array([0, n - 1], dtype=np.int64),
        offsets,
        offsets + (step - 1),
    ]
    if usable < n:
        parts.append(np.array([usable, n - 1], dtype=np.int64))

    for v in series_vals:
        if v.size < usable:
            continue
        blk = np.asarray(v[:usable], dtype=np.float64).reshape(n_blocks, step)
        fin = np.isfinite(blk)
        has_fin = np.any(fin, axis=1)
        if np.any(has_fin):
            hi_blk = np.where(fin, blk, -np.inf)
            lo_blk = np.where(fin, blk, np.inf)
            valid_blocks = np.flatnonzero(has_fin)
            parts.append(offsets[valid_blocks] + np.argmax(hi_blk[valid_blocks], axis=1))
            parts.append(offsets[valid_blocks] + np.argmin(lo_blk[valid_blocks], axis=1))
        if usable < n:
            tail = np.asarray(v[usable:n], dtype=np.float64)
            tfin = np.isfinite(tail)
            if np.any(tfin):
                tidx = np.flatnonzero(tfin)
                tsub = tail[tidx]
                parts.append(np.array([
                    usable + int(tidx[int(np.argmin(tsub))]),
                    usable + int(tidx[int(np.argmax(tsub))]),
                ], dtype=np.int64))

    out = np.unique(np.concatenate(parts))
    if len(out) > maxp:
        keep = np.unique(np.linspace(0, len(out) - 1, maxp).astype(np.int64))
        out = out[keep]
    return sel[out]


def _find_sig_by_hint(ax_sigs, preferred_keys, label_terms=(), key_terms=(), exclude_terms=()):
    for k in preferred_keys:
        s = ax_sigs.get(k)
        if s is not None and _is_numeric(s):
            return s
    for s in ax_sigs.values():
        if not _is_numeric(s):
            continue
        sk = s.key or ''
        sl = s.label or ''
        if any(ex in sk or ex in sl for ex in exclude_terms):
            continue
        if any(t in sl for t in label_terms) or any(t in sk for t in key_terms):
            return s
    return None


def _resolve_derived_signal(res, axis, key):
    """计算派生虚拟信号：跟随误差、三轴极差、功率估算、位置微分等。"""
    from buffer_decoder import Sig
    n_t = len(res.t) if res.t is not None else 0
    if n_t <= 0:
        return None

    def _get_ax_pos(a):
        s = res.axes.get(a, {})
        return _find_sig_by_hint(s, ('gPitPosEnc1[%d]' % (a - 1),), ('编码器位置',), ('PosEnc',), ('AntiWT',))

    def _get_ax_spd(a):
        s = res.axes.get(a, {})
        return _find_sig_by_hint(s, ('gPitSpeed[%d]' % (a - 1),), ('实际速度',), ('PitSpeed',), ('AntiWT',))

    def _get_ax_cur(a):
        s = res.axes.get(a, {})
        return _find_sig_by_hint(s, ('gPitDrvCurrentInv[%d]' % (a - 1),), ('驱动电流',), ('DrvCurrent',))

    def _get_ax_bus(a):
        s = res.axes.get(a, {})
        return _find_sig_by_hint(s, ('gPitch%dDCBusVoltage' % a,), ('母线电压',), ('DCBusVoltage',))

    if key == '__derived__:pos_err':
        ax_sigs = res.axes.get(axis, {})
        if not ax_sigs:
            return None
        ai = axis - 1
        set_sig = _find_sig_by_hint(
            ax_sigs,
            ('PitBladePosSetVal[%d]' % ai, 'gPitPosSet[%d]' % ai),
            ('目标位置给定',),
            ('PosSet',),
            ('AntiWT', '抗涡激'),
        )
        enc_sig = _get_ax_pos(axis)
        if set_sig is None or enc_sig is None:
            return None
        n = min(len(set_sig.v), len(enc_sig.v), n_t)
        if n <= 0:
            return None
        dsig = Sig(key, '位置跟随误差(给定-反馈)', enc_sig.unit or '°', 'analog', 'derived')
        dsig.t = res.t[:n]
        dsig.v = np.asarray(set_sig.v[:n], dtype=np.float64) - np.asarray(enc_sig.v[:n], dtype=np.float64)
        return dsig

    if key in ('__derived__:spread_pos', '__derived__:spread_spd', '__derived__:spread_cur'):
        getter, label, unit = {
            '__derived__:spread_pos': (_get_ax_pos, '三轴位置极差 (max-min)', '°'),
            '__derived__:spread_spd': (_get_ax_spd, '三轴速度极差 (max-min)', '°/s'),
            '__derived__:spread_cur': (_get_ax_cur, '三轴电流极差 (max-min)', 'A'),
        }[key]
        sigs = [getter(a) for a in (1, 2, 3)]
        sigs = [s for s in sigs if s is not None]
        if len(sigs) < 2:
            return None
        n = min(n_t, *(len(s.v) for s in sigs))
        if n <= 0:
            return None
        mat = np.vstack([np.asarray(s.v[:n], dtype=np.float64) for s in sigs])
        with np.errstate(all='ignore'):
            spread = np.nanmax(mat, axis=0) - np.nanmin(mat, axis=0)
        dsig = Sig(key, label, sigs[0].unit or unit, 'analog', 'derived')
        dsig.t = res.t[:n]
        dsig.v = spread
        return dsig

    if key == '__derived__:power_est':
        bus_sig = _get_ax_bus(axis)
        cur_sig = _get_ax_cur(axis)
        if bus_sig is None or cur_sig is None:
            return None
        n = min(len(bus_sig.v), len(cur_sig.v), n_t)
        if n <= 0:
            return None
        dsig = Sig(key, '估算电功率 (Ubus×I)', 'W', 'analog', 'derived')
        dsig.t = res.t[:n]
        dsig.v = np.asarray(bus_sig.v[:n], dtype=np.float64) * np.asarray(cur_sig.v[:n], dtype=np.float64)
        return dsig

    if key == '__derived__:dpos_dt':
        enc_sig = _get_ax_pos(axis)
        if enc_sig is None:
            return None
        n = min(len(enc_sig.v), n_t)
        if n < 2:
            return None
        pos = np.asarray(enc_sig.v[:n], dtype=np.float64)
        ts = np.asarray(res.t[:n], dtype=np.float64)
        with np.errstate(divide='ignore', invalid='ignore'):
            dp = np.diff(pos, prepend=pos[0])
            dt = np.diff(ts, prepend=ts[0])
            vel = np.where(np.isfinite(dt) & (dt > 1e-6), dp / dt, np.nan)
        vel[0] = vel[1] if n > 1 else np.nan
        dsig = Sig(key, '位置微分速度 (dθ/dt)', '°/s', 'analog', 'derived')
        dsig.t = res.t[:n]
        dsig.v = vel
        return dsig

    return None


def _get_raw_channel_sig(res, s_dict, key):
    """读取未映射的原始通道（key 形如 __raw__:<channel_name>），结果缓存在会话中。"""
    if not key.startswith('__raw__:'):
        return None
    ch_name = key[len('__raw__:'):]
    if not ch_name:
        return None
    raw_cache = s_dict.get('_raw_columns')
    p = s_dict.get('path')
    import parquet_source
    if p and parquet_source.is_parquet_file(p):
        if raw_cache is None:
            raw_cache = {}
            s_dict['_raw_columns'] = raw_cache
        arr = raw_cache.get(ch_name)
        if arr is None and os.path.isfile(p):
            arr = parquet_source.read_parquet_single_column(p, ch_name)
            if arr is not None:
                raw_cache[ch_name] = arr
    else:
        if raw_cache is None:
            if not p or not os.path.isfile(p):
                return None
            cols, _meta = read_raw_table(p)
            raw_cache = cols
            s_dict['_raw_columns'] = raw_cache
        arr = raw_cache.get(ch_name)
    if arr is None:
        return None
    from buffer_decoder import Sig
    arr_f = np.asarray(arr, dtype=np.float64).copy() if getattr(arr, 'dtype', None) is not None and arr.dtype.kind in 'fiu' else None
    if arr_f is None or arr_f.size == 0:
        return None
    ph_rows = (res.meta or {}).get('placeholder_rows') or ()
    for r_idx in ph_rows:
        if 0 <= int(r_idx) < arr_f.size:
            arr_f[int(r_idx)] = np.nan
    sig = Sig(key, ch_name + ' (原始)', '', 'analog', 'raw')
    sig.t = res.t[:min(len(res.t), len(arr_f))] if res.t is not None else None
    sig.v = arr_f
    return sig


def _resolve_bit_signal(res, s_dict, axis, key):
    """按位解析虚拟信号：key 形如 __bit__:<base_key>:<bit>（bit 从 0 开始）。"""
    if not key.startswith('__bit__:'):
        return None
    rest = key[len('__bit__:'):]
    if ':' not in rest:
        return None
    base_key, bit_str = rest.rsplit(':', 1)
    if not base_key:
        return None
    try:
        bit_idx = int(bit_str)
    except ValueError:
        return None
    if bit_idx < 0 or bit_idx > 63:
        return None

    base_sig = res.axes.get(axis, {}).get(base_key)
    if base_sig is None and base_key.startswith('__raw__:'):
        base_sig = _get_raw_channel_sig(res, s_dict, base_key)
    elif base_sig is None and base_key.startswith('__derived__:'):
        base_sig = _resolve_derived_signal(res, axis, base_key)
    if base_sig is None or not _is_numeric(base_sig):
        return None

    vals = np.asarray(base_sig.v, dtype=np.float64)
    out = np.full(vals.shape, np.nan, dtype=np.float64)
    fin = np.isfinite(vals)
    if np.any(fin):
        with np.errstate(all='ignore'):
            iv = np.rint(vals[fin]).astype(np.int64).astype(np.uint64)
            out[fin] = ((iv >> np.uint64(bit_idx)) & np.uint64(1)).astype(np.float64)

    if base_key.startswith('__raw__:'):
        var_name = base_key[len('__raw__:'):]
    else:
        var_name = base_key[:-4] if base_key.endswith('_raw') else base_key

    from buffer_decoder import Sig
    sig = Sig(key, '%s.bit%d' % (var_name, bit_idx), '', 'state', 'derived')
    sig.meta = {'bit': bit_idx, 'parent': var_name}
    sig.t = res.t[:min(len(res.t), len(out))] if res.t is not None else None
    sig.v = out
    return sig


def _resolve_any_signal(res, s_dict, axis, key):
    """统一解析常规信号、按位解析(__bit__)、派生(__derived__)与未映射原始(__raw__)信号（带会话级缓存）。"""
    sig = res.axes.get(axis, {}).get(key)
    if sig is not None:
        return sig
    slock = s_dict.get('_lock')
    ck = (axis, key)
    if key.startswith(('__bit__:', '__derived__:')):
        if slock is not None:
            with slock:
                dcache = s_dict.setdefault('_derived_cache', {})
                if ck in dcache:
                    return dcache[ck]
        else:
            dcache = s_dict.setdefault('_derived_cache', {})
            if ck in dcache:
                return dcache[ck]
        if key.startswith('__bit__:'):
            sig = _resolve_bit_signal(res, s_dict, axis, key)
        else:
            sig = _resolve_derived_signal(res, axis, key)
        if sig is not None:
            if slock is not None:
                with slock:
                    s_dict.setdefault('_derived_cache', {})[ck] = sig
            else:
                s_dict.setdefault('_derived_cache', {})[ck] = sig
        return sig
    if key.startswith('__raw__:'):
        if slock is not None:
            with slock:
                return _get_raw_channel_sig(res, s_dict, key)
        return _get_raw_channel_sig(res, s_dict, key)
    return None


def _select_time_indices(t_all, s_dict, lo, hi):
    """单调时间轴优先走 O(log N) 二分切片，非单调时回退全表扫描。"""
    n = len(t_all)
    if n == 0:
        return np.arange(0, dtype=np.int64)
    mono = s_dict.get('_t_monotonic')
    if mono is None:
        mono = bool(n <= 1 or (np.all(np.isfinite(t_all)) and np.all(t_all[1:] >= t_all[:-1])))
        s_dict['_t_monotonic'] = mono
    if mono:
        i0 = int(np.searchsorted(t_all, lo, side='left'))
        i1 = int(np.searchsorted(t_all, hi, side='right'))
        return np.arange(i0, i1, dtype=np.int64)
    return np.where((t_all >= lo) & (t_all <= hi))[0]


@app.post('/api/series')
def series(req: SeriesReq):
    if len(req.keys) > 64:
        raise HTTPException(400, '单次请求信号数不能超过 64 项')
    s = _get_session(req.sessionId)
    res = s['result']
    t_all = res.t
    full_range = req.start is None and req.end is None
    slock = s.get('_lock')
    if slock is not None:
        with slock:
            stats_cache = s.setdefault('stats_cache', {})
    else:
        stats_cache = s.setdefault('stats_cache', {})

    # 时间范围
    if not full_range:
        lo = req.start if req.start is not None else float(t_all[0])
        hi = req.end if req.end is not None else float(t_all[-1])
        sel = _select_time_indices(t_all, s, lo, hi)
    else:
        sel = np.arange(len(t_all))

    resolved = []
    for item in req.keys:
        axis = int(item.axis)
        key = item.key
        sig = _resolve_any_signal(res, s, axis, key)
        ok = sig is not None and _is_numeric(sig)
        resolved.append((axis, key, sig, ok))

    n_min = len(t_all)
    for _, _, sig, ok in resolved:
        if ok:
            n_min = min(n_min, len(sig.v))
    if n_min < len(t_all):
        sel = sel[sel < n_min]

    maxp = max(200, min(int(req.maxPoints or 20000), 200000))
    vals_list = [sig.v[sel] for _, _, sig, ok in resolved if ok]
    idx_sel = _downsample_indices(sel, vals_list, maxp)

    t_sel = t_all[idx_sel]

    out_series = []
    for axis, key, sig, ok in resolved:
        if not ok:
            out_series.append({
                'axis': axis, 'key': key, 'label': key,
                'unit': '', 'values': [], 'ok': False,
            })
            continue
        v = sig.v
        vals = v[idx_sel]
        if vals.size:
            if np.isnan(vals).any():
                data = [None if math.isnan(x) else x for x in vals.tolist()]
            else:
                data = vals.tolist()
        else:
            data = []
        if full_range and len(sel) == len(v):
            ck = (axis, key)
            if slock is not None:
                with slock:
                    st_val = stats_cache.get(ck)
            else:
                st_val = stats_cache.get(ck)
            if st_val is None:
                st_val = _stats(v)
                if slock is not None:
                    with slock:
                        stats_cache[ck] = st_val
                else:
                    stats_cache[ck] = st_val
        else:
            st_val = _stats(v[sel])
        out_series.append({
            'axis': axis,
            'key': key,
            'label': sig.label,
            'unit': sig.unit,
            'group': sig.group,
            'bit': (sig.meta or {}).get('bit'),
            'code': (sig.meta or {}).get('code'),
            'values': data,
            'ok': True,
            'stats': st_val,
        })

    ts_src = res.time_strings
    return JSONResponse({
        't': t_sel.tolist(),
        'timeStrings': [ts_src[int(i)] if ts_src else '' for i in idx_sel],
        'series': out_series,
        'nPoints': int(len(idx_sel)),
        'nTotal': int(len(t_all)),
    })


def _stats(arr):
    a = np.asarray(arr, dtype=np.float64)
    a = a[~np.isnan(a)]
    if a.size == 0:
        return None
    return {
        'mean': float(a.mean()),
        'max': float(a.max()),
        'min': float(a.min()),
        'std': float(a.std()),
        'rms': float(np.sqrt(np.mean(a * a))),
        'n': int(a.size),
    }


# ============================================================
# 状态快照（故障卡片/快照）
# ============================================================
def _get_snapshot_static(res, s_dict):
    """缓存文件级不变的故障全程统计（seen / errorBit 全程统计），避免每次快照全表重扫。"""
    slock = s_dict.get('_lock')
    if slock is not None:
        with slock:
            cached = s_dict.get('_snapshot_static_cache')
            if cached is not None:
                return cached
    elif '_snapshot_static_cache' in s_dict:
        return s_dict['_snapshot_static_cache']

    valid_dt = None
    if len(res.t) > 1:
        dt_arr = np.diff(res.t)
        valid_dt = np.where(np.isfinite(dt_arr) & (dt_arr > 0), dt_arr, 0.0)

    axes_static = {}
    for a in (1, 2, 3):
        sigs = res.axes.get(a, {})
        seen = []
        fault_sigs = []
        for k, sg in sigs.items():
            meta = sg.meta or {}
            if not (meta.get('code') and meta.get('level')):
                continue
            if not _is_numeric(sg):
                continue
            fault_sigs.append((k, sg, meta))
            if np.any(sg.v > 0):
                nz = np.where(sg.v > 0)[0]
                s_idx, e_idx = int(nz[0]), int(nz[-1])
                seen.append({
                    'key': k,
                    'bit': meta.get('bit'), 'code': meta.get('code'),
                    'label': sg.label, 'level': meta.get('level'),
                    'startIdx': s_idx, 'endIdx': e_idx,
                    'startT': float(res.t[s_idx]) if len(res.t) > s_idx and np.isfinite(res.t[s_idx]) else None,
                    'endT': float(res.t[e_idx]) if len(res.t) > e_idx and np.isfinite(res.t[e_idx]) else None,
                })
        seen.sort(key=lambda x: x['bit'])

        eb_key = 'gPitch%dStatus2.bit2_STAT_ErrorActiv' % a
        eb_sig = sigs.get(eb_key)
        eb_ev = None
        eb_seen = False
        eb_first_t = None
        eb_last_t = None
        eb_edges = 0
        eb_dur = 0.0
        if eb_sig is not None and _is_numeric(eb_sig):
            eb_ev = np.nan_to_num(eb_sig.v, nan=0.0) > 0
            eb_nz = np.where(eb_ev)[0]
            if len(eb_nz):
                eb_seen = True
                eb_first_t = float(res.t[int(eb_nz[0])]) if np.isfinite(res.t[int(eb_nz[0])]) else None
                eb_last_t = float(res.t[int(eb_nz[-1])]) if np.isfinite(res.t[int(eb_nz[-1])]) else None
                eb_int = eb_ev.astype(np.int8)
                eb_edges = int(np.sum(np.diff(np.concatenate(([0], eb_int))) == 1))
                if valid_dt is not None and len(res.t) == len(eb_ev):
                    eb_dur = float(np.sum(valid_dt[eb_ev[:-1]]))

        axes_static[a] = {
            'seen': seen,
            'fault_sigs': fault_sigs,
            'eb_key': eb_key,
            'eb_present': eb_sig is not None,
            'eb_ev': eb_ev,
            'eb_seen': eb_seen,
            'eb_first_t': eb_first_t,
            'eb_last_t': eb_last_t,
            'eb_edges': eb_edges,
            'eb_dur': round(eb_dur, 2),
        }

    if slock is not None:
        with slock:
            s_dict['_snapshot_static_cache'] = axes_static
    else:
        s_dict['_snapshot_static_cache'] = axes_static
    return axes_static


@app.get('/api/snapshot/{sid}')
def snapshot(sid: str, t: float | None = None):
    """取某一时刻的三轴关键量 + 生效故障"""
    s = _get_session(sid)
    res = s['result']
    t_all = res.t

    if t is None:
        ti = resolve_trigger_index(res.meta, len(t_all))
        idx = ti if ti is not None else max(0, len(t_all) - 1)
    else:
        idx = int(np.argmin(np.abs(t_all - t)))
    idx = min(max(idx, 0), len(t_all) - 1)
    t_val = float(t_all[idx])

    KEY_ROWS = [
        ('gPitPosEnc1[{}]', '编码器位置', '°', 0, ('编码器位置',), ('PosEnc',), ('AntiWT',)),
        ('gPitSpeed[{}]', '实际速度', '°/s', 0, ('实际速度',), ('PitSpeed',), ('AntiWT',)),
        ('gPitDrvCurrentInv[{}]', '驱动电流', 'A', 0, ('驱动电流',), ('DrvCurrent',), ()),
        ('gPitch{}DCBusVoltage', '母线电压', 'V', 1, ('母线电压',), ('DCBusVoltage',), ()),
        ('gPitAxisBattVolt[{}]', '备电电压', 'V', 0, ('备电电压', '电池电压'), ('BattVolt',), ()),
        ('gAxis{}BattCap', '备电容量', '%', 1, ('备电容量', '电池容量'), ('BattCap',), ()),
        ('gPitMotorTemp[{}]', '电机温度', '℃', 0, ('电机温度',), ('MotorTemp',), ()),
    ]
    rows = []
    for tmpl, label, unit, mode, lterms, kterms, exterms in KEY_ROWS:
        vals = []
        for a in (1, 2, 3):
            key = tmpl.replace('{}', str(a if mode else a - 1))
            ax_sigs = res.axes.get(a, {})
            sig = _find_sig_by_hint(ax_sigs, (key,), lterms, kterms, exterms)
            if sig is None or not _is_numeric(sig) or idx >= len(sig.v) or not np.isfinite(sig.v[idx]):
                vals.append(None)
            else:
                vals.append(float(sig.v[idx]))
        rows.append({'label': label, 'unit': unit, 'values': vals})

    modes = []
    for a in (1, 2, 3):
        sig = res.axes.get(a, {}).get('guPit_StatWord[%d]_raw' % (a - 1))
        if sig is not None and idx < len(sig.v) and np.isfinite(sig.v[idx]):
            w = int(sig.v[idx])
            mtxt = next((nm for b, nm in BM.STATWORD_MODE_BITS if (w >> b) & 1), '')
            modes.append({'axis': a, 'mode': mtxt})
        else:
            modes.append({'axis': a, 'mode': '—'})

    axes_static = _get_snapshot_static(res, s)

    faults = []
    for a in (1, 2, 3):
        sigs = res.axes.get(a, {})
        st_a = axes_static[a]
        raw = sigs.get('PFU32_%d_raw' % a)
        raw_val = int(raw.v[idx]) if raw is not None and idx < len(raw.v) and np.isfinite(raw.v[idx]) else 0
        b31 = (raw_val >> 31) & 1
        b30 = (raw_val >> 30) & 1
        ftype = BM.PFU_FRAME_TYPE.get((b31, b30), 'Rsv')

        active = []
        for _k, sg, meta in st_a['fault_sigs']:
            if idx < len(sg.v) and sg.v[idx] > 0:
                active.append({
                    'bit': meta.get('bit'), 'code': meta.get('code'),
                    'label': sg.label, 'level': meta.get('level'),
                })

        eb_ev = st_a['eb_ev']
        eb_at_trig = bool(eb_ev[idx]) if (eb_ev is not None and idx < len(eb_ev)) else False

        faults.append({
            'axis': a,
            'raw': raw_val,
            'rawHex': '0x%08X' % raw_val,
            'frameType': ftype,
            'frameLabel': BM.PFU_FRAME_LABEL.get(ftype, '?'),
            'active': sorted(active, key=lambda x: x['bit']),
            'seen': st_a['seen'],
            'errorBit': {
                'key': st_a['eb_key'],
                'present': st_a['eb_present'],
                'atTrigger': eb_at_trig,
                'seen': st_a['eb_seen'],
                'edges': st_a['eb_edges'],
                'firstT': st_a['eb_first_t'],
                'lastT': st_a['eb_last_t'],
                'duration': st_a['eb_dur'],
            },
        })

    stat = []
    for a in (1, 2, 3):
        sg = res.axes.get(a, {}).get('guPit_StatWord[%d]_raw' % (a - 1))
        v = int(sg.v[idx]) if sg is not None and idx < len(sg.v) else None
        stat.append({'axis': a, 'raw': v,
                     'hex': ('0x%04X' % v) if v is not None else '—'})

    return JSONResponse({
        't': t_val,
        'idx': idx,
        'timeString': (res.time_strings[idx] if res.time_strings else ''),
        'rows': rows,
        'modes': modes,
        'faults': faults,
        'statWords': stat,
        'faultBitLabels': {
            str(b): {'code': v[0], 'desc': v[1], 'level': v[2]}
            for b, v in BM.PFU_ALL.items()
        },
    })


def _strip_source_ext(name):
    s = str(name or '')
    low = s.lower()
    for ext in ('.parquet', '.sec', '.csv'):
        if low.endswith(ext):
            return s[:-len(ext)]
    return s


def _attachment_headers(filename, fallback='download.bin'):
    ascii_fb = ''.join(
        ch if (32 <= ord(ch) < 127 and ch not in '"\\\r\n;') else '_'
        for ch in (filename or '')
    ).strip() or fallback
    encoded = urllib.parse.quote(filename or fallback, safe='')
    return {'Content-Disposition': f'attachment; filename="{ascii_fb}"; filename*=UTF-8\'\'{encoded}'}


# ============================================================
# 导出原始源文件 (.sec / .parquet / .csv)
# ============================================================
@app.get('/api/export/source/{sid}')
def export_source_file(sid: str):
    """导出当前会话对应的原始文件（.sec / .parquet / .csv）"""
    s = _get_session(sid)
    p = s.get('path')
    if not p or not os.path.isfile(p):
        raise HTTPException(404, '原始文件已不可用（可能已被清理）')
    orig_name = s.get('name') or os.path.basename(p)
    return FileResponse(
        p,
        media_type='application/octet-stream',
        headers=_attachment_headers(orig_name, fallback='source_data.bin'),
    )


# ============================================================
# 导出解密后的原始宽表 CSV（分块加速）
# ============================================================
@app.get('/api/export/{sid}')
def export_csv(sid: str):
    s = _get_session(sid)
    p = s.get('path')
    if not p or not os.path.isfile(p):
        raise HTTPException(404, '原始文件已不可用')
    base = _strip_source_ext(s['name'])
    fname = '%s_raw.csv' % base

    import parquet_source
    if parquet_source.is_parquet_file(p):
        return StreamingResponse(
            parquet_source.iter_parquet_csv_chunks(p, batch_size=512),
            media_type='text/csv; charset=utf-8',
            headers=_attachment_headers(fname, fallback='export_raw.csv'),
        )

    columns, meta = read_raw_table(p)
    col_names = list(columns.keys())
    codes = meta.get('codes', {})
    n_rows = int(meta.get('total_lines', 0))

    # 可读时间戳列：YYYY-MM-DD HH:MM:SS.mmm
    # 七列原始时间分量在导出时不再输出，统一合并为 Timestamp
    TIME_KEYS = ('Year', 'Month', 'Day', 'Hour', 'Minute', 'Second', 'Millisecond')
    has_ts = all(k in columns for k in TIME_KEYS)
    if has_ts:
        ts_parts = [columns[k] for k in TIME_KEYS]
        col_names = [c for c in col_names if c not in TIME_KEYS]

    int_codes = {'1_4_4', '1_7_4', '1_19_4'}
    is_int_col = [
        (codes.get(c, '').endswith(('_1', '_2')) or codes.get(c, '') in int_codes)
        for c in col_names
    ]
    col_arrays = [columns[c] for c in col_names]

    def _fmt_ts_chunk(start, end):
        if not has_ts:
            return []
        y, mo, d, hh, mi, ss, ms = [parts[start:end] for parts in ts_parts]
        out = []
        for i in range(end - start):
            if int(y[i]) == 0:
                out.append('')
            else:
                out.append('%04d-%02d-%02d %02d:%02d:%02d.%03d'
                           % (int(y[i]), int(mo[i]), int(d[i]), int(hh[i]),
                              int(mi[i]), int(ss[i]), int(ms[i])))
        return out

    def _csv_cell(txt):
        if any(ch in txt for ch in (',', '"', '\n', '\r')):
            return '"' + txt.replace('"', '""') + '"'
        return txt

    def gen():
        header = (['Timestamp'] if has_ts else []) + col_names
        yield '\ufeff' + ','.join(_csv_cell(c) for c in header) + '\n'
        isfinite = math.isfinite
        batch_size = 256
        for start in range(0, n_rows, batch_size):
            end = min(start + batch_size, n_rows)
            col_chunks = []
            if has_ts:
                col_chunks.append(_fmt_ts_chunk(start, end))
            for arr, is_int in zip(col_arrays, is_int_col):
                sl = arr[start:end]
                if getattr(arr, 'dtype', None) is not None and arr.dtype.kind not in 'fiu':
                    col_chunks.append([_csv_cell(str(x)) if x is not None else '' for x in sl.tolist()])
                elif is_int:
                    if np.all(np.isfinite(sl)):
                        col_chunks.append([str(x) for x in np.rint(sl).astype(np.int64).tolist()])
                    else:
                        col_chunks.append([str(int(round(x))) if isfinite(x) else '' for x in sl.tolist()])
                else:
                    col_chunks.append(['%.6g' % x if isfinite(x) else '' for x in sl.tolist()])
            yield '\n'.join(','.join(row) for row in zip(*col_chunks)) + '\n'

    base = _strip_source_ext(s['name'])
    fname = '%s_raw.csv' % base
    return StreamingResponse(
        gen(), media_type='text/csv; charset=utf-8',
        headers=_attachment_headers(fname, fallback='export_raw.csv'))


# ============================================================
# 增强导出：当前窗口曲线 CSV / 解码事件 CSV / HTML 诊断报告
# ============================================================
class ExportWindowReq(BaseModel):
    sessionId: str
    keys: list[SeriesKeyReq]
    start: float | None = None
    end: float | None = None


@app.post('/api/export/window')
def export_window_csv(req: ExportWindowReq):
    """导出指定曲线与时间窗口的 CSV（含时间戳与相对时间）"""
    if not req.keys or len(req.keys) > 64:
        raise HTTPException(400, '请选择 1~64 条曲线')
    s = _get_session(req.sessionId)
    res = s['result']
    t_all = res.t
    if len(t_all) == 0:
        raise HTTPException(400, '当前会话无时间序列数据')
    lo = req.start if req.start is not None else float(t_all[0])
    hi = req.end if req.end is not None else float(t_all[-1])
    sel = np.where((t_all >= lo) & (t_all <= hi))[0]

    cols = []
    for item in req.keys:
        ax = int(item.axis)
        key = item.key
        sig = _resolve_any_signal(res, s, ax, key)
        if sig is not None and _is_numeric(sig):
            ax_name = '主控' if ax == 0 else ('轴%d' % ax)
            unit_part = (' [%s]' % sig.unit) if sig.unit else ''
            cols.append(('%s %s%s' % (ax_name, sig.label or key, unit_part), sig.v))

    if not cols:
        raise HTTPException(400, '未找到可导出的数值曲线')

    def _csv_cell(txt):
        st = str(txt)
        if any(ch in st for ch in (',', '"', '\n', '\r')):
            return '"' + st.replace('"', '""') + '"'
        return st

    def gen():
        header = ['Timestamp', 'RelTime(s)'] + [c[0] for c in cols]
        yield '\ufeff' + ','.join(_csv_cell(h) for h in header) + '\n'
        isfinite = math.isfinite
        ts_strs = res.time_strings or []
        for idx in sel:
            i = int(idx)
            row = [
                ts_strs[i] if i < len(ts_strs) else '',
                '%.6f' % float(t_all[i]) if isfinite(float(t_all[i])) else '',
            ]
            for _, arr in cols:
                if i < len(arr):
                    v = float(arr[i])
                    row.append('%.6g' % v if isfinite(v) else '')
                else:
                    row.append('')
            yield ','.join(_csv_cell(x) for x in row) + '\n'

    base = _strip_source_ext(s['name'])
    fname = '%s_window.csv' % base
    return StreamingResponse(
        gen(), media_type='text/csv; charset=utf-8',
        headers=_attachment_headers(fname, fallback='window.csv'))


def _build_split_event_rows(res, include_checks=True):
    """将事件（及可选的三轴一致性检查）按 (开始时间, 结束时间, 类别) 合并，拆分为 轴1 / 轴2 / 轴3 / 主控 / 三轴一致性 列。"""
    ts_strs = res.time_strings or []
    kind_map = {'fault': '故障', 'mode': '模式', 'state': '状态量', 'ctrl': '控制字'}

    def _fmt_item(ev):
        code = (ev.get('code') or ev.get('signal') or '').strip()
        desc = (ev.get('desc') or '').strip()
        if code and desc and code not in desc:
            return '[%s] %s' % (code, desc)
        return desc or code

    merged = {}

    def _put(item, cat, col_key):
        t = item.get('t')
        end_t = item.get('end_t')
        t_key = round(float(t), 4) if isinstance(t, (int, float)) and math.isfinite(t) else None
        e_key = round(float(end_t), 4) if isinstance(end_t, (int, float)) and math.isfinite(end_t) else None
        rk = (t_key if t_key is not None else -1e18, e_key if e_key is not None else -1e18, cat)
        row = merged.get(rk)
        if row is None:
            idx = item.get('idx')
            ts_txt = ''
            if isinstance(idx, int) and 0 <= idx < len(ts_strs):
                ts_txt = ts_strs[idx]
            row = {
                't': t,
                'end_t': end_t,
                'ts': ts_txt,
                'cat': cat,
                'kinds': [],
                'ax1': [],
                'ax2': [],
                'ax3': [],
                'main': [],
                'cmp': [],
            }
            merged[rk] = row
        k_txt = kind_map.get(item.get('kind', ''), item.get('kind', '') or '')
        if k_txt and k_txt not in row['kinds']:
            row['kinds'].append(k_txt)
        row[col_key].append(_fmt_item(item))

    for e in (res.events or []):
        ax = e.get('axis')
        ck = 'ax1' if ax == 1 else ('ax2' if ax == 2 else ('ax3' if ax == 3 else 'main'))
        _put(e, '事件', ck)

    if include_checks:
        for c in (getattr(res, 'checks', None) or []):
            _put(c, '三轴一致性', 'cmp')

    return sorted(
        merged.values(),
        key=lambda r: (
            float(r['t']) if isinstance(r['t'], (int, float)) and math.isfinite(r['t']) else -1e18,
            float(r['end_t']) if isinstance(r['end_t'], (int, float)) and math.isfinite(r['end_t']) else -1e18,
            r['cat'],
        ),
    )


@app.get('/api/export/events/{sid}')
def export_events_csv(sid: str):
    """导出解码后的事件时间线与三轴一致性检查结果 CSV（按 轴1 / 轴2 / 轴3 分列）"""
    s = _get_session(sid)
    res = s['result']

    def _csv_cell(txt):
        st = str(txt if txt is not None else '')
        if any(ch in st for ch in (',', '"', '\n', '\r')):
            return '"' + st.replace('"', '""') + '"'
        return st

    def _fmt_t(v):
        return ('%.4f' % v) if isinstance(v, (int, float)) and math.isfinite(v) else ''

    sorted_rows = _build_split_event_rows(res)

    def gen():
        header = ['开始时间(s)', '结束时间(s)', '时间戳', '类别', '类型', '轴1', '轴2', '轴3', '主控', '三轴一致性']
        yield '\ufeff' + ','.join(_csv_cell(h) for h in header) + '\n'
        for r in sorted_rows:
            yield ','.join(_csv_cell(x) for x in [
                _fmt_t(r['t']),
                _fmt_t(r['end_t']),
                r['ts'],
                r['cat'],
                '/'.join(r['kinds']),
                '；'.join(r['ax1']),
                '；'.join(r['ax2']),
                '；'.join(r['ax3']),
                '；'.join(r['main']),
                '；'.join(r['cmp']),
            ]) + '\n'

    base = _strip_source_ext(s['name'])
    fname = '%s_events.csv' % base
    return StreamingResponse(
        gen(), media_type='text/csv; charset=utf-8',
        headers=_attachment_headers(fname, fallback='events.csv'))


@app.get('/api/report/{sid}', response_class=HTMLResponse)
def export_html_report(sid: str):
    """生成可离线保存/打印的 HTML 诊断摘要报告"""
    import html as _html
    s = _get_session(sid)
    res = s['result']
    ov = _overview(res, sid, s['name'])
    snap_resp = json.loads(snapshot(sid).body.decode('utf-8'))
    cq = getattr(res, 'comm_quality', None) or {}
    checks = getattr(res, 'checks', None) or []

    def _e(v):
        return _html.escape(str(v if v is not None else '—'))

    meta = ov.get('meta', {})
    cov = ov.get('pfuCoverage', {})

    fault_rows = []
    for f in snap_resp.get('faults', []):
        ax = f.get('axis')
        eb = f.get('errorBit', {})
        seen = f.get('seen', [])
        codes = '、'.join(_e(it.get('code') or it.get('label')) for it in seen) if seen else '无'
        vendor = (cov.get(str(ax)) or cov.get(ax) or {}).get('vendor') or '默认'
        eb_txt = '触发中' if eb.get('atTrigger') else ('曾触发 %d 次 (%.2fs)' % (eb.get('edges', 0), eb.get('duration', 0)) if eb.get('seen') else '未触发')
        fault_rows.append(
            f'<tr><td>轴{ax}</td><td>{_e(vendor)}</td><td>{_e(f.get("rawHex"))}</td><td>{_e(eb_txt)}</td><td>{codes}</td></tr>'
        )

    snap_rows = []
    for r in snap_resp.get('rows', []):
        vals = r.get('values', [None, None, None])
        fmt_v = lambda x: ('%.3f' % x) if isinstance(x, (int, float)) else '—'
        snap_rows.append(
            f'<tr><td>{_e(r.get("label"))}</td><td>{_e(r.get("unit"))}</td><td>{fmt_v(vals[0])}</td><td>{fmt_v(vals[1])}</td><td>{fmt_v(vals[2])}</td></tr>'
        )

    comm_rows = []
    for ax_c in (cq.get('axes') or []):
        comm_rows.append(
            f'<tr><td>轴{_e(ax_c.get("axis"))}</td><td>{_e(ax_c.get("grade"))}</td>'
            f'<td>{_e(ax_c.get("onlineRate"))}%</td><td>{_e(ax_c.get("heartbeatEdges"))}</td>'
            f'<td>{_e(ax_c.get("maxGap"))}s</td><td>{_e(ax_c.get("interruptCount"))}</td></tr>'
        )

    def _fmt_t(v):
        return ('%.3fs' % v) if isinstance(v, (int, float)) and math.isfinite(v) else '—'

    # 三轴一致性独立章节：仅展示结论，详情用 <details> 默认折叠
    if checks:
        cmp_by_item = {}
        for c in checks:
            name = (c.get('code') or c.get('signal') or '一致性检查').strip()
            cmp_by_item[name] = cmp_by_item.get(name, 0) + 1
        sum_parts = [f'{_e(k)}（{v} 处）' for k, v in cmp_by_item.items()]
        cmp_conclusion = f'<div class="cmp-concl bad">发现三轴不一致：共 {len(checks)} 条记录 — {"、".join(sum_parts)}</div>'
        cmp_detail_rows = []
        for c in checks[:200]:
            t_s = _fmt_t(c.get('t'))
            t_e = _fmt_t(c.get('end_t'))
            t_sp = t_s if (not c.get('end_t') or t_e == t_s) else f'{t_s} ~ {t_e}'
            cmp_detail_rows.append(
                f'<tr><td style="white-space:nowrap">{_e(t_sp)}</td>'
                f'<td>{_e(c.get("code") or c.get("signal"))}</td>'
                f'<td>{_e(c.get("desc"))}</td></tr>'
            )
        cmp_section_html = (
            cmp_conclusion
            + f'<details class="cmp-details"><summary>展开查看不一致明细（{len(checks)} 条）</summary>'
            + f'<table><thead><tr><th>时间</th><th>检查项</th><th>详情</th></tr></thead><tbody>{"".join(cmp_detail_rows)}</tbody></table></details>'
        )
    else:
        cmp_section_html = '<div class="cmp-concl ok">正常：记录期内三轴版本号、机型代号等一致性检查未发现异常。</div>'

    split_ev_rows = _build_split_event_rows(res, include_checks=False)
    ev_rows = []
    for r in split_ev_rows[:200]:
        t_start = _fmt_t(r['t'])
        t_end = _fmt_t(r['end_t'])
        t_span = t_start if (not r['end_t'] or t_end == t_start) else f'{t_start} ~ {t_end}'
        ev_rows.append(
            f'<tr><td style="white-space:nowrap">{_e(t_span)}</td>'
            f'<td>{_e("/".join(r["kinds"]) or r["cat"])}</td>'
            f'<td>{_e("；".join(r["ax1"]) or "")}</td>'
            f'<td>{_e("；".join(r["ax2"]) or "")}</td>'
            f'<td>{_e("；".join(r["ax3"]) or "")}</td>'
            f'<td>{_e("；".join(r["main"]) or "")}</td></tr>'
        )

    report_html = f'''<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="UTF-8">
<title>SPOT 诊断报告 - {_e(s['name'])}</title>
<style>
  body {{ font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", "Microsoft YaHei", sans-serif; color: #1e293b; margin: 24px auto; max-width: 1280px; padding: 0 20px; line-height: 1.5; }}
  h1 {{ font-size: 20px; margin: 0 0 4px; color: #0f172a; }}
  h2 {{ font-size: 15px; margin: 20px 0 8px; padding-bottom: 4px; border-bottom: 1px solid #cbd5e1; color: #1e3a8a; }}
  .sub {{ font-size: 12px; color: #64748b; margin-bottom: 16px; }}
  .kpi {{ display: flex; flex-wrap: wrap; gap: 10px; margin: 12px 0; }}
  .card {{ background: #f8fafc; border: 1px solid #e2e8f0; border-radius: 6px; padding: 8px 12px; min-width: 140px; }}
  .card .k {{ font-size: 11px; color: #64748b; }}
  .card .v {{ font-size: 14px; font-weight: 600; }}
  .cmp-concl {{ padding: 8px 12px; border-radius: 6px; font-size: 13px; margin-bottom: 8px; }}
  .cmp-concl.ok {{ background: #f0fdf4; border: 1px solid #bbf7d0; color: #166534; }}
  .cmp-concl.bad {{ background: #fef2f2; border: 1px solid #fecaca; color: #991b1b; }}
  .cmp-details summary {{ cursor: pointer; font-size: 12px; color: #2563eb; margin-bottom: 8px; user-select: none; }}
  table {{ width: 100%; border-collapse: collapse; font-size: 12px; margin-bottom: 12px; }}
  th, td {{ border: 1px solid #e2e8f0; padding: 5px 8px; text-align: left; vertical-align: top; }}
  th {{ background: #f1f5f9; font-weight: 600; }}
  @media print {{ body {{ margin: 0; max-width: none; }} }}
</style>
</head>
<body>
<h1>SPOT 变桨 Buffer 诊断报告</h1>
<div class="sub">文件：{_e(s['name'])} ｜ 配置：{_e(ov.get('mappingConfig'))} ｜ 生成时间：{_e(time.strftime('%Y-%m-%d %H:%M:%S'))}</div>
<div class="kpi">
  <div class="card"><div class="k">输入格式</div><div class="v">{_e(str(meta.get('source', 'sec')).upper())}</div></div>
  <div class="card"><div class="k">采样行数 / 通道数</div><div class="v">{_e(meta.get('nRows'))} / {_e(meta.get('nChannels'))}</div></div>
  <div class="card"><div class="k">记录时长</div><div class="v">{_e(round(float(meta.get('duration') or 0), 2))} s</div></div>
  <div class="card"><div class="k">触发时刻</div><div class="v">{_e(snap_resp.get('timeString') or meta.get('triggerTime'))}</div></div>
  <div class="card"><div class="k">事件数 / 一致性异常</div><div class="v">{len(res.events or [])} / {len(checks)}</div></div>
</div>
<h2>一、三轴驱动器故障诊断</h2>
<table><thead><tr><th>轴</th><th>协议供应商</th><th>PFU32 原值</th><th>总故障位</th><th>记录期触发故障码</th></tr></thead><tbody>{''.join(fault_rows)}</tbody></table>
<h2>二、触发时刻三轴关键量快照</h2>
<table><thead><tr><th>参数</th><th>单位</th><th>轴1</th><th>轴2</th><th>轴3</th></tr></thead><tbody>{''.join(snap_rows)}</tbody></table>
<h2>三、三轴通讯质量</h2>
<table><thead><tr><th>轴</th><th>评级</th><th>在线率</th><th>心跳翻转</th><th>最大间隔</th><th>中断次数</th></tr></thead><tbody>{''.join(comm_rows) if comm_rows else '<tr><td colspan="6">无 20ms 高频段通讯评估数据</td></tr>'}</tbody></table>
<h2>四、三轴一致性检查</h2>
{cmp_section_html}
<h2>五、事件时间线（按轴1/轴2/轴3分列，前 200 行）</h2>
<table><thead><tr><th>时间</th><th>类型</th><th>轴1</th><th>轴2</th><th>轴3</th><th>主控</th></tr></thead><tbody>{''.join(ev_rows) if ev_rows else '<tr><td colspan="6">无事件记录</td></tr>'}</tbody></table>
</body></html>'''

    base = _strip_source_ext(s['name'])
    fname = '%s_report.html' % base
    return HTMLResponse(
        content=report_html,
        headers=_attachment_headers(fname, fallback='report.html'))


# ============================================================
# 未映射原始通道列表
# ============================================================
@app.get('/api/unmapped/{sid}')
def list_unmapped_channels(sid: str):
    """列出当前文件中尚未映射到信号树的原始数值通道"""
    s = _get_session(sid)
    res = s['result']
    p = s.get('path')
    import parquet_source
    if p and parquet_source.is_parquet_file(p):
        if not os.path.isfile(p):
            raise HTTPException(404, '原始高频文件已不可用')
        meta = res.meta or {}
        unmapped = parquet_source.list_parquet_unmapped(
            p,
            mapped_parquet_cols=meta.get('hf_mapped_columns'),
            time_column=meta.get('time_column'),
        )
        return {'total': len(unmapped), 'channels': unmapped}

    raw_cache = s.get('_raw_columns')
    if raw_cache is None:
        if not p or not os.path.isfile(p):
            raise HTTPException(404, '原始文件已不可用')
        cols, _meta = read_raw_table(p)
        raw_cache = cols
        s['_raw_columns'] = raw_cache

    mapped = set()
    for ax in (0, 1, 2, 3):
        for k in res.axes.get(ax, {}).keys():
            mapped.add(k)
            if k.endswith('_raw'):
                mapped.add(k[:-4])
            if '.' in k:
                mapped.add(k.split('.', 1)[0])

    ph_rows = [int(i) for i in ((res.meta or {}).get('placeholder_rows') or ())]
    skip_time = {'Year', 'Month', 'Day', 'Hour', 'Minute', 'Second', 'Millisecond', 'Timestamp'}
    n_t = len(res.t) if res.t is not None else 0
    valid_mask_cache = {}
    unmapped = []
    for name, arr in raw_cache.items():
        if name in skip_time or name in mapped:
            continue
        if getattr(arr, 'dtype', None) is None or arr.dtype.kind not in 'fiu':
            continue
        try:
            n_arr = len(arr)
            if ph_rows:
                vm = valid_mask_cache.get(n_arr)
                if vm is None:
                    vm = np.ones(n_arr, dtype=bool)
                    for r_idx in ph_rows:
                        if 0 <= r_idx < n_arr:
                            vm[r_idx] = False
                    valid_mask_cache[n_arr] = vm
                fin = arr[vm]
            else:
                fin = arr
            fin = np.asarray(fin, dtype=np.float64)
            fin = fin[np.isfinite(fin)]
            if fin.size:
                v_min = float(fin.min())
                v_max = float(fin.max())
                changed = bool((v_max - v_min) > 1e-12)
                v_mean = float(fin.mean())
            else:
                v_min = v_max = v_mean = None
                changed = False
        except Exception:
            changed, v_min, v_max, v_mean = False, None, None, None
        unmapped.append({
            'name': name,
            'key': '__raw__:' + name,
            'changed': changed,
            'min': v_min,
            'max': v_max,
            'mean': v_mean,
            'nTotal': n_t,
        })
    unmapped.sort(key=lambda x: (not x['changed'], x['name'].lower()))
    return {'total': len(unmapped), 'channels': unmapped}


@app.get('/api/unmapped/{sid}/preview')
def preview_unmapped_channel(sid: str, name: str, points: int = 200):
    """返回指定未映射原始通道的缩略绘图数据（保留峰谷）与主要统计信息"""
    s = _get_session(sid)
    res = s['result']
    raw_cache = s.get('_raw_columns')
    p = s.get('path')
    import parquet_source
    if p and parquet_source.is_parquet_file(p):
        if raw_cache is None:
            raw_cache = {}
            s['_raw_columns'] = raw_cache
        arr = raw_cache.get(name)
        if arr is None:
            if not os.path.isfile(p):
                raise HTTPException(404, '原始高频文件已不可用')
            arr = parquet_source.read_parquet_single_column(p, name)
            if arr is not None:
                raw_cache[name] = arr
    else:
        if raw_cache is None:
            if not p or not os.path.isfile(p):
                raise HTTPException(404, '原始文件已不可用')
            cols, _meta = read_raw_table(p)
            raw_cache = cols
            s['_raw_columns'] = raw_cache
        arr = raw_cache.get(name)
    if arr is None:
        raise HTTPException(404, '原始通道不存在: %s' % name)
    if getattr(arr, 'dtype', None) is None or arr.dtype.kind not in 'fiu':
        raise HTTPException(400, '该通道不是数值类型')

    arr_f = np.asarray(arr, dtype=np.float64).copy()
    ph_rows = (res.meta or {}).get('placeholder_rows') or ()
    for r_idx in ph_rows:
        ri = int(r_idx)
        if 0 <= ri < arr_f.size:
            arr_f[ri] = np.nan

    t_all = np.asarray(res.t, dtype=np.float64) if res.t is not None else np.arange(arr_f.size, dtype=np.float64)
    n_min = min(len(t_all), len(arr_f))
    if n_min <= 0:
        raise HTTPException(400, '通道无数据')
    t_all = t_all[:n_min]
    arr_f = arr_f[:n_min]

    fin_mask = np.isfinite(arr_f)
    fin = arr_f[fin_mask]

    ti = resolve_trigger_index(res.meta, n_min)
    trig_t = float(t_all[ti]) if (ti is not None and 0 <= ti < n_min and math.isfinite(float(t_all[ti]))) else None
    trig_val = float(arr_f[ti]) if (ti is not None and 0 <= ti < n_min and math.isfinite(float(arr_f[ti]))) else None

    if fin.size:
        v_min = float(fin.min())
        v_max = float(fin.max())
        v_mean = float(fin.mean())
        v_std = float(fin.std())
        v_rms = float(np.sqrt(np.mean(fin * fin)))
        v_med = float(np.median(fin))
        v_first = float(fin[0])
        v_last = float(fin[-1])
        changed = bool((v_max - v_min) > 1e-12)
        is_bit = bool(v_min >= 0.0 and v_max <= 1.0 and np.all((fin == 0.0) | (fin == 1.0)))
        uniq = np.unique(fin)
        unique_count = int(uniq.size)
        nonzero_count = int(np.count_nonzero(fin))
        stats = {
            'nTotal': int(n_min),
            'nValid': int(fin.size),
            'min': v_min,
            'max': v_max,
            'ptp': v_max - v_min,
            'mean': v_mean,
            'std': v_std,
            'rms': v_rms,
            'median': v_med,
            'first': v_first,
            'last': v_last,
            'trigVal': trig_val,
            'changed': changed,
            'isBit': is_bit,
            'uniqueCount': unique_count,
            'nonzeroCount': nonzero_count,
        }
    else:
        stats = {
            'nTotal': int(n_min),
            'nValid': 0,
            'min': None,
            'max': None,
            'ptp': None,
            'mean': None,
            'std': None,
            'rms': None,
            'median': None,
            'first': None,
            'last': None,
            'trigVal': None,
            'changed': False,
            'isBit': False,
            'uniqueCount': 0,
            'nonzeroCount': 0,
        }

    maxp = max(60, min(int(points or 200), 400))
    sel = np.arange(n_min)
    idx_sel = _downsample_indices(sel, [arr_f], maxp) if n_min > maxp else sel
    if len(idx_sel) > maxp:
        keep = np.unique(np.linspace(0, len(idx_sel) - 1, maxp).astype(int))
        idx_sel = idx_sel[keep]

    t_sel = [float(x) if math.isfinite(float(x)) else None for x in t_all[idx_sel]]
    y_sel = [float(x) if math.isfinite(float(x)) else None for x in arr_f[idx_sel]]
    t_fin = t_all[np.isfinite(t_all)]
    t_min = float(t_fin[0]) if t_fin.size else 0.0
    t_max = float(t_fin[-1]) if t_fin.size else 0.0

    return JSONResponse({
        'name': name,
        'stats': stats,
        't': t_sel,
        'y': y_sel,
        'tMin': t_min,
        'tMax': t_max,
        'trigT': trig_t,
    })


# ============================================================
# FFT 频谱分析（基于 numpy.fft.rfft）
# ============================================================
class FftReq(BaseModel):
    sessionId: str
    keys: list[SeriesKeyReq]
    start: float | None = None
    end: float | None = None


@app.post('/api/fft')
def compute_fft(req: FftReq):
    """计算指定曲线在当前时间窗口内的单边幅值谱"""
    if not req.keys or len(req.keys) > 12:
        raise HTTPException(400, '请选择 1~12 条曲线进行 FFT 分析')
    s = _get_session(req.sessionId)
    res = s['result']
    t_all = res.t
    lo = req.start if req.start is not None else float(t_all[0])
    hi = req.end if req.end is not None else float(t_all[-1])
    sel = np.where((t_all >= lo) & (t_all <= hi))[0]
    if sel.size < 16:
        raise HTTPException(400, '当前窗口采样点过少（至少需要 16 点）')

    t_win = t_all[sel]
    dts = np.diff(t_win)
    dts = dts[np.isfinite(dts) & (dts > 1e-6)]
    if dts.size == 0:
        raise HTTPException(400, '无法确定采样间隔')
    dt = float(np.median(dts))
    fs = 1.0 / dt

    out = []
    for item in req.keys:
        ax = int(item.axis)
        key = item.key
        sig = _resolve_any_signal(res, s, ax, key)
        if sig is None or not _is_numeric(sig):
            continue
        valid_sel = sel[sel < len(sig.v)]
        if valid_sel.size < 16:
            continue
        y = np.asarray(sig.v[valid_sel], dtype=np.float64)
        finite = np.isfinite(y)
        if not np.all(finite):
            if finite.sum() < 16:
                continue
            y = np.interp(np.arange(y.size), np.flatnonzero(finite), y[finite])
        y = y - float(np.mean(y))
        win = np.hanning(y.size)
        spec = np.fft.rfft(y * win)
        mag_arr = np.abs(spec) * 2.0 / np.sum(win)
        freqs_arr = np.fft.rfftfreq(y.size, d=dt)
        # 找主频（跳过直流）
        peak_idx = int(np.argmax(mag_arr[1:])) + 1 if mag_arr.size > 1 else 0
        peak_freq = float(freqs_arr[peak_idx]) if peak_idx < freqs_arr.size else 0.0
        peak_mag = float(mag_arr[peak_idx]) if peak_idx < mag_arr.size else 0.0
        # 频点过多时按峰值包络压缩至 ≤ 8000 点，防止长时段高频 FFT 卡死前端
        max_bins = 8000
        if mag_arr.size > max_bins:
            step = int(math.ceil(mag_arr.size / float(max_bins)))
            n_blk = mag_arr.size // step
            usable = n_blk * step
            blk_mag = mag_arr[:usable].reshape(n_blk, step)
            blk_arg = np.argmax(blk_mag, axis=1)
            pick = np.arange(n_blk, dtype=np.int64) * step + blk_arg
            if usable < mag_arr.size:
                tail_i = usable + int(np.argmax(mag_arr[usable:]))
                pick = np.append(pick, tail_i)
            freqs = freqs_arr[pick].tolist()
            mag = mag_arr[pick].tolist()
        else:
            freqs = freqs_arr.tolist()
            mag = mag_arr.tolist()
        out.append({
            'axis': ax,
            'key': key,
            'label': sig.label or key,
            'unit': sig.unit or '',
            'freqs': freqs,
            'mag': mag,
            'peakFreq': peak_freq,
            'peakMag': peak_mag,
        })
    return {'fs': fs, 'nPoints': int(sel.size), 'dt': dt, 'spectra': out}


# ============================================================
# 自定义公式信号（安全 AST 求值，不使用 eval）
# ============================================================
class MathSeriesReq(BaseModel):
    sessionId: str
    expr: str
    vars: dict[str, SeriesKeyReq]
    label: str = ''
    unit: str = ''


def _safe_eval_math_ast(expr_str, env_arrays):
    import ast
    import operator

    tree = ast.parse(expr_str, mode='eval')
    if sum(1 for _ in ast.walk(tree)) > 64:
        raise ValueError('公式过于复杂（最多允许 64 个语法节点）')

    def _safe_pow(a, b):
        if isinstance(b, (int, float)) and abs(float(b)) > 20:
            raise ValueError('幂指数绝对值不能超过 20')
        if isinstance(b, np.ndarray) and np.any(np.abs(b) > 20):
            raise ValueError('幂指数绝对值不能超过 20')
        return operator.pow(a, b)

    bin_ops = {
        ast.Add: operator.add,
        ast.Sub: operator.sub,
        ast.Mult: operator.mul,
        ast.Div: operator.truediv,
        ast.Pow: _safe_pow,
    }
    un_ops = {
        ast.UAdd: operator.pos,
        ast.USub: operator.neg,
    }

    def _ma(arr, win):
        w = max(1, min(int(win), 500))
        if w <= 1:
            return arr
        a = np.asarray(arr, dtype=np.float64)
        k = np.ones(w, dtype=np.float64) / w
        return np.convolve(np.nan_to_num(a, nan=0.0), k, mode='same')

    def _diff(arr):
        a = np.asarray(arr, dtype=np.float64)
        return np.diff(a, prepend=a[0]) if a.size else a

    funcs = {
        'abs': np.abs,
        'sqrt': lambda x: np.sqrt(np.maximum(0.0, x)),
        'max': np.maximum,
        'min': np.minimum,
        'diff': _diff,
        'ma': _ma,
    }

    def _eval(node):
        if isinstance(node, ast.Expression):
            return _eval(node.body)
        if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)):
            return float(node.value)
        if isinstance(node, ast.Name):
            if node.id not in env_arrays:
                raise ValueError('未知变量: %s' % node.id)
            return env_arrays[node.id]
        if isinstance(node, ast.BinOp) and type(node.op) in bin_ops:
            with np.errstate(all='ignore'):
                return bin_ops[type(node.op)](_eval(node.left), _eval(node.right))
        if isinstance(node, ast.UnaryOp) and type(node.op) in un_ops:
            return un_ops[type(node.op)](_eval(node.operand))
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id in funcs:
            args = [_eval(a) for a in node.args]
            with np.errstate(all='ignore'):
                return funcs[node.func.id](*args)
        raise ValueError('不支持的表达式语法')

    return np.asarray(_eval(tree), dtype=np.float64)


@app.post('/api/math_series')
def eval_math_series(req: MathSeriesReq):
    """安全计算自定义公式信号并注册为当前会话的虚拟信号"""
    expr = (req.expr or '').strip()
    if not expr or len(expr) > 200:
        raise HTTPException(400, '请输入有效的公式表达式（1~200 字符）')
    if not req.vars:
        raise HTTPException(400, '请至少绑定一个变量')
    s = _get_session(req.sessionId)
    res = s['result']
    env = {}
    n_min = len(res.t)
    for vname, ref in req.vars.items():
        if not vname.isidentifier():
            raise HTTPException(400, '非法变量名: %s' % vname)
        ax = int(ref.axis)
        sig = _resolve_any_signal(res, s, ax, ref.key)
        if sig is None or not _is_numeric(sig):
            raise HTTPException(400, '变量 %s 绑定的信号不存在或非数值' % vname)
        n_min = min(n_min, len(sig.v))
        env[vname] = np.asarray(sig.v, dtype=np.float64)
    if n_min <= 0:
        raise HTTPException(400, '数据为空')
    env = {k: v[:n_min] for k, v in env.items()}
    try:
        vals = _safe_eval_math_ast(expr, env)
    except Exception as exc:
        raise HTTPException(400, '公式计算失败：%s' % exc)
    if vals.ndim == 0:
        vals = np.full(n_min, float(vals), dtype=np.float64)
    if vals.shape[0] != n_min:
        raise HTTPException(400, '公式输出长度与时间轴不一致')

    from buffer_decoder import Sig
    mkey = '__math__:' + uuid.uuid4().hex[:8]
    lbl = (req.label or '').strip() or expr
    msig = Sig(mkey, lbl, (req.unit or '').strip(), 'analog', 'derived')
    msig.t = res.t[:n_min]
    msig.v = vals
    slock = s.get('_lock')
    if slock is not None:
        with slock:
            res.axes.setdefault(0, {})[mkey] = msig
    else:
        res.axes.setdefault(0, {})[mkey] = msig
    return {'ok': True, 'axis': 0, 'key': mkey, 'label': lbl, 'unit': msig.unit}


# ============================================================
# 健康检查
# ============================================================
@app.get('/api/health')
def health(request: Request):
    info = {
        'ok': True,
        'name': paths.APP_NAME,
        'version': paths.APP_VERSION,
        'commit': paths.APP_COMMIT,
        'desktop': os.environ.get('PITCH_DESKTOP_MODE') == '1',
    }
    if _is_authenticated(request):
        info['decodeTxt'] = paths.find_decode_txt()
        info['samples'] = paths.SAMPLES_DIR
        info['sessions'] = len(SESSIONS)
    return info


# ============================================================
# 启动
# ============================================================
def main():
    import uvicorn
    ap = argparse.ArgumentParser()
    ap.add_argument('--host', default='127.0.0.1')
    ap.add_argument('--port', type=int, default=8080)
    ap.add_argument('--reload', action='store_true')
    args = ap.parse_args()

    dt = paths.find_decode_txt()
    print('=' * 60)
    print(' %s %s' % (paths.APP_NAME_FULL, paths.APP_VERSION))
    print('   decode.txt : %s' % dt)
    print('   samples    : %s' % paths.SAMPLES_DIR)
    print('   访问地址   : http://%s:%d' % (
        '127.0.0.1' if args.host == '0.0.0.0' else args.host, args.port))
    if AUTH_PASSWORD == '1234' and os.environ.get('PITCH_DESKTOP_MODE') != '1':
        print('   [提示] Web 登录当前使用默认口令，可通过环境变量 PITCH_AUTH_PASSWORD 自定义')
    print('=' * 60)

    # cmd.exe 默认不解析 ANSI 转义序列，日志会显示成 [32m 之类乱码。
    # 仅当 stdout 是真正的终端且支持 ANSI 时才着色。
    import uvicorn.config as _uvcfg
    _use_colors = False
    try:
        if sys.stdout.isatty():
            if os.name != 'nt':
                _use_colors = True
            else:
                # Windows: 控制台需开启 VT 处理才支持 ANSI
                import ctypes
                _k = ctypes.windll.kernel32
                _h = _k.GetStdHandle(-11)
                _mode = ctypes.c_uint32()
                if _k.GetConsoleMode(_h, ctypes.byref(_mode)):
                    _ENABLE_VT = 0x0004
                    if _mode.value & _ENABLE_VT:
                        _use_colors = True
    except Exception:
        _use_colors = False

    _log_cfg = copy.deepcopy(_uvcfg.LOGGING_CONFIG)
    for _fmt in _log_cfg.get('formatters', {}).values():
        _fmt['use_colors'] = _use_colors

    uvicorn.run(app, host=args.host, port=args.port,
                reload=args.reload, log_level='info', log_config=_log_cfg)


if __name__ == '__main__':
    main()
