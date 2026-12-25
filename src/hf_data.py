# -*- coding: utf-8 -*-
"""
hf_data.py —— SignalAgent HF（高频）数据获取模块（查询 → 备文件 → FTP 下载 → 本地缓存）

依据 resources/HF_获取说明.md 实现两条已实测链路：
1. 旧链路（parseHadoopToLocal + 通用 FTP 10.54.16.141:21）：
   - 请求体必须 JSON 二次序列化（json.dumps(json.dumps(data))）
   - 支持 10 分钟段（HH:00~HH:10 ... HH:50~HH:60）或整小时（HH:00~HH+1:00）
2. 新链路（prepareHighFrequencyFtpFile + 独立 FTP 网关 + deleteHighFrequencyFtpFile）：
   - 按整小时备文件到独立 FTP 网关
   - 账号与密码从接口响应读取，下载完毕后自动调用清理接口

另提供：
- showFarmNums（8 位工号 → 风场与机组清单）
- getHighFrequencyCompleteness（≤180 天/次，自动分段）
- getHighFrequencyHourList（≤7 天/次，自动分段）
- parse_hf_filename（支持 10 分钟段 F278H07_202605151230 与小时段 F278H07_20260515_12.parquet）
- 本地缓存管理（output/_hf_cache/<farm_id>/<filename>）
"""

import datetime
import ftplib
import http.client
import json
import logging
import os
import re
import time
import urllib.parse

import paths

DEFAULT_D2X_BASE_URL = 'http://172.18.20.4:8891'
DEFAULT_D2X_PREFIX = '/v1/downloadFromHDFS2SA'
DEFAULT_HF_DB_NAME = 'high_frequency_ods'
DEFAULT_USER_ID = '12601305'
DEFAULT_FTP_HOST = '10.54.16.141'
DEFAULT_FTP_PORT = 21
DEFAULT_FTP_USER = 'testgroup'
DEFAULT_FTP_PASS = 'Shdq@cbl2023'
DEFAULT_CACHE_MAX_AGE_HOURS = 72
DEFAULT_CACHE_MAX_MB = 1024
DEFAULT_CACHE_MAX_FILES = 100

_USER_ID_RE = re.compile(r'^\d{8}$')
_FARM_ID_RE = re.compile(r'^[A-Za-z]\d+$')
# 10 分钟段文件名: F278H07_202605151230(.parquet)
_HF_10M_RE = re.compile(r'(F\d+)(H\d+)_(\d{4})(\d{2})(\d{2})(\d{2})(\d{2})', re.IGNORECASE)
# 小时段文件名: F278H07_20260515_12(.parquet)
_HF_HOUR_RE = re.compile(r'(F\d+)(H\d+)_(\d{4})(\d{2})(\d{2})_(\d{2})', re.IGNORECASE)
# 空边界占位文件名: F278H07_.parquet
_HF_EMPTY_PLACEHOLDER_RE = re.compile(r'^[A-Za-z0-9]+_\.parquet$', re.IGNORECASE)
_DAY_RE = re.compile(r'^\d{4}-\d{2}-\d{2}$')
_logger = logging.getLogger(__name__)


def _format_error_snippet(raw_bytes, limit=300):
    text = (raw_bytes or b'')[:1024].decode('utf-8', errors='replace').strip()
    if not text:
        return ''
    if '<html' in text.lower() or '<body' in text.lower() or '<title' in text.lower():
        text = re.sub(r'(?is)<(script|style)\b[^>]*>.*?</\1>', ' ', text)
        text = re.sub(r'(?s)<[^>]+>', ' ', text)
    text = re.sub(r'\s+', ' ', text).strip()
    if len(text) > limit:
        text = text[:limit] + '…'
    return text


def _safe_log_payload(payload):
    if not isinstance(payload, dict):
        return payload
    out = {}
    for k, v in payload.items():
        lk = str(k).lower()
        if any(s in lk for s in ('pass', 'secret', 'token', 'key')):
            out[k] = '***'
        else:
            out[k] = v
    return out


class HFDataError(RuntimeError):
    """高频数据查询或下载异常（附带 HTTP 状态码建议）"""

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
        'db_name': (os.environ.get('HF_DB_NAME') or DEFAULT_HF_DB_NAME).strip(),
        'user_id': (os.environ.get('D2X_USER_ID') or DEFAULT_USER_ID).strip(),
        'ftp_host': (os.environ.get('D2X_FTP_HOST') or DEFAULT_FTP_HOST).strip(),
        'ftp_port': ftp_port,
        'ftp_user': os.environ.get('D2X_FTP_USER') or DEFAULT_FTP_USER,
        'ftp_pass': os.environ.get('D2X_FTP_PASS') or DEFAULT_FTP_PASS,
    }


def validate_user_id(user_id=None):
    uid = str(user_id or '').strip() or _cfg()['user_id']
    if not _USER_ID_RE.match(uid):
        raise HFDataError('工号必须是 8 位纯数字', 400)
    return uid


def normalize_farm_id(farm):
    s = str(farm or '').strip()
    if not s:
        raise HFDataError('请选择或输入风场编号（如 F278）', 400)
    fid = s.split('_', 1)[0].strip().upper()
    if not _validate_safe_segment(fid):
        raise HFDataError('风场编号格式无效: %s' % s, 400)
    return fid


def normalize_wt_id(wt):
    s = str(wt or '').strip()
    if not s:
        raise HFDataError('请选择或输入机组编号（如 7 或 007）', 400)
    if s.upper().startswith('H') and s[1:].isdigit():
        s = s[1:]
    if not s.isdigit():
        raise HFDataError('机组编号应为数字或 H+数字（如 7、007、H07）: %s' % wt, 400)
    num = int(s)
    if num <= 0 or num > 9999:
        raise HFDataError('机组编号超出范围: %s' % wt, 400)
    return str(num).zfill(3)


def _validate_safe_segment(name):
    s = str(name or '').strip()
    if not s or '/' in s or '\\' in s or '..' in s or s in ('.', '..'):
        return False
    return True


def _parse_day(day_str, label='日期'):
    s = str(day_str or '').strip()
    if not _DAY_RE.match(s):
        raise HFDataError('%s格式需为 YYYY-MM-DD: %s' % (label, s), 400)
    try:
        return datetime.date.fromisoformat(s)
    except ValueError as exc:
        raise HFDataError('%s无效: %s' % (label, s), 400) from exc


def _d2x_request(method, endpoint, payload=None, double_encode=False, timeout=30.0):
    """向 D2X 微服务发起 HTTP 请求；double_encode=True 用于 parseHadoopToLocal 二次 JSON 序列化。"""
    cfg = _cfg()
    u = urllib.parse.urlparse(cfg['base_url'])
    if u.scheme not in ('http', 'https') or not u.hostname:
        raise HFDataError('D2X 服务地址配置无效: %s' % cfg['base_url'], 500)
    full_path = u.path.rstrip('/') + cfg['prefix'] + '/' + endpoint.lstrip('/')
    if u.query:
        full_path += '?' + u.query

    headers = {'Accept': 'application/json'}
    body_bytes = None
    if payload is not None:
        if double_encode:
            # 严格还原 SignalAgent: json_data = json.dumps(data); requests.post(url, json=json_data)
            inner = json.dumps(payload)
            body_text = json.dumps(inner)
        else:
            body_text = json.dumps(payload, ensure_ascii=False)
        body_bytes = body_text.encode('utf-8')
        headers['Content-Type'] = 'application/json'
        headers['Content-Length'] = str(len(body_bytes))

    conn_cls = http.client.HTTPSConnection if u.scheme == 'https' else http.client.HTTPConnection
    port = u.port or (443 if u.scheme == 'https' else 80)
    retry_delays = (0.3, 0.8)
    resp = None
    raw = b''
    for attempt in range(len(retry_delays) + 1):
        conn = conn_cls(u.hostname, port, timeout=timeout)
        try:
            conn.request(method.upper(), full_path, body=body_bytes, headers=headers)
            resp = conn.getresponse()
            raw = resp.read()
        except TimeoutError as exc:
            if attempt < len(retry_delays):
                time.sleep(retry_delays[attempt])
                continue
            raise HFDataError('连接 D2X 服务超时（%s）' % cfg['base_url'], 504) from exc
        except (OSError, http.client.HTTPException) as exc:
            if attempt < len(retry_delays):
                time.sleep(retry_delays[attempt])
                continue
            raise HFDataError('无法连接 D2X 服务（%s）：%s' % (cfg['base_url'], exc), 502) from exc
        finally:
            conn.close()
        if resp.status in (502, 503, 504) and attempt < len(retry_delays):
            time.sleep(retry_delays[attempt])
            continue
        break

    if resp.status >= 400:
        snippet = _format_error_snippet(raw)
        _logger.warning(
            'D2X %s %s 返回 HTTP %d (double_encode=%s, payload=%s): %s',
            method.upper(), full_path, resp.status, double_encode,
            _safe_log_payload(payload), snippet or '<empty>',
        )
        if resp.status == 500 and endpoint.lstrip('/') == 'parseHadoopToLocal':
            if not snippet:
                raise HFDataError(
                    '该时段在旧链路无高频数据（D2X 返回 HTTP 500 空错误体）。请先用「↻ 查机组 / 🔎 查询可用小时」确认有数据日期，或使用「新链路 (整时推荐)」重试',
                    404,
                )
            raise HFDataError(
                '旧链路未获取到高频文件（D2X HTTP 500: %s）。请先确认该时段有数据，或使用「新链路 (整时推荐)」重试' % snippet,
                502,
            )
        raise HFDataError(
            'D2X 接口返回 HTTP %d%s' % (resp.status, (': ' + snippet) if snippet else ''),
            502,
        )
    try:
        return json.loads(raw.decode('utf-8'))
    except Exception as exc:
        raise HFDataError('D2X 返回数据非有效 JSON: %s' % exc, 502) from exc


def _check_envelope(raw, default_err='D2X 接口返回业务错误'):
    if isinstance(raw, dict) and 'code' in raw:
        code = raw.get('code')
        if code not in (200, 0, '200', '0', None):
            msg = raw.get('msg') or raw.get('message') or ('code=%s' % code)
            status = 400 if code in (400, '400') else 502
            raise HFDataError('%s: %s' % (default_err, msg), status)
    return raw


def _parse_farm_nums_response(raw):
    """兼容多种 showFarmNums 返回结构，归一化为 [{farmId, label, turbines:[str]}]。"""
    _check_envelope(raw, '工号校验或风场列表获取失败')
    data = raw.get('data') if isinstance(raw, dict) and 'data' in raw else raw
    if isinstance(data, str):
        try:
            data = json.loads(data)
        except Exception:
            pass

    farms = []

    def _norm_wt_list(vals):
        out = []
        seen = set()
        if isinstance(vals, dict):
            vals = list(vals.keys())
        elif isinstance(vals, (str, int)):
            vals = [vals]
        for v in (vals or []):
            s = str(v or '').strip()
            if not s:
                continue
            if s.upper().startswith('H') and s[1:].isdigit():
                s = s[1:]
            if s.isdigit():
                s = s.zfill(3)
            if s not in seen:
                seen.add(s)
                out.append(s)
        out.sort(key=lambda x: (0, int(x)) if x.isdigit() else (1, x))
        return out

    if isinstance(data, dict):
        for k, v in data.items():
            label = str(k or '').strip()
            if not label or label.lower() == 'temp':
                continue
            fid = label.split('_', 1)[0].strip().upper()
            turbines = _norm_wt_list(v if isinstance(v, (list, tuple, set, dict)) else [])
            farms.append({'farmId': fid, 'label': label, 'turbines': turbines})
    elif isinstance(data, list):
        for item in data:
            if isinstance(item, str):
                label = item.strip()
                fid = label.split('_', 1)[0].strip().upper()
                if label:
                    farms.append({'farmId': fid, 'label': label, 'turbines': []})
            elif isinstance(item, dict):
                label = str(item.get('farm_name') or item.get('farm') or item.get('label') or item.get('farm_id') or '').strip()
                fid = str(item.get('farm_id') or label.split('_', 1)[0]).strip().upper()
                wts = item.get('wt_ids') or item.get('turbines') or item.get('wts') or []
                if fid:
                    farms.append({'farmId': fid, 'label': label or fid, 'turbines': _norm_wt_list(wts)})

    farms.sort(key=lambda f: f['farmId'])
    return farms


def fetch_farms(user_id=None):
    """POST /showFarmNums 获取工号可访问的风场与机组列表（缺省使用内置工号 12601305）。"""
    uid = validate_user_id(user_id)
    raw = _d2x_request('POST', '/showFarmNums', {'user_id': uid}, double_encode=False, timeout=15.0)
    farms = _parse_farm_nums_response(raw)
    return {'userId': uid, 'farms': farms, 'total': len(farms)}


def _norm_wt_token(val, farm_id=''):
    """将完整度接口中的机组键/值归一化为 3 位数字字符串；非机组标识返回 None。"""
    s = str(val or '').strip()
    if not s or _DAY_RE.match(s[:10]):
        return None
    if farm_id and s.upper() == str(farm_id).upper():
        return None
    if s.lower() in ('temp', 'items', 'data', 'total', 'count', 'date', 'day', 'hours', 'wt', 'wt_id', 'turbine', 'farm_id'):
        return None
    if re.match(r'^F\d+H(\d+)$', s, re.IGNORECASE):
        s = re.match(r'^F\d+H(\d+)$', s, re.IGNORECASE).group(1)
    elif s.upper().startswith('H') and s[1:].isdigit():
        s = s[1:]
    if s.isdigit():
        num = int(s)
        if 1 <= num <= 9999:
            return str(num).zfill(3)
    return None


def _extract_completeness_summary(merged, farm_id=''):
    """兼容多种 getHighFrequencyCompleteness 返回结构，提取机组、日期与 (机组×日期) 完整度矩阵。"""
    turbines = set()
    days = set()
    by_turbine = {}
    counts = {}  # wt -> {day: numeric_val}

    def _add_pair(wt_raw, day_raw, val=None):
        wt = _norm_wt_token(wt_raw, farm_id)
        ds = str(day_raw or '').strip()[:10]
        if wt:
            turbines.add(wt)
        if _DAY_RE.match(ds):
            days.add(ds)
        if wt and _DAY_RE.match(ds):
            by_turbine.setdefault(wt, set()).add(ds)
            if isinstance(val, (int, float)) and not isinstance(val, bool) and val > 0:
                counts.setdefault(wt, {})[ds] = float(val)

    def _walk(node, ctx_wt=None, ctx_day=None):
        if isinstance(node, dict):
            for k, v in node.items():
                ks = str(k or '').strip()
                if _DAY_RE.match(ks[:10]):
                    d = ks[:10]
                    if isinstance(v, (list, tuple, set)):
                        if v:
                            days.add(d)
                        for item in v:
                            if isinstance(item, dict):
                                _walk(item, ctx_wt, d)
                            else:
                                _add_pair(item, d)
                    elif isinstance(v, dict):
                        _walk(v, ctx_wt, d)
                    elif _is_truthy_hour_flag(v):
                        if ctx_wt:
                            _add_pair(ctx_wt, d, v)
                        else:
                            days.add(d)
                else:
                    wt = _norm_wt_token(ks, farm_id)
                    if wt:
                        if isinstance(v, (list, tuple, set, dict)):
                            if v:
                                turbines.add(wt)
                            _walk(v, wt, ctx_day)
                        elif _is_truthy_hour_flag(v):
                            if ctx_day:
                                _add_pair(wt, ctx_day, v)
                            else:
                                turbines.add(wt)
                    elif isinstance(v, (list, tuple, set, dict)):
                        _walk(v, ctx_wt, ctx_day)
        elif isinstance(node, (list, tuple, set)):
            for item in node:
                if isinstance(item, dict):
                    w = item.get('wt_id') or item.get('wtId') or item.get('turbine') or item.get('wt') or ctx_wt
                    d = item.get('day') or item.get('date') or ctx_day
                    val = item.get('hours') if isinstance(item.get('hours'), (int, float)) else item.get('count')
                    if 'exists' in item and not _is_truthy_hour_flag(item.get('exists')):
                        continue
                    if isinstance(d, list):
                        for d1 in d:
                            _add_pair(w, d1, val)
                    else:
                        _add_pair(w, d, val)
                elif isinstance(item, (str, int)):
                    s = str(item).strip()
                    if _DAY_RE.match(s[:10]):
                        _add_pair(ctx_wt, s[:10])
                    else:
                        _add_pair(s, ctx_day)

    _walk(merged)
    wt_sorted = sorted(turbines, key=lambda x: (0, int(x)) if x.isdigit() else (1, x))
    day_sorted = sorted(days)
    return {
        'turbines': wt_sorted,
        'days': day_sorted,
        'latestDay': day_sorted[-1] if day_sorted else '',
        'byTurbine': {k: sorted(vs) for k, vs in sorted(by_turbine.items())},
        'counts': counts,
    }


def fetch_completeness(user_id, farm_id, start_date, end_date):
    """POST /getHighFrequencyCompleteness 按 ≤180 天自动分段查询可用日期/机组。"""
    uid = validate_user_id(user_id)
    fid = normalize_farm_id(farm_id)
    d_start = _parse_day(start_date, '开始日期')
    d_end = _parse_day(end_date, '结束日期')
    if d_start > d_end:
        raise HFDataError('开始日期不能晚于结束日期', 400)

    merged = {}
    cur = d_start
    while cur <= d_end:
        chunk_end = min(d_end, cur + datetime.timedelta(days=179))
        payload = {
            'user_id': uid,
            'farm_id': fid,
            'db_name': _cfg()['db_name'],
            'start_date': cur.isoformat(),
            'end_date': chunk_end.isoformat(),
            'date_range': [cur.isoformat(), chunk_end.isoformat()],
            'enable_ftp': False,
        }
        raw = _d2x_request('POST', '/getHighFrequencyCompleteness', payload, timeout=25.0)
        _check_envelope(raw, '查询高频数据完整度失败')
        inner = raw.get('data') if isinstance(raw, dict) and 'data' in raw else raw
        if isinstance(inner, dict):
            for k, v in inner.items():
                if isinstance(v, list):
                    prev = merged.get(k, [])
                    if all(isinstance(x, (str, int, float)) for x in v) and all(isinstance(x, (str, int, float)) for x in prev):
                        merged[k] = sorted(set(prev) | {str(x) for x in v})
                    else:
                        merged[k] = list(prev) + list(v)
                elif isinstance(v, dict):
                    sub = merged.setdefault(k, {})
                    if isinstance(sub, dict):
                        for sk, sv in v.items():
                            if isinstance(sv, list) and isinstance(sub.get(sk), list):
                                sub[sk] = sorted(set(sub[sk]) | set(sv))
                            else:
                                sub[sk] = sv
                else:
                    merged[k] = v
        elif isinstance(inner, list):
            merged.setdefault('items', []).extend(inner)
        cur = chunk_end + datetime.timedelta(days=1)

    summary = _extract_completeness_summary(merged, fid)
    return {
        'farmId': fid,
        'startDate': d_start.isoformat(),
        'endDate': d_end.isoformat(),
        'turbines': summary['turbines'],
        'days': summary['days'],
        'latestDay': summary['latestDay'],
        'byTurbine': summary['byTurbine'],
        'counts': summary['counts'],
        'data': merged,
    }


def _parse_day_hour_token(val, fallback_day=None):
    """
    安全解析小时标识，避免把日期年份 2026 误识别成 20 时！
    支持：
      - 纯数字 / 整数: 8, "8", "08", "08时", "08:00", "08:00:00"
      - 带日期字符串: "2026-05-15_12", "hour=2026-05-15_08", "2026-05-15 08:00:00"
      - 文件名: "F278H07_20260515_12.parquet", "F278H07_202605151230.parquet"
    返回 (day_str, hour_2digit) 或 (None, None)。
    """
    s = str(val if val is not None else '').strip()
    if not s:
        return None, None

    # 1) 完整日期 + 小时（优先于纯数字匹配，防止命中年份 "20"）
    m_full = re.search(r'(\d{4}-\d{2}-\d{2})[_ T](\d{1,2})(?::\d{2}(?::\d{2})?)?\b', s)
    if m_full:
        hh = int(m_full.group(2))
        if 0 <= hh <= 23:
            return m_full.group(1), str(hh).zfill(2)
        return None, None

    # 2) 文件名格式 F278H07_20260515_12(.parquet) 或 F278H07_202605151230
    m_fn_h = _HF_HOUR_RE.search(s)
    if m_fn_h:
        ds = '%s-%s-%s' % (m_fn_h.group(3), m_fn_h.group(4), m_fn_h.group(5))
        hh = int(m_fn_h.group(6))
        if 0 <= hh <= 23:
            return ds, str(hh).zfill(2)
        return None, None
    m_fn_10 = _HF_10M_RE.search(s)
    if m_fn_10:
        ds = '%s-%s-%s' % (m_fn_10.group(3), m_fn_10.group(4), m_fn_10.group(5))
        hh = int(m_fn_10.group(6))
        if 0 <= hh <= 23:
            return ds, str(hh).zfill(2)
        return None, None

    # 3) 仅小时格式（需有 fallback_day）
    ds = str(fallback_day or '').strip()[:10]
    if not _DAY_RE.match(ds):
        return None, None
    m_hr = re.fullmatch(r'(?:hour\s*=\s*)?(\d{1,2})(?:(?::\d{2}){1,2}|时|h)?', s, re.IGNORECASE)
    if m_hr:
        hh = int(m_hr.group(1))
        if 0 <= hh <= 23:
            return ds, str(hh).zfill(2)
    return None, None


def _is_truthy_hour_flag(val):
    """判断字典值是否表示该小时有数据（过滤 0 / False / '0' / 'false' / 空值）。"""
    if val is None or val is False:
        return False
    if isinstance(val, (int, float)):
        return val > 0
    if isinstance(val, str):
        low = val.strip().lower()
        return low not in ('', '0', 'false', 'none', 'null', 'no', 'n')
    if isinstance(val, (list, tuple, set, dict)):
        return len(val) > 0
    return True


_NEG_HOUR_KEYS = ('missing', 'absent', 'empty', 'fail', 'error', 'lack', 'unavail', 'expected', 'not_exist', 'no_data')


def _extract_hours_from_payload(raw, target_wt=None, farm_id=''):
    """尽可能兼容多种 getHighFrequencyHourList 响应格式，准确提取 {day: [HH, ...]}。"""
    inner = raw.get('data') if isinstance(raw, dict) and 'data' in raw else raw
    if isinstance(inner, str):
        try:
            inner = json.loads(inner)
        except Exception:
            pass
    want_wt = _norm_wt_token(target_wt, farm_id) if target_wt else None
    found = {}

    def _add(day_s, hr_val):
        ds, hh = _parse_day_hour_token(hr_val, fallback_day=day_s)
        if ds and hh:
            found.setdefault(ds, set()).add(hh)

    def _record_is_available(rec):
        if 'source' in rec:
            src = str(rec.get('source') or '').strip().lower()
            if src in ('none', '', 'null', 'missing', 'absent', 'unavailable', '0', 'false'):
                return False
        for fk in ('exists', 'has_data', 'hasData', 'available', 'valid', 'is_exist', 'isExist', 'ok'):
            if fk in rec and not _is_truthy_hour_flag(rec.get(fk)):
                return False
        for ck in ('count', 'file_count', 'fileCount', 'size', 'file_size'):
            if ck in rec:
                val = rec.get(ck)
                if isinstance(val, (int, float)) and val <= 0:
                    return False
        if 'status' in rec:
            st = str(rec.get('status') or '').strip().lower()
            if st in ('0', 'false', 'missing', 'absent', 'none', 'empty', 'fail', 'failed', 'error', 'unavailable'):
                return False
        return True

    def _walk(node, ctx_day=None):
        if isinstance(node, dict):
            # 若记录带 wt_id 且与目标机组不符，跳过
            rec_wt_raw = node.get('wt_id') or node.get('wtId') or node.get('turbine') or node.get('wt')
            if want_wt and rec_wt_raw is not None:
                rec_wt = _norm_wt_token(rec_wt_raw, farm_id)
                if rec_wt and rec_wt != want_wt:
                    return

            # 若是单条记录对象（含 day/date 与 hour/hours）
            rec_day = node.get('day') or node.get('date')
            if rec_day and ('hour' in node or 'hours' in node):
                if not _record_is_available(node):
                    return
                hrs = node.get('hours') if 'hours' in node else node.get('hour')
                if isinstance(hrs, (list, tuple, set)):
                    for h in hrs:
                        _add(rec_day, h)
                elif isinstance(hrs, dict):
                    for hk, hv in hrs.items():
                        if _is_truthy_hour_flag(hv):
                            _add(rec_day, hk)
                else:
                    _add(rec_day, hrs)
                return

            for k, v in node.items():
                ks = str(k or '').strip()
                kl = ks.lower()
                # 跳过明确表示缺失/异常的字段（如 missing_hours / expected_hours）
                if any(nk in kl for nk in _NEG_HOUR_KEYS):
                    continue
                # 键本身就是 YYYY-MM-DD_HH
                ds_k, hh_k = _parse_day_hour_token(ks)
                if ds_k and hh_k:
                    if isinstance(v, dict):
                        if _record_is_available(v):
                            found.setdefault(ds_k, set()).add(hh_k)
                    elif _is_truthy_hour_flag(v):
                        found.setdefault(ds_k, set()).add(hh_k)
                    continue
                # 键是日期 YYYY-MM-DD
                if _DAY_RE.match(ks[:10]) and len(ks) == 10:
                    if isinstance(v, (list, tuple, set)):
                        for item in v:
                            if isinstance(item, dict):
                                _walk(item, ctx_day=ks)
                            else:
                                _add(ks, item)
                    elif isinstance(v, dict):
                        for hk, hv in v.items():
                            hkl = str(hk or '').strip().lower()
                            if any(nk in hkl for nk in _NEG_HOUR_KEYS):
                                continue
                            # 若日期下先按机组号分键，过滤目标机组
                            if want_wt:
                                wt_sub = _norm_wt_token(hk, farm_id)
                                if wt_sub and len(str(hk).strip()) >= 3 and wt_sub != want_wt:
                                    continue
                            if isinstance(hv, (list, tuple, set)):
                                _walk(hv, ctx_day=ks)
                            elif isinstance(hv, dict):
                                if any(fk in hv for fk in ('source', 'exists', 'has_data', 'hasData', 'available', 'valid', 'count', 'size', 'status')):
                                    if _record_is_available(hv):
                                        _add(ks, hk)
                                else:
                                    _walk(hv, ctx_day=ks)
                            elif _is_truthy_hour_flag(hv):
                                _add(ks, hk)
                    elif isinstance(v, (str, int)):
                        _add(ks, v)
                    continue
                # 若外层键是机组号（如 "001", "007", "H07"），仅保留目标机组
                if want_wt and isinstance(v, (dict, list, tuple, set)):
                    wt_key = _norm_wt_token(ks, farm_id)
                    if wt_key and wt_key != want_wt:
                        continue
                # 其它嵌套键（如 farm_id / wt_id / hours / list / items）
                if isinstance(v, (dict, list, tuple, set)):
                    _walk(v, ctx_day=ctx_day)
        elif isinstance(node, (list, tuple, set)):
            for item in node:
                if isinstance(item, dict):
                    _walk(item, ctx_day=ctx_day)
                else:
                    _add(ctx_day, item)

    _walk(inner)
    return {d: sorted(hs) for d, hs in sorted(found.items())}


def fetch_hour_list(user_id, farm_id, wt_id, start_date, end_date):
    """POST /getHighFrequencyHourList 按 ≤7 天自动分段查询某机组有数据的小时列表。"""
    uid = validate_user_id(user_id)
    fid = normalize_farm_id(farm_id)
    wid = normalize_wt_id(wt_id)
    d_start = _parse_day(start_date, '开始日期')
    d_end = _parse_day(end_date, '结束日期')
    if d_start > d_end:
        raise HFDataError('开始日期不能晚于结束日期', 400)
    if (d_end - d_start).days > 62:
        raise HFDataError('单次查询小时列表跨度请不超过 62 天', 400)

    by_day = {}
    raw_preview = ''
    cur = d_start
    while cur <= d_end:
        chunk_end = min(d_end, cur + datetime.timedelta(days=6))
        payload = {
            'user_id': uid,
            'farm_id': fid,
            'wt_id': wid,
            'db_name': _cfg()['db_name'],
            'start_date': cur.isoformat(),
            'end_date': chunk_end.isoformat(),
            'date_range': [cur.isoformat(), chunk_end.isoformat()],
            'time_start': cur.isoformat() + ' 00:00:00',
            'time_end': chunk_end.isoformat() + ' 23:59:59',
            'enable_ftp': False,
        }
        raw = _d2x_request('POST', '/getHighFrequencyHourList', payload, timeout=25.0)
        _check_envelope(raw, '查询可用小时列表失败')
        if not raw_preview:
            try:
                raw_preview = json.dumps(raw, ensure_ascii=False)[:400]
            except Exception:
                raw_preview = str(raw)[:400]
            _logger.info('getHighFrequencyHourList(%s/%s %s~%s) raw=%s', fid, wid, cur, chunk_end, raw_preview)
        chunk_map = _extract_hours_from_payload(raw, target_wt=wid, farm_id=fid)
        for day_s, hrs in chunk_map.items():
            prev = set(by_day.get(day_s, []))
            by_day[day_s] = sorted(prev | set(hrs))
        cur = chunk_end + datetime.timedelta(days=1)

    hours = []
    for day_s in sorted(by_day.keys()):
        for hh in by_day[day_s]:
            hours.append({'day': day_s, 'hour': hh})
    return {
        'farmId': fid,
        'wtId': wid,
        'startDate': d_start.isoformat(),
        'endDate': d_end.isoformat(),
        'byDay': by_day,
        'hours': hours,
        'total': len(hours),
        'rawPreview': raw_preview,
    }


def fetch_completeness_image(user_id, farm_id, center_date):
    """GET /getHighFrequencyDate 获取 ±15 天（不超过今天）的上云数据完整度图片（base64）。"""
    uid = validate_user_id(user_id)
    fid = normalize_farm_id(farm_id)
    d_center = _parse_day(center_date, '日期')
    today = datetime.date.today()
    d_start = d_center - datetime.timedelta(days=15)
    d_end = min(today, d_center + datetime.timedelta(days=15))
    params = urllib.parse.urlencode({
        'user_id': uid,
        'farm_id': fid,
        'db_name': _cfg()['db_name'],
        'start_date': d_start.isoformat(),
        'end_date': d_end.isoformat(),
    })
    raw = _d2x_request('GET', '/getHighFrequencyDate?' + params, None, timeout=20.0)
    _check_envelope(raw, '获取完整度图片失败')
    if isinstance(raw, dict) and isinstance(raw.get('image'), str):
        img_b64 = raw['image']
    else:
        data = raw.get('data') if isinstance(raw, dict) and 'data' in raw else raw
        img_b64 = data if isinstance(data, str) else ''
    return {
        'farmId': fid,
        'startDate': d_start.isoformat(),
        'endDate': d_end.isoformat(),
        'imageBase64': img_b64,
    }


def build_time_window(day_str, hour, range_idx=None):
    """
    构造 parseHadoopToLocal 所需的 (time_start, time_end)。
    - range_idx 为 0~5：10 分钟段（如 12:30:00 → 12:40:00）
    - range_idx 为 None：整小时（如 12:00:00 → 13:00:00）
    """
    d = _parse_day(day_str, '日期')
    try:
        hh = int(hour)
    except (TypeError, ValueError) as exc:
        raise HFDataError('小时无效: %r' % (hour,), 400) from exc
    if hh < 0 or hh > 23:
        raise HFDataError('小时需在 0~23 之间: %d' % hh, 400)

    start_dt = datetime.datetime(d.year, d.month, d.day, hh, 0, 0)
    if range_idx is None or str(range_idx).strip() == '':
        end_dt = start_dt + datetime.timedelta(hours=1)
    else:
        try:
            r_idx = int(range_idx)
        except (TypeError, ValueError) as exc:
            raise HFDataError('10 分钟段索引无效: %r' % (range_idx,), 400) from exc
        if r_idx < 0 or r_idx > 5:
            raise HFDataError('10 分钟段索引需在 0~5 之间: %d' % r_idx, 400)
        start_dt = start_dt + datetime.timedelta(minutes=r_idx * 10)
        end_dt = start_dt + datetime.timedelta(minutes=10)

    return start_dt.strftime('%Y-%m-%d %H:%M:00'), end_dt.strftime('%Y-%m-%d %H:%M:00')


def parse_hf_filename(text):
    """
    解析 HF 文件名：
    - F278H07_202605151230(.parquet) → 10 分钟段（rangeIdx=3, 12:30~12:40）
    - F278H07_20260515_12(.parquet)  → 整小时段（rangeIdx=None, 12:00~13:00）
    """
    raw = str(text or '').strip()
    if not raw:
        raise HFDataError('请输入高频文件名', 400)

    m10 = _HF_10M_RE.search(raw)
    if m10:
        farm_id = m10.group(1).upper()
        wt_id = normalize_wt_id(m10.group(2))
        yyyy, mo, dd, hh, mm = m10.group(3), m10.group(4), m10.group(5), m10.group(6), m10.group(7)
        day_str = '%s-%s-%s' % (yyyy, mo, dd)
        _parse_day(day_str, '文件名日期')
        hh_i = int(hh)
        mm_i = int(mm)
        if not (0 <= hh_i <= 23 and 0 <= mm_i <= 59):
            raise HFDataError('文件名时间无效: %s' % raw, 400)
        range_idx = mm_i // 10 if (mm_i % 10 == 0) else None
        if range_idx is not None:
            t_start, t_end = build_time_window(day_str, hh_i, range_idx)
        else:
            st_dt = datetime.datetime(int(yyyy), int(mo), int(dd), hh_i, mm_i, 0)
            ed_dt = st_dt + datetime.timedelta(minutes=10)
            t_start = st_dt.strftime('%Y-%m-%d %H:%M:00')
            t_end = ed_dt.strftime('%Y-%m-%d %H:%M:00')
        return {
            'farmId': farm_id,
            'wtId': wt_id,
            'day': day_str,
            'hour': str(hh_i).zfill(2),
            'minute': str(mm_i).zfill(2),
            'rangeIdx': range_idx,
            'granularity': '10m',
            'timeStart': t_start,
            'timeEnd': t_end,
            'canonicalName': '%sH%s_%s%s%s%s%s.parquet' % (farm_id, wt_id[-2:] if len(wt_id) == 3 and wt_id.startswith('0') else wt_id, yyyy, mo, dd, str(hh_i).zfill(2), str(mm_i).zfill(2)),
        }

    mh = _HF_HOUR_RE.search(raw)
    if mh:
        farm_id = mh.group(1).upper()
        wt_id = normalize_wt_id(mh.group(2))
        yyyy, mo, dd, hh = mh.group(3), mh.group(4), mh.group(5), mh.group(6)
        day_str = '%s-%s-%s' % (yyyy, mo, dd)
        _parse_day(day_str, '文件名日期')
        hh_i = int(hh)
        if not (0 <= hh_i <= 23):
            raise HFDataError('文件名小时无效: %s' % raw, 400)
        t_start, t_end = build_time_window(day_str, hh_i, None)
        return {
            'farmId': farm_id,
            'wtId': wt_id,
            'day': day_str,
            'hour': str(hh_i).zfill(2),
            'minute': '00',
            'rangeIdx': None,
            'granularity': '1h',
            'timeStart': t_start,
            'timeEnd': t_end,
            'canonicalName': '%sH%s_%s%s%s_%s.parquet' % (farm_id, wt_id[-2:] if len(wt_id) == 3 and wt_id.startswith('0') else wt_id, yyyy, mo, dd, str(hh_i).zfill(2)),
        }

    raise HFDataError('无法识别文件名格式，示例：F278H07_202605151230 或 F278H07_20260515_12.parquet', 400)


def _hf_cache_root():
    d = paths.out_path('_hf_cache')
    os.makedirs(d, exist_ok=True)
    return d


def _safe_farm_dir(farm_id):
    safe_farm = ''.join(c for c in str(farm_id or '') if c.isalnum() or c in '._-')[:40] or 'farm'
    d = os.path.join(_hf_cache_root(), safe_farm)
    os.makedirs(d, exist_ok=True)
    return safe_farm, d


def _ftp_download_path(host, port, user, password, remote_path, dst_path, retries=4, poll_interval=1.0):
    """通过 FTP 二进制模式下载指定远程路径到本地文件，返回 (file_size, cached)。"""
    norm_remote = str(remote_path or '').strip().replace('\\', '/')
    if not norm_remote or '/' not in norm_remote:
        raise HFDataError('FTP 返回路径无效: %s' % remote_path, 502)
    remote_dir, remote_file = norm_remote.rsplit('/', 1)
    if not remote_file or not _validate_safe_segment(remote_file):
        raise HFDataError('FTP 返回文件名无效: %s' % remote_file, 502)

    ftp = ftplib.FTP()
    ftp.encoding = 'utf-8'
    try:
        try:
            ftp.connect(host, int(port), timeout=25)
            ftp.login(user, password)
            ftp.set_pasv(True)
            ftp.voidcmd('TYPE I')
        except Exception as exc:
            raise HFDataError('连接或登录 HF FTP (%s:%s) 失败: %s' % (host, port, exc), 502) from exc

        try:
            ftp.cwd('/' + remote_dir.lstrip('/'))
        except ftplib.error_perm as exc:
            raise HFDataError('FTP 目录不存在或无权限 (%s): %s' % (remote_dir, exc), 404) from exc

        remote_size = None
        last_err = None
        for idx in range(max(1, int(retries))):
            try:
                remote_size = ftp.size(remote_file)
                if remote_size is not None and remote_size > 0:
                    break
            except ftplib.all_errors as exc:
                last_err = exc
            if idx + 1 < retries:
                time.sleep(max(0.1, float(poll_interval)))

        if (remote_size is None or remote_size <= 0):
            try:
                names = ftp.nlst()
            except ftplib.all_errors:
                names = []
            if remote_file not in names:
                raise HFDataError(
                    'FTP 文件尚未就绪或不存在 (%s)%s' % (remote_file, (': ' + str(last_err)) if last_err else ''),
                    404,
                )

        if remote_size and os.path.isfile(dst_path) and os.path.getsize(dst_path) == remote_size:
            return int(remote_size), True

        tmp = dst_path + '.part'
        try:
            with open(tmp, 'wb') as f:
                ftp.retrbinary('RETR ' + remote_file, f.write, blocksize=262144)
            got_size = os.path.getsize(tmp)
            if remote_size and got_size != remote_size:
                raise HFDataError('FTP 下载不完整: 期望 %d 字节，实际 %d 字节' % (remote_size, got_size), 502)
            os.replace(tmp, dst_path)
            return int(got_size), False
        except HFDataError:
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
            raise HFDataError('FTP 下载失败 (%s): %s' % (remote_file, exc), 502) from exc
    finally:
        time.sleep(0.15)
        try:
            ftp.quit()
        except Exception:
            try:
                ftp.close()
            except Exception:
                pass


def fetch_hf_legacy(user_id, farm_id, wt_id, time_start, time_end):
    """
    旧链路：POST /parseHadoopToLocal（二次 JSON 序列化）+ FTP 10.54.16.141:21。
    返回下载结果列表（自动跳过 F278H07_.parquet 空边界占位文件）。
    """
    uid = validate_user_id(user_id)
    fid = normalize_farm_id(farm_id)
    wid = normalize_wt_id(wt_id)
    cfg = _cfg()

    payload = {
        'user_id': uid,
        'db_name': cfg['db_name'],
        'farm_id': fid,
        'wt_id': wid,
        'time_start': str(time_start).strip(),
        'time_end': str(time_end).strip(),
    }
    raw = _d2x_request('POST', '/parseHadoopToLocal', payload, double_encode=True, timeout=120.0)
    _check_envelope(raw, '备高频文件失败')
    files = raw.get('files') if isinstance(raw, dict) else None
    if not isinstance(files, list) or not files:
        raise HFDataError('无法找到可下载的高频文件（该时段可能无数据）', 404)

    valid_files = []
    for fpath in files:
        s = str(fpath or '').strip()
        if not s:
            continue
        base = s.replace('\\', '/').rsplit('/', 1)[-1]
        if _HF_EMPTY_PLACEHOLDER_RE.match(base):
            continue
        valid_files.append(s)

    if not valid_files:
        raise HFDataError('接口仅返回空边界占位文件，该时段可能无有效高频数据', 404)

    results = []
    for remote_path in valid_files:
        parts = remote_path.replace('\\', '/').split('/')
        # 优先按文档约定取倒数第 5 段作为 farm_id，缺省回退请求 farm_id
        path_farm = parts[-5] if len(parts) >= 5 and _FARM_ID_RE.match(parts[-5]) else fid
        safe_farm, farm_dir = _safe_farm_dir(path_farm)
        fname = parts[-1].replace(':', '_')
        dst = os.path.join(farm_dir, fname)
        fsize, cached = _ftp_download_path(
            cfg['ftp_host'], cfg['ftp_port'], cfg['ftp_user'], cfg['ftp_pass'],
            remote_path, dst,
        )
        results.append({
            'mode': 'legacy',
            'farmId': safe_farm,
            'wtId': wid,
            'filename': fname,
            'fileSize': fsize,
            'cached': cached,
            'localPath': dst,
            'remotePath': remote_path,
            'downloadUrl': '/api/hf/file/%s/%s' % (
                urllib.parse.quote(safe_farm, safe=''),
                urllib.parse.quote(fname, safe=''),
            ),
        })
    try:
        cleanup_hf_cache(protected_paths={os.path.abspath(r['localPath']) for r in results})
    except Exception:
        pass
    return results


def fetch_hf_new_hour(user_id, farm_id, wt_id, day_str, hour):
    """
    新链路：POST /prepareHighFrequencyFtpFile → 独立 FTP 网关拉取整小时 parquet → deleteHighFrequencyFtpFile 清理。
    绝不向前端暴露 ftp_pass。
    """
    uid = validate_user_id(user_id)
    fid = normalize_farm_id(farm_id)
    wid = normalize_wt_id(wt_id)
    d = _parse_day(day_str, '日期')
    try:
        hh_int = int(hour)
    except (TypeError, ValueError) as exc:
        raise HFDataError('小时无效: %r' % (hour,), 400) from exc
    if not (0 <= hh_int <= 23):
        raise HFDataError('小时需在 0~23 之间', 400)
    hh = str(hh_int).zfill(2)
    cfg = _cfg()

    payload = {
        'farm_id': fid,
        'wt_id': wid,
        'day': d.isoformat(),
        'hour': hh,
        'db_name': cfg['db_name'],
        'user_id': uid,
        'source': 'hdfs',
        'enable_ftp': False,
    }
    raw = _d2x_request('POST', '/prepareHighFrequencyFtpFile', payload, double_encode=False, timeout=180.0)
    try:
        _check_envelope(raw, '新链路备高频文件失败（%s / %s / %s %s时）' % (fid, wid, d.isoformat(), hh))
    except HFDataError:
        _logger.warning(
            'prepareHighFrequencyFtpFile 业务失败: farm=%s wt=%s day=%s hour=%s resp=%s',
            fid, wid, d.isoformat(), hh, _safe_log_payload(raw) if isinstance(raw, dict) else str(raw)[:200],
        )
        raise
    inner = raw.get('data') if isinstance(raw, dict) and isinstance(raw.get('data'), dict) else raw
    if not isinstance(inner, dict):
        raise HFDataError('新链路响应格式异常', 502)

    ftp_host = str(inner.get('ftp_host') or '').strip()
    try:
        ftp_port = int(inner.get('ftp_port') or 21)
    except (TypeError, ValueError) as exc:
        raise HFDataError('新链路返回的 FTP 端口无效: %r' % (inner.get('ftp_port'),), 502) from exc
    ftp_user = str(inner.get('ftp_user') or '').strip()
    ftp_pass = str(inner.get('ftp_pass') or '')
    ftp_path = str(inner.get('ftp_path') or '').strip()
    if not ftp_host or not ftp_user or not ftp_path:
        raise HFDataError('新链路未返回完整的 FTP 连接信息', 502)

    safe_farm, farm_dir = _safe_farm_dir(fid)
    fname = ftp_path.replace('\\', '/').rsplit('/', 1)[-1].replace(':', '_')
    dst = os.path.join(farm_dir, fname)

    cleanup_ok = False
    try:
        fsize, cached = _ftp_download_path(
            ftp_host, ftp_port, ftp_user, ftp_pass, ftp_path, dst,
        )
    finally:
        try:
            _d2x_request(
                'POST',
                '/deleteHighFrequencyFtpFile',
                {'ftp_path': ftp_path, 'user_id': uid, 'data_type': 'highfreq'},
                double_encode=False,
                timeout=15.0,
            )
            cleanup_ok = True
        except Exception:
            cleanup_ok = False

    try:
        cleanup_hf_cache(protected_paths={os.path.abspath(dst)})
    except Exception:
        pass

    return [{
        'mode': 'new',
        'farmId': safe_farm,
        'wtId': wid,
        'day': d.isoformat(),
        'hour': hh,
        'filename': fname,
        'fileSize': fsize,
        'cached': cached,
        'cleaned': cleanup_ok,
        'localPath': dst,
        'remotePath': ftp_path,
        'downloadUrl': '/api/hf/file/%s/%s' % (
            urllib.parse.quote(safe_farm, safe=''),
            urllib.parse.quote(fname, safe=''),
        ),
    }]


def parquet_engine_available():
    for mod_name in ('pyarrow', 'pandas'):
        try:
            __import__(mod_name)
            return mod_name
        except ImportError:
            continue
    return None


def get_hf_cache_policy():
    """读取 HF 缓存自动清理策略（环境变量可覆写）。"""
    def _env_float(name, default):
        try:
            v = float(os.environ.get(name, default))
            return max(0.0, v)
        except (TypeError, ValueError):
            return float(default)

    def _env_int(name, default):
        try:
            v = int(os.environ.get(name, default))
            return max(0, v)
        except (TypeError, ValueError):
            return int(default)

    return {
        'maxAgeHours': _env_float('HF_CACHE_MAX_AGE_HOURS', DEFAULT_CACHE_MAX_AGE_HOURS),
        'maxMb': _env_float('HF_CACHE_MAX_MB', DEFAULT_CACHE_MAX_MB),
        'maxFiles': _env_int('HF_CACHE_MAX_FILES', DEFAULT_CACHE_MAX_FILES),
    }


def _prune_empty_dirs(root):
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


def list_cached_hf_files(protected_paths=None):
    """列出本地 output/_hf_cache 下已下载的 .parquet 文件。"""
    root = _hf_cache_root()
    prot = {os.path.abspath(p) for p in (protected_paths or ())}
    items = []
    if not os.path.isdir(root):
        return items
    for farm_name in sorted(os.listdir(root)):
        fdir = os.path.join(root, farm_name)
        if not os.path.isdir(fdir):
            continue
        for fn in sorted(os.listdir(fdir)):
            if not fn.lower().endswith('.parquet'):
                continue
            fp = os.path.join(fdir, fn)
            if not os.path.isfile(fp):
                continue
            st = os.stat(fp)
            ap = os.path.abspath(fp)
            items.append({
                'farmId': farm_name,
                'filename': fn,
                'fileSize': int(st.st_size),
                'mtime': datetime.datetime.fromtimestamp(st.st_mtime).strftime('%Y-%m-%d %H:%M:%S'),
                'mtimeTs': float(st.st_mtime),
                'inUse': ap in prot,
                'localPath': fp,
                'downloadUrl': '/api/hf/file/%s/%s' % (
                    urllib.parse.quote(farm_name, safe=''),
                    urllib.parse.quote(fn, safe=''),
                ),
            })
    items.sort(key=lambda x: x['mtimeTs'], reverse=True)
    return items


def get_hf_cache_stats(protected_paths=None):
    items = list_cached_hf_files(protected_paths=protected_paths)
    return {
        'files': items,
        'totalCount': len(items),
        'totalSize': sum(int(x['fileSize']) for x in items),
        'policy': get_hf_cache_policy(),
    }


def cleanup_hf_cache(protected_paths=None, max_age_hours=None, max_mb=None, max_files=None):
    """按保留时长、容量上限与文件数上限自动清理 output/_hf_cache（跳过正在使用的会话文件）。"""
    pol = get_hf_cache_policy()
    age_h = pol['maxAgeHours'] if max_age_hours is None else max(0.0, float(max_age_hours))
    cap_mb = pol['maxMb'] if max_mb is None else max(0.0, float(max_mb))
    cap_files = pol['maxFiles'] if max_files is None else max(0, int(max_files))
    cap_bytes = int(cap_mb * 1024 * 1024) if cap_mb > 0 else 0

    root = _hf_cache_root()
    prot = {os.path.abspath(p) for p in (protected_paths or ())}
    now = time.time()
    deleted_cnt = 0
    freed_bytes = 0

    if not os.path.isdir(root):
        return {'deletedCount': 0, 'freedBytes': 0, 'keptCount': 0, 'keptSize': 0}

    # 先清理超过 1 小时的残余 .part 临时文件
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
            if not fn.lower().endswith('.parquet'):
                continue
            entries.append((st.st_mtime, int(st.st_size), ap, ap in prot))

    # 1) 按过期时间清理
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

    # 2) 超出数量或容量上限时，按 mtime 从旧到新淘汰非占用文件
    kept.sort(key=lambda x: x[0])  # oldest first
    total_cnt = len(kept)
    total_bytes = sum(x[1] for x in kept)
    final_kept = []
    for mtime, fsize, ap, is_prot in kept:
        over_cnt = cap_files > 0 and total_cnt > cap_files
        over_size = cap_bytes > 0 and total_bytes > cap_bytes
        if not is_prot and (over_cnt or over_size):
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

    _prune_empty_dirs(root)
    return {
        'deletedCount': deleted_cnt,
        'freedBytes': freed_bytes,
        'keptCount': len(final_kept),
        'keptSize': sum(x[1] for x in final_kept),
    }


def clear_hf_cache(protected_paths=None, mode='all'):
    """手动清理 HF 缓存：mode='expired' 仅按策略清过期；mode='all' 清空全部未占用缓存。"""
    if str(mode or 'all').strip().lower() == 'expired':
        res = cleanup_hf_cache(protected_paths=protected_paths)
        return {
            'mode': 'expired',
            'deletedCount': res['deletedCount'],
            'freedBytes': res['freedBytes'],
            'skippedProtected': 0,
            'remainingCount': res['keptCount'],
            'remainingSize': res['keptSize'],
        }

    root = _hf_cache_root()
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
                if not fn.lower().endswith(('.parquet', '.part')):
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
        _prune_empty_dirs(root)
    return {
        'mode': 'all',
        'deletedCount': deleted_cnt,
        'freedBytes': freed_bytes,
        'skippedProtected': skipped_prot,
        'remainingCount': rem_cnt,
        'remainingSize': rem_bytes,
    }


def delete_cached_hf_file(farm_id, filename, protected_paths=None):
    """删除单个已缓存的 HF .parquet 文件（拒绝删除当前打开中的会话文件）。"""
    target = resolve_cached_hf_file(farm_id, filename)
    prot = {os.path.abspath(p) for p in (protected_paths or ())}
    if os.path.abspath(target) in prot:
        raise HFDataError('该高频文件正在当前绘图工作区中打开，请先关闭该文件后再删除', 409)
    fsize = int(os.path.getsize(target))
    os.remove(target)
    _prune_empty_dirs(_hf_cache_root())
    return {'deleted': True, 'farmId': farm_id, 'filename': filename, 'freedBytes': fsize}


def resolve_cached_hf_file(farm_id, filename):
    """安全解析本地缓存的 HF 文件绝对路径，防止路径穿越。"""
    if not _validate_safe_segment(farm_id) or not _validate_safe_segment(filename):
        raise HFDataError('非法的缓存文件路径参数', 400)
    if not str(filename).lower().endswith('.parquet'):
        raise HFDataError('仅允许下载 .parquet 文件', 400)
    root = os.path.abspath(_hf_cache_root())
    target = os.path.abspath(os.path.join(root, farm_id, filename))
    if not target.startswith(root + os.sep) or not os.path.isfile(target):
        raise HFDataError('缓存文件不存在: %s/%s' % (farm_id, filename), 404)
    return target
