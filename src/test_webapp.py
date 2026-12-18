# -*- coding: utf-8 -*-
"""
test_webapp.py —— Web 版 FastAPI 接口自动化回归测试（零额外依赖）

用法:
    python src/test_webapp.py
    python src/test_webapp.py --url http://127.0.0.1:8080
"""

import argparse
import gzip
import json
import math
import os
import re
import socket
import sys
import threading
import time
import urllib.error
import urllib.request

SRC_DIR = os.path.dirname(os.path.abspath(__file__))
if SRC_DIR not in sys.path:
    sys.path.insert(0, SRC_DIR)

SAMPLE_NAME = 'F374b16_2026_11_26_13_14_300312_E.sec'


class _NoRedirectHandler(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def _req(base, method, path, body=None, headers=None, follow_redirect=True):
    hdrs = dict(headers or {})
    data = None
    if body is not None:
        if isinstance(body, (dict, list)):
            data = json.dumps(body).encode('utf-8')
            hdrs.setdefault('Content-Type', 'application/json')
        elif isinstance(body, bytes):
            data = body
        else:
            data = str(body).encode('utf-8')
    req = urllib.request.Request(base + path, data=data, headers=hdrs, method=method)
    opener = urllib.request.build_opener() if follow_redirect else urllib.request.build_opener(_NoRedirectHandler())
    try:
        with opener.open(req, timeout=30) as resp:
            raw = resp.read()
            rh = {k.lower(): v for k, v in resp.headers.items()}
            if rh.get('content-encoding') == 'gzip':
                raw = gzip.decompress(raw)
            return resp.status, rh, raw
    except urllib.error.HTTPError as e:
        raw = e.read()
        rh = {k.lower(): v for k, v in e.headers.items()}
        return e.code, rh, raw


def _start_ephemeral_server():
    import uvicorn
    import web_app

    sock = socket.socket()
    sock.bind(('127.0.0.1', 0))
    port = sock.getsockname()[1]
    sock.close()

    cfg = uvicorn.Config(web_app.app, host='127.0.0.1', port=port, log_level='error')
    srv = uvicorn.Server(cfg)
    th = threading.Thread(target=srv.run, daemon=True)
    th.start()
    base = f'http://127.0.0.1:{port}'
    for _ in range(50):
        try:
            st, _, _ = _req(base, 'GET', '/api/health')
            if st == 200:
                return base, srv
        except Exception:
            pass
        time.sleep(0.1)
    raise RuntimeError('临时测试服务启动超时')


def run_tests(base):
    # 0. 鉴权拦截与登录页测试
    st, hdrs, _ = _req(base, 'GET', '/', follow_redirect=False)
    assert st == 302 and '/login' in hdrs.get('location', ''), f'expected 302 -> /login, got {st} {hdrs.get("location")}'

    st, hdrs, raw = _req(base, 'GET', '/login')
    login_txt = raw.decode('utf-8')
    assert st == 200 and 'id="loginForm"' in login_txt and 'id="password"' in login_txt

    st, _, _ = _req(base, 'GET', '/api/mappings')
    assert st == 401, f'expected 401 unauthenticated /api/mappings, got {st}'

    st, _, _ = _req(base, 'POST', '/api/login', {'password': 'wrong'})
    assert st == 401, f'expected 401 on wrong password, got {st}'

    st, hdrs, raw = _req(base, 'POST', '/api/login', {'password': '1234'})
    assert st == 200 and json.loads(raw).get('ok') is True
    m_ck = re.search(r'(pitch_auth=[^;]+)', hdrs.get('set-cookie', ''))
    assert m_ck, f'missing pitch_auth cookie in {hdrs.get("set-cookie")}'
    auth_cookie = m_ck.group(1)
    # 登录凭证需持久化：重启服务后仍可用（无需再次输入密码）
    import web_app as _W
    _store = _W._auth_store_path()
    assert _store and os.path.isfile(_store), 'auth token store file missing'
    _tok = auth_cookie.split('=', 1)[1]
    assert _tok in _W._load_auth_tokens(), 'token not persisted to disk'
    _ck = hdrs.get('set-cookie', '')
    assert 'Max-Age=' in _ck and int(re.search(r'Max-Age=(\d+)', _ck).group(1)) >= 86400

    def req_auth(method, path, body=None, headers=None, follow_redirect=True):
        h = dict(headers or {})
        h['Cookie'] = auth_cookie
        return _req(base, method, path, body=body, headers=h, follow_redirect=follow_redirect)

    # 1. 首页与配置页 HTML、自动 mtime 版本号、防缓存头、页签与面板对齐
    st, hdrs, raw = req_auth('GET', '/')
    txt = raw.decode('utf-8')
    assert st == 200
    assert 'no-store' in hdrs.get('cache-control', '')
    for mod in ('core.js', 'tree.js', 'plot.js', 'tabs.js', 'init.js'):
        assert re.search(r'/static/js/%s\?v=\d+' % re.escape(mod), txt), f'missing {mod}'
    tabs = re.findall(r'data-tab="([^"]+)"', txt)
    panes = re.findall(r'id="pane-([^"]+)"', txt)
    assert tabs == panes, f'tabs {tabs} != panes {panes}'
    assert tabs[-1] == 'stats', f'stats should be last tab, got {tabs}'

    st, hdrs, raw = req_auth('GET', '/config')
    cfg_txt = raw.decode('utf-8')
    assert st == 200
    assert 'no-store' in hdrs.get('cache-control', '')
    assert 'paneVendorFault' in cfg_txt
    assert re.search(r'/static/config\.js\?v=\d+', cfg_txt)

    # 2. 健康检查与安全边界（未认证不暴露路径；已带 ?v= 的静态 JS 可缓存；样本接口已移除 & 异常上传拒绝）
    st, _, raw_pub_h = _req(base, 'GET', '/api/health')
    pub_h = json.loads(raw_pub_h)
    assert st == 200 and pub_h.get('ok') is True
    assert 'decodeTxt' not in pub_h and 'samples' not in pub_h and 'sessions' not in pub_h, pub_h

    st, _, raw = req_auth('GET', '/api/health')
    auth_h = json.loads(raw)
    assert st == 200 and auth_h.get('ok') is True and 'decodeTxt' in auth_h, auth_h

    m_js = re.search(r'(/static/js/core\.js\?v=\d+)', txt)
    assert m_js
    st, js_hdrs, _ = req_auth('GET', m_js.group(1))
    assert st == 200 and 'no-store' not in js_hdrs.get('cache-control', '') and 'max-age=' in js_hdrs.get('cache-control', ''), js_hdrs

    # 校验 /api/series 参数上限（>64 拒绝）与无效类型（422）
    st, _, _ = req_auth('POST', '/api/series', {'sessionId': 'x', 'keys': [{'axis': 1, 'key': 'k'}] * 65})
    assert st == 400, f'expected 400 for >64 series keys, got {st}'
    st, _, _ = req_auth('POST', '/api/series', {'sessionId': 'x', 'keys': [{'axis': 'bad', 'key': 'k'}]})
    assert st == 422, f'expected 422 for bad axis type, got {st}'

    st, _, _ = req_auth('GET', '/api/samples')
    assert st == 404, f'expected 404 for removed /api/samples, got {st}'

    boundary = '----TestBoundary12345'
    mp = (
        f'--{boundary}\r\n'
        'Content-Disposition: form-data; name="file"; filename="bad.csv"\r\n'
        'Content-Type: text/csv\r\n\r\na,b\n1,2\n\r\n'
        f'--{boundary}--\r\n'
    ).encode('utf-8')
    st, _, _ = req_auth('POST', '/api/upload', mp, {'Content-Type': f'multipart/form-data; boundary={boundary}'})
    assert st == 400, f'expected 400 for non-buffer .csv upload, got {st}'

    mp_bad = (
        f'--{boundary}\r\n'
        'Content-Disposition: form-data; name="file"; filename="data.xlsx"\r\n'
        'Content-Type: application/octet-stream\r\n\r\nXXXX\r\n'
        f'--{boundary}--\r\n'
    ).encode('utf-8')
    st, _, _ = req_auth('POST', '/api/upload', mp_bad, {'Content-Type': f'multipart/form-data; boundary={boundary}'})
    assert st == 400, f'expected 400 for .xlsx upload, got {st}'

    # 2b. 主控 buffer 解密宽表 CSV 可上传并解析
    mini_lines = ['V1.0.98.3,WTC-Para:mini']
    mini_lines.append('Timestamp,gPitPosEnc1[0],gDriverErrorWord1,guPit_StatWord[0]')
    for i in range(10):
        mini_lines.append('2026-01-02/03:04:05.%03d,%d,0,1' % (i * 20, 100 + i))
    mini_csv = ('\r\n'.join(mini_lines) + '\r\n').encode('utf-8')
    mp_csv = (
        f'--{boundary}\r\n'
        'Content-Disposition: form-data; name="file"; filename="mini_buffer.csv"\r\n'
        'Content-Type: text/csv\r\n\r\n'
    ).encode('utf-8') + mini_csv + f'\r\n--{boundary}--\r\n'.encode('utf-8')
    st, _, raw = req_auth('POST', '/api/upload', mp_csv, {'Content-Type': f'multipart/form-data; boundary={boundary}'})
    assert st == 200, f'expected 200 for buffer CSV upload, got {st}: {raw[:300]}'
    ov_csv = json.loads(raw)
    csv_sid = ov_csv['sessionId']
    assert ov_csv['meta'].get('source') == 'csv', f"source != csv: {ov_csv['meta'].get('source')}"
    assert ov_csv['meta']['totalLines'] == 10, ov_csv['meta']['totalLines']
    assert ov_csv['meta']['nChannels'] == 3, ov_csv['meta']['nChannels']
    assert abs(ov_csv['meta']['duration'] - 0.18) < 1e-6, ov_csv['meta']['duration']
    st, _, raw = req_auth('POST', '/api/series',
                          {'sessionId': csv_sid, 'keys': [{'axis': 1, 'key': 'gPitPosEnc1[0]'}], 'maxPoints': 100})
    assert st == 200
    ser = json.loads(raw)['series'][0]
    assert ser.get('ok') is True, f'CSV series not ok: {ser.get("key")}'
    ys = [v for v in ser['values'] if v is not None]
    assert ys and abs(max(ys) - 109) < 1e-6, f'CSV series wrong: {ser["values"][:3]}'
    st, _, raw = req_auth('GET', f'/api/snapshot/{csv_sid}')
    assert st == 200, f'snapshot on CSV session failed: {st}'

    # 3. 上传加载 .sec + GZip 压缩 + /api/series (含 RMS)
    sec_path = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'samples', SAMPLE_NAME)
    with open(sec_path, 'rb') as sf:
        sec_bytes = sf.read()
    mp_sec = (
        f'--{boundary}\r\n'
        f'Content-Disposition: form-data; name="file"; filename="{SAMPLE_NAME}"\r\n'
        'Content-Type: application/octet-stream\r\n\r\n'
    ).encode('utf-8') + sec_bytes + f'\r\n--{boundary}--\r\n'.encode('utf-8')
    st, _, raw = req_auth('POST', '/api/upload', mp_sec, {'Content-Type': f'multipart/form-data; boundary={boundary}'})
    assert st == 200
    ov_sec = json.loads(raw)
    sid = ov_sec['sessionId']
    assert ov_sec['meta']['errorPoint'] == 1541
    assert ov_sec['meta']['placeholderRows'] == [1541]
    assert abs(ov_sec['meta']['triggerTime'] - 600.184) < 0.002, ov_sec['meta']['triggerTime']

    # 验证 /api/snapshot 默认时刻与 triggerTime 对齐到占位行上一行（idx=1540, t=600.184s），且 proto 占位行为 None
    st, _, raw = req_auth('GET', f'/api/snapshot/{sid}')
    assert st == 200
    snap_sec = json.loads(raw)
    assert abs(snap_sec['t'] - ov_sec['meta']['triggerTime']) < 1e-6, (
        f"snapshot t {snap_sec['t']} != triggerTime {ov_sec['meta']['triggerTime']}"
    )

    st, _, raw = req_auth(
        'POST', '/api/series',
        {'sessionId': sid, 'keys': [{'axis': 1, 'key': 'guPit_StatWord[0]_raw'}], 'maxPoints': 5000, 'start': 600.1, 'end': 600.3},
    )
    assert st == 200
    sw_ser = json.loads(raw)
    ph_vals = [v for t_i, v in zip(sw_ser['t'], sw_ser['series'][0]['values']) if t_i == ov_sec['meta']['triggerTime']]
    assert len(ph_vals) == 2 and ph_vals[0] is not None and ph_vals[1] is None, f'placeholder proto row should be None: {ph_vals}'

    st, hdrs, raw = req_auth(
        'POST', '/api/series',
        {'sessionId': sid, 'keys': [{'axis': 1, 'key': 'gPitPosEnc1[0]'}], 'maxPoints': 500},
        headers={'Accept-Encoding': 'gzip'},
    )
    assert st == 200
    assert hdrs.get('content-encoding') == 'gzip', f'expected gzip, got {hdrs.get("content-encoding")}'
    stats = json.loads(raw)['series'][0]['stats']
    assert 'rms' in stats and math.isfinite(stats['rms'])
    expected_rms = math.sqrt(stats['mean'] ** 2 + stats['std'] ** 2)
    assert abs(stats['rms'] - expected_rms) < 1e-4, f"rms mismatch: {stats['rms']} vs {expected_rms}"

    # 4. 通讯质量 20ms 区段分析 + 100ms 阈值 + 图形时间线 modeSegments / tMin / tMax
    st, _, raw = req_auth('GET', f'/api/events/{sid}')
    assert st == 200
    ev_data = json.loads(raw)
    cq = ev_data['commQuality']
    assert cq['hasAlert'] is False
    assert cq['overallGrade'] == '优秀', f"unexpected grade: {cq}"
    assert len(cq['incidents']) == 0, f"unexpected incidents: {cq['incidents']}"
    ms = ev_data.get('modeSegments', {})
    assert ms and any(len(ms.get(str(a), [])) > 0 for a in (1, 2, 3)), f'expected modeSegments, got {ms}'
    assert isinstance(ev_data.get('tMin'), (int, float)) and isinstance(ev_data.get('tMax'), (int, float))
    assert ev_data['tMax'] > ev_data['tMin'], f"bad time bounds: {ev_data.get('tMin')}..{ev_data.get('tMax')}"

    # 5. 分轴混合供应商重载 + tripCount 准确性（待定供应商 gnxk 不误报 SEPE25 tripCount）
    st, _, raw = req_auth(
        'POST', f'/api/reload/{sid}',
        {'mapping': 'X3', 'vendor': {'1': 'sepe25', '2': 'gnxk', '3': 'sungrow'}},
    )
    assert st == 200
    rel_data = json.loads(raw)
    new_sid = rel_data['sessionId']
    cov = rel_data['pfuCoverage']
    assert cov['1']['vendorKey'] == 'sepe25'
    assert cov['2']['vendorKey'] == 'gnxk' and cov['2']['pending'] is False
    assert cov['3']['vendorKey'] == 'sungrow'

    st, _, raw = req_auth('GET', f'/api/snapshot/{new_sid}')
    assert st == 200
    ax2_fault = next(f for f in json.loads(raw)['faults'] if f['axis'] == 2)
    assert ax2_fault['active'][0]['code'] == 'Bit12'
    assert ax2_fault['active'][0]['level'] == 'bit'

    st, _, raw = req_auth(
        'POST', '/api/series',
        {'sessionId': new_sid, 'keys': [{'axis': 2, 'key': 'PFU32_2_tripCount'}], 'maxPoints': 500},
    )
    assert st == 200
    assert json.loads(raw)['series'][0]['stats']['max'] == 0.0

    # 6. 供应商故障字编辑 API（保存 → 生效 → 恢复默认）
    st, _, raw = req_auth('GET', '/api/vendor_faults/gnxk')
    assert st == 200
    vf_data = json.loads(raw)
    assert vf_data['pending'] is False
    bits = vf_data['bits']
    for b in bits:
        if b['bit'] == 12:
            b.update({'code': 'GNXK_12', 'desc': 'TestFault12', 'level': 'trip'})
    st, _, raw = req_auth('POST', '/api/vendor_faults/gnxk', {'name': '国能信控', 'frame_mode': 'l30', 'bits': bits})
    assert st == 200 and json.loads(raw)['spec']['pending'] is False

    st, _, raw = req_auth('POST', f'/api/reload/{new_sid}', {'mapping': 'X3', 'vendor': {'2': 'gnxk'}})
    assert st == 200
    reloaded_sid = json.loads(raw)['sessionId']
    st_old, _, _ = req_auth('GET', f'/api/session/{new_sid}')
    assert st_old == 404, f'expected old sid {new_sid} cleaned after reload, got {st_old}'
    st, _, raw = req_auth('GET', f'/api/snapshot/{reloaded_sid}')
    ax2_f2 = next(f for f in json.loads(raw)['faults'] if f['axis'] == 2)
    assert ax2_f2['active'][0]['code'] == 'GNXK_12'

    st, _, raw = req_auth('DELETE', '/api/vendor_faults/gnxk')
    assert st == 200 and json.loads(raw)['spec']['pending'] is False

    # 6b. 状态字/控制字位表编辑 API（保存 → 解码生效 → 恢复默认）
    st, _, raw = req_auth('GET', '/api/bit_tables')
    assert st == 200
    bt_list = json.loads(raw)['tables']
    assert len(bt_list) == 9, f'期望 9 张位表/枚举表，实际 {len(bt_list)}'
    assert any(t['name'] == 'STATUS3_MANUFACTURE' and t['kind'] == 'enum' for t in bt_list), '应包含 STATUS3_MANUFACTURE 枚举表'
    assert not any(t['name'] == 'DRIVE_STATE_ENUM' for t in bt_list), '无协议依据的枚举表应已删除'
    assert next(t for t in bt_list if t['name'] == 'STATUS2_BITS')['customized'] is False

    st, _, raw = req_auth('GET', '/api/bit_tables/STATUS2_BITS')
    assert st == 200
    bt = json.loads(raw)
    assert len(bt['rows']) == 16, '位表应补齐 bit0~bit15'
    assert bt['rows'][12]['sym'] == 'Reserved'
    rows = bt['rows']
    rows[12].update({'sym': 'CapModuleTest', 'desc': '位表编辑测试'})
    st, _, raw = req_auth('POST', '/api/bit_tables/STATUS2_BITS', {'rows': rows})
    assert st == 200
    assert json.loads(raw)['table']['customized'] is True

    # 重新解码后新位定义应出现在信号清单中
    st, _, raw = req_auth('POST', f'/api/reload/{reloaded_sid}', {'mapping': 'X3', 'vendor': {'2': 'gnxk'}})
    assert st == 200
    reloaded_sid = json.loads(raw)['sessionId']
    st, _, raw = req_auth('GET', f'/api/signals/{reloaded_sid}')
    assert st == 200
    all_keys = [it['key']
                for ax in json.loads(raw)['axes']
                for g in ax['groups']
                for it in g['signals']]
    assert any('bit12_CapModuleTest' in k for k in all_keys), '位表修改未生效到解码结果'

    # gPitch{n}Status1 = 协议表13 PitchStatus1，应按位展开（不再有 0~3 枚举派生信号）
    assert not any('Status1_decoded' in k for k in all_keys), '不应残留 Status1 枚举派生信号'
    assert any('Status1.bit0_STAT_Enpo' in k for k in all_keys), 'Status1 应按位展开'
    assert any('gPitch1Status1_raw' in k for k in all_keys), 'Status1 原始整字应存在'

    # 全空位表应被拒绝
    empty_rows = [{'bit': b, 'sym': '', 'desc': ''} for b in range(16)]
    st, _, _ = req_auth('POST', '/api/bit_tables/STATUS2_BITS', {'rows': empty_rows})
    assert st == 400, f'全空位表应返回 400，实际 {st}'

    st, _, raw = req_auth('DELETE', '/api/bit_tables/STATUS2_BITS')
    assert st == 200
    bt_reset = json.loads(raw)['table']
    assert bt_reset['customized'] is False
    assert next(r for r in bt_reset['rows'] if r['bit'] == 12)['sym'] == 'Reserved'

    # 7. 解密原始宽表 CSV 导出及速度校验
    t0 = time.perf_counter()
    st, hdrs, raw = req_auth('GET', f'/api/export/{reloaded_sid}')
    dt = time.perf_counter() - t0
    assert st == 200
    assert '_raw.csv' in hdrs.get('content-disposition', '')
    lines = raw.decode('utf-8').splitlines()
    assert len(lines) > 3000
    assert lines[0].lstrip('\ufeff').startswith('Timestamp,')
    # 原始七列时间分量不应再出现在导出表头
    _hdr = lines[0].lstrip('\ufeff').split(',')
    for _k in ('Year', 'Month', 'Day', 'Hour', 'Minute', 'Second', 'Millisecond'):
        assert _k not in _hdr, f'{_k} 不应出现在导出表头'
    # 首行数据时间戳应为 YYYY-MM-DD HH:MM:SS.mmm
    import re as _re
    assert _re.match(r'^\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}\.\d{3},',
                     lines[1]), lines[1][:60]

    # 7a. 中文文件名上传并导出 CSV 不报 500
    zh_name = '变桨测试_01.sec'
    mp_zh = (
        f'--{boundary}\r\n'
        f'Content-Disposition: form-data; name="file"; filename="{zh_name}"\r\n'
        'Content-Type: application/octet-stream\r\n\r\n'
    ).encode('utf-8') + sec_bytes + f'\r\n--{boundary}--\r\n'.encode('utf-8')
    st, _, raw_zh = req_auth('POST', '/api/upload', mp_zh, {'Content-Type': f'multipart/form-data; boundary={boundary}'})
    assert st == 200
    zh_sid = json.loads(raw_zh)['sessionId']
    st, hdrs_zh, raw_csv_zh = req_auth('GET', f'/api/export/{zh_sid}')
    assert st == 200, f'expected 200 for Chinese filename CSV export, got {st}'
    assert "filename*=UTF-8''" in hdrs_zh.get('content-disposition', '')
    req_auth('DELETE', f'/api/session/{zh_sid}')

    # 7b. 主动关闭会话并释放内存
    st, _, raw = req_auth('DELETE', f'/api/session/{reloaded_sid}')
    assert st == 200 and json.loads(raw)['closed'] is True
    st_after, _, _ = req_auth('GET', f'/api/session/{reloaded_sid}')
    assert st_after == 404, f'expected deleted sid {reloaded_sid} to return 404, got {st_after}'

    # 7c. 在线 Buffer 获取模块与 API（模拟 D2X GET+JSON 与 FTP 下载打开）
    import http.server as _http_srv
    import threading as _thr
    import tempfile as _tmp
    import ftplib as _ftplib
    import online_buffer as OB

    _mock_req_bodies = []

    class _MockD2XHandler(_http_srv.BaseHTTPRequestHandler):
        def do_GET(self):
            ln = int(self.headers.get('Content-Length') or 0)
            body = self.rfile.read(ln).decode('utf-8') if ln else ''
            _mock_req_bodies.append((self.path, body))
            if self.path.endswith('/getFarmPlatform'):
                out = {'code': 200, 'data': {'F337_云南罗平': 'X1', 'F374_示例风场': 'X3'}, 'msg': 'success'}
            elif self.path.endswith('/getBufferFault'):
                out = {
                    'code': 200,
                    'msg': 'success',
                    'data': {
                        '202608': {
                            'X1': {
                                '次数_0043_偏航电机供电保护异常故障': {
                                    'F337_云南罗平西风电场二期': [
                                        '偏航电机供电保护异常故障_F337b8_2026_11_16_11_15_60032_E.sec'
                                    ]
                                },
                                '次数_0012_轴1变桨电机过载故障': {
                                    'F337_云南罗平西风电场二期': [
                                        '轴1变桨电机过载故障_F337b8_2026_11_18_09_20.csv'
                                    ]
                                },
                            },
                            'X3': {
                                '次数_0005_变桨通讯超时': {
                                    'F374_测试风场': [
                                        '变桨通讯超时_F374b16_2026_11_26_13_14_300312_E.sec'
                                    ]
                                },
                                '次数_0008_变桨轴承自动润滑故障': {
                                    'F374_测试风场': [
                                        '变桨轴承自动润滑故障_F374b16_2026_11_27_08_30_300315_E.sec'
                                    ]
                                },
                            },
                        }
                    },
                }
            else:
                self.send_response(404)
                self.end_headers()
                return
            raw_out = json.dumps(out, ensure_ascii=False).encode('utf-8')
            self.send_response(200)
            self.send_header('Content-Type', 'application/json')
            self.send_header('Content-Length', str(len(raw_out)))
            self.end_headers()
            self.wfile.write(raw_out)

        def log_message(self, *args):
            pass

    _d2x_srv = _http_srv.ThreadingHTTPServer(('127.0.0.1', 0), _MockD2XHandler)
    _d2x_port = _d2x_srv.server_address[1]
    _thr.Thread(target=_d2x_srv.serve_forever, daemon=True).start()
    _old_d2x_env = os.environ.get('D2X_BASE_URL')
    os.environ['D2X_BASE_URL'] = f'http://127.0.0.1:{_d2x_port}'
    try:
        st, _, raw = req_auth('GET', '/api/online/platforms')
        assert st == 200
        plats = json.loads(raw)
        assert plats['remoteOk'] is True and 'X1' in plats['platforms'] and 'X3' in plats['platforms']

        st, _, raw = req_auth('POST', '/api/online/query', {
            'startDate': '2026-11-01', 'endDate': '2026-11-30',
            'platform': 'X3', 'fault': '变桨', 'farm': '',
        })
        assert st == 200, raw
        qres = json.loads(raw)
        assert qres['total'] == 1, qres
        assert qres['items'][0]['platform'] == 'X3'
        assert '变桨' in qres['items'][0]['faultName']
        assert qres['items'][0]['occurTime'] == '2026-11-26 13:14'
        assert qres['items'][0]['ftpPath'] == '/D2X_temp/buffer/202608/X3/次数_0005_变桨通讯超时/F374_测试风场/变桨通讯超时_F374b16_2026_11_26_13_14_300312_E.sec'
        assert any(p.endswith('/getBufferFault') and '"变桨"' in b for p, b in _mock_req_bodies)

        # 验证不限机型时可同时匹配 .sec 与 .csv（且 .csv 发生时间解析正确）
        st, _, raw = req_auth('POST', '/api/online/query', {
            'startDate': '2026-11-01', 'endDate': '2026-11-30',
            'platform': '', 'fault': '变桨', 'farm': '',
        })
        assert st == 200
        qall = json.loads(raw)
        assert qall['total'] == 2, qall
        csv_item = next(x for x in qall['items'] if x['ext'] == '.csv')
        assert csv_item['occurTime'] == '2026-11-18 09:20', csv_item

        # 验证手动修改正向过滤（偏航）及多词正/反向组合过滤
        st, _, raw = req_auth('POST', '/api/online/query', {
            'startDate': '2026-11-01', 'endDate': '2026-11-30',
            'platform': '', 'fault': '偏航', 'farm': '',
        })
        assert st == 200
        qyaw = json.loads(raw)
        assert qyaw['total'] == 1 and '偏航' in qyaw['items'][0]['faultName'], qyaw

        # 反向过滤默认排除“润滑”；清空反向过滤后应包含润滑记录
        st, _, raw = req_auth('POST', '/api/online/query', {
            'startDate': '2026-11-01', 'endDate': '2026-11-30',
            'platform': 'X3', 'fault': '变桨', 'excludeFault': '', 'farm': '',
        })
        assert st == 200
        assert json.loads(raw)['total'] == 2

        # 正向多词 OR + 反向多词空格隔开排除（润滑 通讯）
        st, _, raw = req_auth('POST', '/api/online/query', {
            'startDate': '2026-11-01', 'endDate': '2026-11-30',
            'platform': '', 'fault': '变桨 偏航', 'faultMode': 'or',
            'excludeFault': '润滑 通讯', 'farm': '',
        })
        assert st == 200
        qcombo = json.loads(raw)
        assert qcombo['total'] == 2, qcombo
        assert {x['faultName'] for x in qcombo['items']} == {'轴1变桨电机过载故障', '偏航电机供电保护异常故障'}

        # 正向多词 AND（必须同时包含 变桨 与 过载）
        st, _, raw = req_auth('POST', '/api/online/query', {
            'startDate': '2026-11-01', 'endDate': '2026-11-30',
            'platform': '', 'fault': '变桨 过载', 'faultMode': 'and',
            'excludeFault': '润滑', 'farm': '',
        })
        assert st == 200
        qand = json.loads(raw)
        assert qand['total'] == 1 and qand['items'][0]['faultName'] == '轴1变桨电机过载故障', qand

        # 模拟 FTP size() 轮询与 retrbinary 下载并通过 /api/online/open 解码打开
        class _FakeFTP:
            def __init__(self):
                self.cwds = []
                self.size_calls = 0
                self.encoding = 'utf-8'
            def connect(self, host, port, timeout=20): pass
            def login(self, user, pwd): pass
            def set_pasv(self, v): pass
            def cwd(self, p): self.cwds.append(p)
            def size(self, fn):
                self.size_calls += 1
                if self.size_calls == 1:
                    raise _ftplib.error_perm('550 not ready yet')
                return len(sec_bytes)
            def retrbinary(self, cmd, cb, blocksize=262144):
                cb(sec_bytes)
            def quit(self): pass
            def close(self): pass

        _orig_ftp = OB.ftplib.FTP
        OB.ftplib.FTP = _FakeFTP
        try:
            with _tmp.TemporaryDirectory() as _ol_dir:
                local_p, got_sz, cached = OB.download_buffer_from_ftp(
                    '202608', 'X3', '次数_0005_变桨通讯超时', 'F374_测试风场',
                    '变桨通讯超时_F374b16_2026_11_26_13_14_300312_E.sec',
                    dest_dir=_ol_dir, retries=2, poll_interval=0.05,
                )
                assert got_sz == len(sec_bytes) and cached is False and os.path.isfile(local_p)
                _, got_sz2, cached2 = OB.download_buffer_from_ftp(
                    '202608', 'X3', '次数_0005_变桨通讯超时', 'F374_测试风场',
                    '变桨通讯超时_F374b16_2026_11_26_13_14_300312_E.sec',
                    dest_dir=_ol_dir, retries=2, poll_interval=0.05,
                )
                assert cached2 is True and got_sz2 == len(sec_bytes)

            st, _, raw = req_auth('POST', '/api/online/open', {
                'month': '202608', 'platform': 'X3',
                'timesFault': '次数_0005_变桨通讯超时',
                'farm': 'F374_测试风场',
                'filename': '变桨通讯超时_F374b16_2026_11_26_13_14_300312_E.sec',
                'mapping': 'X3',
            })
            assert st == 200, raw
            ol_ov = json.loads(raw)
            assert ol_ov['sessionId'] and ol_ov['onlineSource']['fileSize'] == len(sec_bytes)
            req_auth('DELETE', f"/api/session/{ol_ov['sessionId']}")

            # 非法路径段应返回 400
            st, _, _ = req_auth('POST', '/api/online/open', {
                'month': '../etc', 'platform': 'X3',
                'timesFault': '次数_0005_变桨通讯超时',
                'farm': 'F374_测试风场',
                'filename': 'a.sec',
            })
            assert st == 400
        finally:
            OB.ftplib.FTP = _orig_ftp
    finally:
        _d2x_srv.shutdown()
        _d2x_srv.server_close()
        if _old_d2x_env is None:
            os.environ.pop('D2X_BASE_URL', None)
        else:
            os.environ['D2X_BASE_URL'] = _old_d2x_env

    # 8. 退出登录失效旧 Cookie + 多次错误登录触发退避限流 + 改密失效旧 token
    st, _, _ = req_auth('POST', '/api/logout')
    assert st == 200
    st, _, _ = req_auth('GET', '/api/mappings')
    assert st == 401

    st, hdrs2, _ = _req(base, 'POST', '/api/login', {'password': _W.AUTH_PASSWORD})
    assert st == 200
    m_ck2 = re.search(r'(pitch_auth=[^;]+)', hdrs2.get('set-cookie', ''))
    assert m_ck2
    old_pwd = _W.AUTH_PASSWORD
    try:
        _W.AUTH_PASSWORD = 'new_changed_pwd'
        st, _, _ = _req(base, 'GET', '/api/mappings', headers={'Cookie': m_ck2.group(1)})
        assert st == 401, f'expected old token invalidated after password change, got {st}'
    finally:
        _W.AUTH_PASSWORD = old_pwd
        _W._LOGIN_FAILS.clear()

    try:
        got_429 = False
        for _ in range(6):
            st_f, _, _ = _req(base, 'POST', '/api/login', {'password': 'wrong_attempt'})
            if st_f == 429:
                got_429 = True
                break
        assert got_429, 'expected 429 rate-limit after consecutive failed logins'
    finally:
        _W._LOGIN_FAILS.clear()
    print(f'[PASS] All Web API regression tests passed! (raw CSV export: {len(lines)} rows in {dt:.2f}s)')


if __name__ == '__main__':
    ap = argparse.ArgumentParser()
    ap.add_argument('--url', default='')
    args = ap.parse_args()
    srv = None
    try:
        base_url = args.url.rstrip('/') if args.url else None
        if not base_url:
            base_url, srv = _start_ephemeral_server()
        run_tests(base_url)
    finally:
        if srv is not None:
            srv.should_exit = True
