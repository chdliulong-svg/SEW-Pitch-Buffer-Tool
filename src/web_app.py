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
    tok = request.cookies.get(AUTH_COOKIE_NAME)
    if not tok:
        return False
    now = time.time()
    fp = _pwd_fingerprint()
    with AUTH_LOCK:
        _cleanup_auth_tokens_locked(now)
        entry = AUTH_TOKENS.get(tok)
        if not isinstance(entry, dict) or entry.get('pfp') != fp:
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
    active_paths = {
        os.path.abspath(v['path'])
        for v in SESSIONS.values()
        if v.get('path')
    }
    for rv in removed:
        _remove_upload_file(rv, active_paths=active_paths)
    if now - _LAST_SWEEP >= _SWEEP_INTERVAL:
        _LAST_SWEEP = now
        _sweep_orphan_uploads(active_paths, max_age=SESSION_TTL)


# 服务启动时清理上次遗留的 _uploads 孤儿文件
_sweep_orphan_uploads(set(), max_age=0)


def _get_session(sid):
    with SESSIONS_LOCK:
        _cleanup_sessions_locked()
        s = SESSIONS.get(sid)
        if s is None:
            raise HTTPException(404, '会话不存在或已过期，请重新上传文件')
        s['created'] = time.time()     # 续期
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
    with SESSIONS_LOCK:
        SESSIONS[sid] = {
            'result': res,
            'path': path,
            'name': display_name,
            'created': time.time(),
        }
        _cleanup_sessions_locked()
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
    if not low.endswith(('.sec', '.csv')):
        raise HTTPException(400, '请上传 .sec 文件或主控 buffer 解密 CSV')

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
    sp = os.path.join(paths.SAMPLES_DIR, sname)
    if not os.path.isfile(sp):
        raise HTTPException(404, '样本不存在: %s' % sname)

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
    降采样索引选择：按段保留「首 / 尾 / 峰 / 谷」，保证尖峰与故障跳变不丢。
    """
    n = len(sel)
    maxp = max(200, int(maxp))
    if n <= maxp:
        return sel

    k = max(1, len(series_vals))
    nseg = max(40, maxp // (4 * k))
    nseg = min(nseg, n)

    bounds = np.linspace(0, n, nseg + 1).astype(int)

    picked = {0, n - 1}
    for a, b in zip(bounds[:-1], bounds[1:]):
        if b <= a:
            continue
        picked.add(a)
        picked.add(b - 1)
        for v in series_vals:
            seg = v[a:b]
            if seg.size == 0:
                continue
            finite = np.isfinite(seg)
            if not finite.any():
                continue
            idx = np.flatnonzero(finite)
            sub = seg[idx]
            picked.add(a + int(idx[int(np.argmin(sub))]))
            picked.add(a + int(idx[int(np.argmax(sub))]))

    out = np.array(sorted(picked), dtype=int)
    if len(out) > maxp:
        keep = np.unique(np.linspace(0, len(out) - 1, maxp).astype(int))
        out = out[keep]
    return sel[out]


def _resolve_derived_signal(res, axis, key):
    """计算派生虚拟信号（如 __derived__:pos_err = 目标位置给定 - 编码器位置）。"""
    if key != '__derived__:pos_err':
        return None
    ax_sigs = res.axes.get(axis, {})
    if not ax_sigs:
        return None
    ai = axis - 1
    set_sig = (ax_sigs.get('gPitPosSet[%d]' % ai)
               or next((s for s in ax_sigs.values()
                        if _is_numeric(s) and ('目标位置给定' in (s.label or '') or 'PosSet' in (s.key or ''))), None))
    enc_sig = (ax_sigs.get('gPitPosEnc1[%d]' % ai)
               or next((s for s in ax_sigs.values()
                        if _is_numeric(s) and ('编码器位置' in (s.label or '') or 'PosEnc' in (s.key or ''))), None))
    if set_sig is None or enc_sig is None:
        return None
    n = min(len(set_sig.v), len(enc_sig.v))
    if n <= 0:
        return None
    from buffer_decoder import Sig
    dsig = Sig('__derived__:pos_err', '位置跟随误差(给定-反馈)', enc_sig.unit or '°', 'analog', 'derived')
    dsig.t = res.t[:n] if res.t is not None else None
    dsig.v = np.asarray(set_sig.v[:n], dtype=np.float64) - np.asarray(enc_sig.v[:n], dtype=np.float64)
    return dsig


@app.post('/api/series')
def series(req: SeriesReq):
    if len(req.keys) > 64:
        raise HTTPException(400, '单次请求信号数不能超过 64 项')
    s = _get_session(req.sessionId)
    res = s['result']
    t_all = res.t
    full_range = req.start is None and req.end is None
    stats_cache = s.setdefault('stats_cache', {})

    # 时间范围
    if not full_range:
        lo = req.start if req.start is not None else float(t_all[0])
        hi = req.end if req.end is not None else float(t_all[-1])
        sel = np.where((t_all >= lo) & (t_all <= hi))[0]
    else:
        sel = np.arange(len(t_all))

    resolved = []
    for item in req.keys:
        axis = int(item.axis)
        key = item.key
        sig = res.axes.get(axis, {}).get(key)
        if sig is None and key.startswith('__derived__:'):
            sig = _resolve_derived_signal(res, axis, key)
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
        data = np.where(np.isnan(vals), None, vals).tolist() if vals.size else []
        if full_range and len(sel) == len(v):
            ck = (axis, key)
            st_val = stats_cache.get(ck)
            if st_val is None:
                st_val = _stats(v)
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

    return JSONResponse({
        't': [float(x) for x in t_sel],
        'timeStrings': [res.time_strings[i] if res.time_strings else ''
                        for i in idx_sel],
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
        ('gPitPosEnc1[{}]', '编码器位置', '°', 0),
        ('gPitSpeed[{}]', '实际速度', '°/s', 0),
        ('gPitDrvCurrentInv[{}]', '驱动电流', 'A', 0),
        ('gPitch{}DCBusVoltage', '母线电压', 'V', 1),
        ('gPitAxisBattVolt[{}]', '备电电压', 'V', 0),
        ('gAxis{}BattCap', '备电容量', '%', 1),
        ('gPitMotorTemp[{}]', '电机温度', '℃', 0),
    ]
    rows = []
    for tmpl, label, unit, mode in KEY_ROWS:
        vals = []
        for a in (1, 2, 3):
            key = tmpl.replace('{}', str(a if mode else a - 1))
            sig = res.axes.get(a, {}).get(key)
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

    valid_dt = None
    if len(res.t) > 1:
        dt_arr = np.diff(res.t)
        valid_dt = np.where(np.isfinite(dt_arr) & (dt_arr > 0), dt_arr, 0.0)

    faults = []
    for a in (1, 2, 3):
        sigs = res.axes.get(a, {})
        raw = sigs.get('PFU32_%d_raw' % a)
        raw_val = int(raw.v[idx]) if raw is not None and idx < len(raw.v) and np.isfinite(raw.v[idx]) else 0
        b31 = (raw_val >> 31) & 1
        b30 = (raw_val >> 30) & 1
        ftype = BM.PFU_FRAME_TYPE.get((b31, b30), 'Rsv')

        active = []
        seen = []
        for k, sg in sigs.items():
            meta = sg.meta or {}
            if not (meta.get('code') and meta.get('level')):
                continue
            if not _is_numeric(sg):
                continue
            if idx < len(sg.v) and sg.v[idx] > 0:
                active.append({
                    'bit': meta.get('bit'), 'code': meta.get('code'),
                    'label': sg.label, 'level': meta.get('level'),
                })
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

        eb_key = 'gPitch%dStatus2.bit2_STAT_ErrorActiv' % a
        eb_sig = sigs.get(eb_key)
        eb_at_trig = False
        eb_seen = False
        eb_first_t = None
        eb_last_t = None
        eb_edges = 0
        eb_dur = 0.0
        if eb_sig is not None and _is_numeric(eb_sig):
            ev = np.nan_to_num(eb_sig.v, nan=0.0) > 0
            if idx < len(ev):
                eb_at_trig = bool(ev[idx])
            eb_nz = np.where(ev)[0]
            if len(eb_nz):
                eb_seen = True
                eb_first_t = float(res.t[int(eb_nz[0])]) if np.isfinite(res.t[int(eb_nz[0])]) else None
                eb_last_t = float(res.t[int(eb_nz[-1])]) if np.isfinite(res.t[int(eb_nz[-1])]) else None
                eb_int = ev.astype(np.int8)
                eb_edges = int(np.sum(np.diff(np.concatenate(([0], eb_int))) == 1))
                if valid_dt is not None and len(res.t) == len(ev):
                    eb_dur = float(np.sum(valid_dt[ev[:-1]]))

        faults.append({
            'axis': a,
            'raw': raw_val,
            'rawHex': '0x%08X' % raw_val,
            'frameType': ftype,
            'frameLabel': BM.PFU_FRAME_LABEL.get(ftype, '?'),
            'active': sorted(active, key=lambda x: x['bit']),
            'seen': sorted(seen, key=lambda x: x['bit']),
            'errorBit': {
                'key': eb_key,
                'present': eb_sig is not None,
                'atTrigger': eb_at_trig,
                'seen': eb_seen,
                'edges': eb_edges,
                'firstT': eb_first_t,
                'lastT': eb_last_t,
                'duration': round(eb_dur, 2),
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


# ============================================================
# 导出解密后的原始宽表 CSV（分块加速）
# ============================================================
@app.get('/api/export/{sid}')
def export_csv(sid: str):
    s = _get_session(sid)
    p = s.get('path')
    if not p or not os.path.isfile(p):
        raise HTTPException(404, '原始文件已不可用')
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

    _low = s['name'].lower()
    base = s['name'][:-4] if _low.endswith(('.sec', '.csv')) else s['name']
    fname = '%s_raw.csv' % base
    ascii_fallback = ''.join(
        ch if (32 <= ord(ch) < 127 and ch not in '"\\\r\n;') else '_'
        for ch in fname
    ).strip() or 'export_raw.csv'
    encoded_fname = urllib.parse.quote(fname, safe='')
    content_disp = f'attachment; filename="{ascii_fallback}"; filename*=UTF-8\'\'{encoded_fname}'
    return StreamingResponse(
        gen(), media_type='text/csv; charset=utf-8',
        headers={'Content-Disposition': content_disp})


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
