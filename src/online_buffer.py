# -*- coding: utf-8 -*-
"""
online_buffer.py —— D2X 在线 Buffer 索引查询与 FTP 下载模块

依据 resources/BUFFER_获取说明.md 实现两段式获取流程：
1. HTTP GET（带 JSON body）调用 D2X /v1/downloadFromHDFS2SA/getBufferFault 获取四层目录树索引
2. 过滤包含「变桨」字样的故障条目与 buffer 路径
3. FTP 连接 10.54.16.141:21 逐级 cwd + size() 轮询确认落盘 + retrbinary 下载到本地缓存
"""

import ftplib
import http.client
import json
import os
import re
import time
import urllib.parse

import paths

# 默认连接参数（源自 BUFFER_获取说明.md，均可用环境变量覆盖）
DEFAULT_D2X_BASE_URL = 'http://172.18.20.4:8891'
DEFAULT_D2X_PREFIX = '/v1/downloadFromHDFS2SA'
DEFAULT_FTP_HOST = '10.54.16.141'
DEFAULT_FTP_PORT = 21
DEFAULT_FTP_USER = 'testgroup'
DEFAULT_FTP_PASS = 'Shdq@cbl2023'
DEFAULT_FTP_ROOT = '/D2X_temp/buffer'
DEFAULT_CACHE_MAX_AGE_HOURS = 72
DEFAULT_CACHE_MAX_MB = 512
DEFAULT_CACHE_MAX_FILES = 200

_COMMON_PLATFORMS = ('X1', 'X2', 'X3', 'X4', 'S1')
_SUPPORTED_EXTS = ('.sec', '.csv')
_TS_RE = re.compile(r'(?:^|_)([A-Za-z0-9-]+?)_(\d{4})_(\d{2})_(\d{2})_(\d{2})_(\d{2})(?:_|\.|$)')
_TURBINE_NO_RE = re.compile(r'^F\d+[-_]?([A-Za-z]+\d+[A-Za-z0-9-]*)$', re.IGNORECASE)
_FNAME_TURBINE_RE = re.compile(r'(?:^|_)F\d+[-_]?([A-Za-z]+\d+[A-Za-z0-9-]*)(?:_|\.|$)', re.IGNORECASE)
_TIMES_RE = re.compile(r'^次数_(\d+)_(.*)$')


class OnlineBufferError(RuntimeError):
    """在线 Buffer 查询或 FTP 下载异常（附带 HTTP 状态码建议）"""

    def __init__(self, message, status_code=502):
        super().__init__(message)
        self.status_code = status_code


def _cfg():
    try:
        ftp_port = int(os.environ.get('D2X_FTP_PORT') or DEFAULT_FTP_PORT)
    except ValueError:
        ftp_port = DEFAULT_FTP_PORT
    return {
        'base_url': (os.environ.get('D2X_BASE_URL') or DEFAULT_D2X_BASE_URL).strip().rstrip('/'),
        'prefix': '/' + (os.environ.get('D2X_PREFIX') or DEFAULT_D2X_PREFIX).strip().strip('/'),
        'ftp_host': (os.environ.get('D2X_FTP_HOST') or DEFAULT_FTP_HOST).strip(),
        'ftp_port': ftp_port,
        'ftp_user': os.environ.get('D2X_FTP_USER') or DEFAULT_FTP_USER,
        'ftp_pass': os.environ.get('D2X_FTP_PASS') or DEFAULT_FTP_PASS,
        'ftp_root': '/' + (os.environ.get('D2X_FTP_ROOT') or DEFAULT_FTP_ROOT).strip().strip('/'),
    }


def _d2x_get_json(endpoint, payload=None, timeout=15.0):
    """向 D2X 微服务发起 GET 请求（支持带 JSON body），返回解析后的 JSON。"""
    cfg = _cfg()
    u = urllib.parse.urlparse(cfg['base_url'])
    if u.scheme not in ('http', 'https') or not u.hostname:
        raise OnlineBufferError('D2X 服务地址配置无效: %s' % cfg['base_url'], 500)
    base_path = u.path.rstrip('/')
    full_path = base_path + cfg['prefix'] + '/' + endpoint.lstrip('/')
    if u.query:
        full_path += '?' + u.query

    headers = {'Accept': 'application/json'}
    body_bytes = None
    if payload is not None:
        body_bytes = json.dumps(payload, ensure_ascii=False).encode('utf-8')
        headers['Content-Type'] = 'application/json; charset=utf-8'
        headers['Content-Length'] = str(len(body_bytes))

    conn_cls = http.client.HTTPSConnection if u.scheme == 'https' else http.client.HTTPConnection
    port = u.port or (443 if u.scheme == 'https' else 80)
    retry_delays = (0.3, 0.8)
    resp = None
    raw = b''
    for attempt in range(len(retry_delays) + 1):
        conn = conn_cls(u.hostname, port, timeout=timeout)
        try:
            conn.request('GET', full_path, body=body_bytes, headers=headers)
            resp = conn.getresponse()
            raw = resp.read()
        except TimeoutError as exc:
            if attempt < len(retry_delays):
                time.sleep(retry_delays[attempt])
                continue
            raise OnlineBufferError('连接 D2X 服务超时（%s）' % cfg['base_url'], 504) from exc
        except (OSError, http.client.HTTPException) as exc:
            if attempt < len(retry_delays):
                time.sleep(retry_delays[attempt])
                continue
            raise OnlineBufferError('无法连接 D2X 服务（%s）：%s' % (cfg['base_url'], exc), 502) from exc
        finally:
            conn.close()
        if resp.status in (502, 503, 504) and attempt < len(retry_delays):
            time.sleep(retry_delays[attempt])
            continue
        break

    if resp.status >= 400:
        snippet = raw[:200].decode('utf-8', errors='replace').strip()
        raise OnlineBufferError(
            'D2X 接口返回 HTTP %d%s' % (resp.status, (': ' + snippet) if snippet else ''),
            502,
        )
    try:
        return json.loads(raw.decode('utf-8'))
    except Exception as exc:
        raise OnlineBufferError('D2X 返回数据非有效 JSON: %s' % exc, 502) from exc


def _unwrap(raw):
    """剥离 D2X 统一响应信封 {"code": 200, "data": ..., "msg": ...}。"""
    if isinstance(raw, dict) and 'data' in raw and (
        'code' in raw or 'msg' in raw or 'message' in raw or 'status' in raw
    ):
        code = raw.get('code')
        inner = raw.get('data')
        if code is not None and code not in (200, 0, '200', '0') and inner is None:
            msg = raw.get('msg') or raw.get('message') or ('code=%s' % code)
            raise OnlineBufferError('D2X 接口返回业务错误: %s' % msg, 502)
        return inner
    return raw


def _extract_platforms(data):
    found = []
    seen = set()

    def add_p(val):
        s = str(val or '').strip()
        if not s or s.lower() == 'temp' or s in seen:
            return
        seen.add(s)
        found.append(s)

    inner = _unwrap(data)
    if isinstance(inner, dict):
        for v in inner.values():
            if isinstance(v, str):
                add_p(v)
            elif isinstance(v, dict):
                add_p(v.get('platform') or v.get('name'))
            elif isinstance(v, list):
                for item in v:
                    if isinstance(item, str):
                        add_p(item)
    elif isinstance(inner, list):
        for item in inner:
            if isinstance(item, str):
                add_p(item)
            elif isinstance(item, dict):
                add_p(item.get('platform') or item.get('name'))
    return sorted(found)


def fetch_platforms(timeout=4.0):
    """查询 D2X /getFarmPlatform 获取机型平台列表，连接失败时返回内置常见机型。"""
    remote = []
    remote_ok = False
    err = None
    try:
        raw = _d2x_get_json('/getFarmPlatform', payload=None, timeout=timeout)
        remote = _extract_platforms(raw)
        remote_ok = True
    except OnlineBufferError as exc:
        err = str(exc)

    merged = list(remote)
    seen = set(merged)
    for p in _COMMON_PLATFORMS:
        if p not in seen:
            merged.append(p)
            seen.add(p)
    return {
        'platforms': merged,
        'remotePlatforms': remote,
        'remoteOk': remote_ok,
        'error': err,
    }


def _parse_times_fault(times_fault):
    m = _TIMES_RE.match(times_fault)
    if m:
        return int(m.group(1)), m.group(2).strip()
    return None, times_fault.strip()


def _extract_turbine_no(filename, raw_turbine=''):
    """从 Buffer 文件名或机组标识中提取机位/风机号，例如 F500b1_2026_11_14_19_44_Vib1_T.sec -> b1。"""
    cand = str(raw_turbine or '').strip()
    if cand:
        m = _TURBINE_NO_RE.match(cand)
        if m:
            return m.group(1)
    m_fn = _FNAME_TURBINE_RE.search(str(filename or '').strip())
    if m_fn:
        return m_fn.group(1)
    return cand


def _parse_filename_meta(filename):
    ext = os.path.splitext(filename)[1].lower()
    supported = ext in _SUPPORTED_EXTS
    m = _TS_RE.search(filename)
    occur_time = ''
    turbine = ''
    if m:
        turbine = m.group(1)
        occur_time = '%s-%s-%s %s:%s' % (m.group(2), m.group(3), m.group(4), m.group(5), m.group(6))
    turbine_no = _extract_turbine_no(filename, turbine)
    return {
        'ext': ext,
        'supported': supported,
        'occurTime': occur_time,
        'turbine': turbine,
        'turbineNo': turbine_no,
    }


def _is_temp_fallback(data):
    inner = _unwrap(data)
    if not isinstance(inner, dict) or list(inner.keys()) != ['temp']:
        return False
    p = inner.get('temp')
    return isinstance(p, dict) and list(p.keys()) == ['temp']


def query_pitch_buffers(
    start_date,
    end_date,
    platform='',
    fault='变桨',
    farm='',
    exclude_fault='',
    fault_mode='or',
):
    """
    调用 D2X /getBufferFault 查询故障与 FTP buffer 路径列表。

    支持空格分隔的多关键词正向过滤（fault，支持 'or' 任一 / 'and' 全部）与反向排除（exclude_fault，匹配任一即排除）。
    """
    s_date = (start_date or '').strip()
    e_date = (end_date or '').strip()
    if not s_date or not e_date:
        raise OnlineBufferError('请指定开始和结束日期', 400)
    if s_date > e_date:
        raise OnlineBufferError('开始日期不能晚于结束日期', 400)

    plat_filter = (platform or '').strip()
    farm_filter = (farm or '').strip()
    raw_fault = ('变桨' if fault is None else str(fault)).strip()
    raw_exclude = ('' if exclude_fault is None else str(exclude_fault)).strip()
    mode = 'and' if str(fault_mode or '').strip().lower() == 'and' else 'or'

    include_tokens = [t.lower() for t in raw_fault.split() if t.strip()]
    exclude_tokens = [t.lower() for t in raw_exclude.split() if t.strip()]

    # D2X 接口 fault 仅支持单个子串；多词 OR 或空条件时传空由本地全量过滤，多词 AND 或单词可先透传首词提速
    d2x_fault = ''
    if len(include_tokens) == 1 or (mode == 'and' and len(include_tokens) > 1):
        d2x_fault = include_tokens[0]

    payload = {
        'date_range': [s_date, e_date],
        'platform': plat_filter,
        'fault': d2x_fault,
        'farm_id_desc': farm_filter,
    }
    raw_data = _d2x_get_json('/getBufferFault', payload=payload, timeout=20.0)
    data = _unwrap(raw_data)
    cfg = _cfg()
    ftp_root = cfg['ftp_root'].rstrip('/')

    warning = None
    if _is_temp_fallback(data):
        warning = 'D2X 接口返回兜底结构（temp/temp），可能是代理丢弃了 GET 请求体或该时段无匹配记录'
        return {'items': [], 'platforms': list(_COMMON_PLATFORMS), 'total': 0, 'warning': warning}

    if not isinstance(data, dict):
        return {'items': [], 'platforms': list(_COMMON_PLATFORMS), 'total': 0, 'warning': None}

    items = []
    seen_platforms = set()
    for month, plat_map in data.items():
        if not isinstance(plat_map, dict) or str(month).lower() == 'temp':
            continue
        month_s = str(month)
        for plat, fault_map in plat_map.items():
            if not isinstance(fault_map, dict) or str(plat).lower() == 'temp':
                continue
            plat_s = str(plat)
            seen_platforms.add(plat_s)
            if plat_filter and plat_s.lower() != plat_filter.lower():
                continue
            for times_fault, farm_map in fault_map.items():
                if not isinstance(farm_map, dict) or str(times_fault).lower() == 'temp':
                    continue
                tf_s = str(times_fault)
                fault_count, fault_name = _parse_times_fault(tf_s)
                for farm_name, files in farm_map.items():
                    if not isinstance(files, list) or str(farm_name).lower() == 'temp':
                        continue
                    farm_s = str(farm_name)
                    if farm_filter and farm_filter.lower() not in farm_s.lower():
                        continue
                    farm_id = farm_s.split('_', 1)[0]
                    for fname in files:
                        fn_s = str(fname or '').strip()
                        if not fn_s or fn_s.lower() == 'temp':
                            continue
                        hay = ((fault_name or tf_s) + ' ' + fn_s).lower()
                        if include_tokens:
                            if mode == 'and':
                                if not all(tok in hay for tok in include_tokens):
                                    continue
                            else:
                                if not any(tok in hay for tok in include_tokens):
                                    continue
                        if exclude_tokens and any(tok in hay for tok in exclude_tokens):
                            continue
                        fmeta = _parse_filename_meta(fn_s)
                        ftp_path = '%s/%s/%s/%s/%s/%s' % (ftp_root, month_s, plat_s, tf_s, farm_s, fn_s)
                        items.append({
                            'month': month_s,
                            'platform': plat_s,
                            'timesFault': tf_s,
                            'faultCount': fault_count,
                            'faultName': fault_name,
                            'farm': farm_s,
                            'farmId': farm_id,
                            'filename': fn_s,
                            'ext': fmeta['ext'],
                            'supported': fmeta['supported'],
                            'occurTime': fmeta['occurTime'],
                            'turbine': fmeta['turbine'],
                            'turbineNo': fmeta['turbineNo'],
                            'ftpPath': ftp_path,
                        })

    items.sort(key=lambda r: (r['occurTime'], r['month'], r['filename']), reverse=True)
    return {
        'items': items,
        'platforms': sorted(seen_platforms | set(_COMMON_PLATFORMS)),
        'total': len(items),
        'warning': warning,
    }


def _validate_segment(name, label):
    s = str(name or '').strip()
    if not s or '/' in s or '\\' in s or s in ('.', '..') or '..' in s:
        raise OnlineBufferError('非法的路径段(%s): %r' % (label, name), 400)
    return s


def download_buffer_from_ftp(
    month,
    platform,
    times_fault,
    farm,
    filename,
    dest_dir=None,
    retries=6,
    poll_interval=1.5,
):
    """
    通过 FTP 从 10.54.16.141 下载指定 Buffer 文件到本地目录。

    步骤：逐级 cwd 探测 → size() 轮询确认 HDFS 已落盘 → retrbinary 下载并校验字节数。
    返回 (local_path, file_size, cached)。
    """
    seg_month = _validate_segment(month, 'month')
    seg_plat = _validate_segment(platform, 'platform')
    seg_tf = _validate_segment(times_fault, 'timesFault')
    seg_farm = _validate_segment(farm, 'farm')
    seg_file = _validate_segment(filename, 'filename')

    ext = os.path.splitext(seg_file)[1].lower()
    if ext not in _SUPPORTED_EXTS:
        raise OnlineBufferError('暂不支持直接打开该格式 (%s)，仅支持 .sec / .csv' % (ext or '未知'), 400)

    farm_id = seg_farm.split('_', 1)[0]
    safe_farm = ''.join(c for c in farm_id if c.isalnum() or c in '._-')[:40] or 'farm'
    base_dir = dest_dir or paths.out_path('_online_cache')
    target_dir = os.path.join(base_dir, safe_farm)
    os.makedirs(target_dir, exist_ok=True)
    # 保留原始文件名（去除极端非法字符）以便日志与排查识别
    safe_file = seg_file.replace(':', '_')
    dst = os.path.join(target_dir, safe_file)

    cfg = _cfg()
    ftp = ftplib.FTP()
    ftp.encoding = 'utf-8'
    try:
        try:
            ftp.connect(cfg['ftp_host'], cfg['ftp_port'], timeout=20)
            ftp.login(cfg['ftp_user'], cfg['ftp_pass'])
            ftp.set_pasv(True)
        except Exception as exc:
            raise OnlineBufferError(
                '连接或登录 FTP (%s:%d) 失败: %s' % (cfg['ftp_host'], cfg['ftp_port'], exc),
                502,
            ) from exc

        try:
            ftp.cwd(cfg['ftp_root'])
            for part in (seg_month, seg_plat, seg_tf, seg_farm):
                ftp.cwd(part)
        except ftplib.error_perm as exc:
            raise OnlineBufferError('FTP 目录不存在或无权限 (%s/%s): %s' % (seg_tf, seg_farm, exc), 404) from exc

        remote_size = None
        last_err = None
        attempts = max(1, int(retries))
        for idx in range(attempts):
            try:
                remote_size = ftp.size(seg_file)
                if remote_size is not None and remote_size > 0:
                    break
            except ftplib.all_errors as exc:
                last_err = exc
            if idx + 1 < attempts:
                time.sleep(max(0.1, float(poll_interval)))

        if remote_size is None or remote_size <= 0:
            # 某些 FTP 服务器可能不支持 SIZE，用 MLSD/NLST 兜底存在性后再尝试 RETR
            try:
                names = ftp.nlst()
            except ftplib.all_errors:
                names = []
            if seg_file not in names:
                raise OnlineBufferError(
                    'FTP 文件尚未就绪或不存在 (%s)%s' % (seg_file, (': ' + str(last_err)) if last_err else ''),
                    404,
                )

        if remote_size and os.path.isfile(dst) and os.path.getsize(dst) == remote_size:
            return dst, int(remote_size), True

        tmp = dst + '.part'
        try:
            with open(tmp, 'wb') as f:
                ftp.retrbinary('RETR ' + seg_file, f.write, blocksize=262144)
            got_size = os.path.getsize(tmp)
            if remote_size and got_size != remote_size:
                raise OnlineBufferError(
                    'FTP 下载不完整: 期望 %d 字节，实际 %d 字节' % (remote_size, got_size),
                    502,
                )
            os.replace(tmp, dst)
            try:
                cleanup_online_cache(protected_paths={os.path.abspath(dst)})
            except Exception:
                pass
            return dst, int(got_size), False
        except OnlineBufferError:
            if os.path.isfile(tmp):
                try:
                    os.remove(tmp)
                except Exception:
                    pass
            raise
        except Exception as exc:
            if os.path.isfile(tmp):
                try:
                    os.remove(tmp)
                except Exception:
                    pass
            raise OnlineBufferError('FTP 下载失败 (%s): %s' % (seg_file, exc), 502) from exc
    finally:
        try:
            ftp.quit()
        except Exception:
            try:
                ftp.close()
            except Exception:
                pass


def _online_cache_root():
    d = paths.out_path('_online_cache')
    os.makedirs(d, exist_ok=True)
    return d


def get_online_cache_policy():
    def _env_float(name, default):
        try:
            return max(0.0, float(os.environ.get(name, default)))
        except (TypeError, ValueError):
            return float(default)

    def _env_int(name, default):
        try:
            return max(0, int(os.environ.get(name, default)))
        except (TypeError, ValueError):
            return int(default)

    return {
        'maxAgeHours': _env_float('ONLINE_CACHE_MAX_AGE_HOURS', DEFAULT_CACHE_MAX_AGE_HOURS),
        'maxMb': _env_float('ONLINE_CACHE_MAX_MB', DEFAULT_CACHE_MAX_MB),
        'maxFiles': _env_int('ONLINE_CACHE_MAX_FILES', DEFAULT_CACHE_MAX_FILES),
    }


def _prune_empty_online_dirs(root):
    if not os.path.isdir(root):
        return
    for name in os.listdir(root):
        d = os.path.join(root, name)
        if os.path.isdir(d):
            try:
                if not os.listdir(d):
                    os.rmdir(d)
            except Exception:
                pass


def get_online_cache_stats(protected_paths=None):
    root = _online_cache_root()
    prot = {os.path.abspath(p) for p in (protected_paths or ())}
    cnt = 0
    total_size = 0
    in_use = 0
    if os.path.isdir(root):
        for farm_name in os.listdir(root):
            fdir = os.path.join(root, farm_name)
            if not os.path.isdir(fdir):
                continue
            for fn in os.listdir(fdir):
                if not fn.lower().endswith(_SUPPORTED_EXTS):
                    continue
                fp = os.path.join(fdir, fn)
                if not os.path.isfile(fp):
                    continue
                cnt += 1
                total_size += int(os.path.getsize(fp))
                if os.path.abspath(fp) in prot:
                    in_use += 1
    return {
        'totalCount': cnt,
        'totalSize': total_size,
        'inUseCount': in_use,
        'policy': get_online_cache_policy(),
    }


def cleanup_online_cache(protected_paths=None, max_age_hours=None, max_mb=None, max_files=None):
    """按保留时长、容量上限与文件数上限自动清理 output/_online_cache（跳过当前会话占用文件）。"""
    pol = get_online_cache_policy()
    age_h = pol['maxAgeHours'] if max_age_hours is None else max(0.0, float(max_age_hours))
    cap_mb = pol['maxMb'] if max_mb is None else max(0.0, float(max_mb))
    cap_files = pol['maxFiles'] if max_files is None else max(0, int(max_files))
    cap_bytes = int(cap_mb * 1024 * 1024) if cap_mb > 0 else 0

    root = _online_cache_root()
    prot = {os.path.abspath(p) for p in (protected_paths or ())}
    now = time.time()
    deleted_cnt = 0
    freed_bytes = 0
    if not os.path.isdir(root):
        return {'deletedCount': 0, 'freedBytes': 0, 'keptCount': 0, 'keptSize': 0}

    entries = []
    for farm_name in os.listdir(root):
        fdir = os.path.join(root, farm_name)
        if not os.path.isdir(fdir):
            continue
        for fn in os.listdir(fdir):
            fp = os.path.join(fdir, fn)
            if not os.path.isfile(fp):
                continue
            try:
                st = os.stat(fp)
            except OSError:
                continue
            ap = os.path.abspath(fp)
            if fn.lower().endswith('.part'):
                if (now - st.st_mtime) > 3600 and ap not in prot:
                    try:
                        os.remove(fp)
                        deleted_cnt += 1
                        freed_bytes += int(st.st_size)
                    except OSError:
                        pass
                continue
            if not fn.lower().endswith(_SUPPORTED_EXTS):
                continue
            entries.append((st.st_mtime, int(st.st_size), ap, ap in prot))

    kept = []
    for mtime, fsize, ap, is_prot in entries:
        if not is_prot and age_h > 0 and (now - mtime) > (age_h * 3600.0):
            try:
                os.remove(ap)
                deleted_cnt += 1
                freed_bytes += fsize
                continue
            except OSError:
                pass
        kept.append((mtime, fsize, ap, is_prot))

    kept.sort(key=lambda x: x[0])
    total_cnt = len(kept)
    total_bytes = sum(x[1] for x in kept)
    final_kept = []
    for mtime, fsize, ap, is_prot in kept:
        if not is_prot and ((cap_files > 0 and total_cnt > cap_files) or (cap_bytes > 0 and total_bytes > cap_bytes)):
            try:
                os.remove(ap)
                deleted_cnt += 1
                freed_bytes += fsize
                total_cnt -= 1
                total_bytes -= fsize
                continue
            except OSError:
                pass
        final_kept.append((mtime, fsize, ap, is_prot))

    _prune_empty_online_dirs(root)
    return {
        'deletedCount': deleted_cnt,
        'freedBytes': freed_bytes,
        'keptCount': len(final_kept),
        'keptSize': sum(x[1] for x in final_kept),
    }


def clear_online_cache(protected_paths=None, mode='all'):
    if str(mode or 'all').strip().lower() == 'expired':
        res = cleanup_online_cache(protected_paths=protected_paths)
        return {
            'mode': 'expired',
            'deletedCount': res['deletedCount'],
            'freedBytes': res['freedBytes'],
            'skippedProtected': 0,
            'remainingCount': res['keptCount'],
            'remainingSize': res['keptSize'],
        }

    root = _online_cache_root()
    prot = {os.path.abspath(p) for p in (protected_paths or ())}
    deleted_cnt = 0
    freed_bytes = 0
    skipped_prot = 0
    rem_cnt = 0
    rem_bytes = 0
    if os.path.isdir(root):
        for farm_name in os.listdir(root):
            fdir = os.path.join(root, farm_name)
            if not os.path.isdir(fdir):
                continue
            for fn in os.listdir(fdir):
                fp = os.path.join(fdir, fn)
                if not os.path.isfile(fp):
                    continue
                if not fn.lower().endswith(_SUPPORTED_EXTS + ('.part',)):
                    continue
                try:
                    fsize = int(os.path.getsize(fp))
                except OSError:
                    fsize = 0
                ap = os.path.abspath(fp)
                if ap in prot:
                    skipped_prot += 1
                    rem_cnt += 1
                    rem_bytes += fsize
                    continue
                try:
                    os.remove(fp)
                    deleted_cnt += 1
                    freed_bytes += fsize
                except OSError:
                    rem_cnt += 1
                    rem_bytes += fsize
        _prune_empty_online_dirs(root)
    return {
        'mode': 'all',
        'deletedCount': deleted_cnt,
        'freedBytes': freed_bytes,
        'skippedProtected': skipped_prot,
        'remainingCount': rem_cnt,
        'remainingSize': rem_bytes,
    }
