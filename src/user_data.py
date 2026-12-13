# -*- coding: utf-8 -*-
"""
user_data.py —— 打包版用户数据目录的同步与迁移

打包后（web_desktop / web_sidecar）程序自带资源在只读的 _MEIPASS 里，
可写数据放在 %APPDATA%\\SPOT。启动时把随包资源同步过去：

    decode.txt          必需资源，缺失才复制（不覆盖用户自备的解密表）
    vendor_faults.json  用户可改，缺失才复制
    bit_tables.json     用户可改，缺失才复制
    mappings/*.json     程序内置协议配置，按内容哈希决定是否刷新
    samples/*.sec       测试样本，缺失才复制

内置 mappings 的刷新规则（解决升级后仍沿用旧协议配置的问题）：
    1. 目标不存在              → 直接复制
    2. 目标与随包文件内容一致   → 无需处理
    3. 目标 == 上次同步时记录的内置版本（用户没改过）→ 用新版本覆盖
    4. 目标被用户改过          → 保留用户文件，新版另存为 <name>.json.new
    5. 旧版安装（没有同步清单）→ 先备份为 <name>.json.bak-时间戳，再覆盖

同步清单保存在 <user_root>/.bundle_manifest.json，记录每个内置文件的
sha256 与软件版本，用于下次判断“用户是否改过”。每次同步的结果写入
<user_root>/.bundle_sync.log，便于排查升级问题。
"""

import hashlib
import json
import os
import shutil
import socket
import sys
import time

MANIFEST_NAME = '.bundle_manifest.json'
SYNC_LOG_NAME = '.bundle_sync.log'

# 用户可编辑、只补缺失的资源
USER_FILES = ('vendor_faults.json', 'bit_tables.json')


def _sha256(path):
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        for chunk in iter(lambda: f.read(1 << 16), b''):
            h.update(chunk)
    return h.hexdigest()


def _read_manifest(user_root):
    p = os.path.join(user_root, MANIFEST_NAME)
    try:
        with open(p, encoding='utf-8') as f:
            data = json.load(f)
        if isinstance(data, dict):
            if not isinstance(data.get('files'), dict):
                data['files'] = {}
            return data
    except Exception:
        pass
    return {'version': '', 'files': {}}


def _write_manifest(user_root, data):
    p = os.path.join(user_root, MANIFEST_NAME)
    tmp = p + '.tmp'
    try:
        with open(tmp, 'w', encoding='utf-8') as f:
            json.dump(data, f, ensure_ascii=False, indent=2, sort_keys=True)
        os.replace(tmp, p)
    except Exception:
        try:
            if os.path.isfile(tmp):
                os.remove(tmp)
        except Exception:
            pass


def _backup(dst):
    stamp = time.strftime('%Y%m%d-%H%M%S')
    bak = dst + '.bak-' + stamp
    try:
        shutil.copy2(dst, bak)
        return bak
    except Exception:
        return None


def _sync_builtin(src, dst, key, manifest):
    """同步单个程序内置文件，返回动作标识。"""
    if not os.path.isfile(src):
        return 'missing-src'

    files = manifest['files']
    src_sha = _sha256(src)

    if not os.path.isfile(dst):
        os.makedirs(os.path.dirname(dst), exist_ok=True)
        shutil.copy2(src, dst)
        files[key] = src_sha
        return 'created'

    dst_sha = _sha256(dst)
    if dst_sha == src_sha:
        files[key] = src_sha
        return 'same'

    recorded = files.get(key)
    if recorded is None:
        # 旧版安装没有清单：备份后覆盖，保证升级后的协议配置真正生效
        _backup(dst)
        shutil.copy2(src, dst)
        files[key] = src_sha
        return 'updated-legacy'

    if dst_sha == recorded:
        # 用户没动过这份文件，可以安全升级
        shutil.copy2(src, dst)
        files[key] = src_sha
        return 'updated'

    # 用户改过：保留用户版本，新版另存一份供比对
    alt = dst + '.new'
    try:
        if not os.path.isfile(alt) or _sha256(alt) != src_sha:
            shutil.copy2(src, alt)
    except Exception as exc:
        print('[WARN] write .new failed (%s): %s' % (alt, exc), file=sys.stderr)
    return 'kept-user'


def bundle_root():
    """PyInstaller 解压目录，或开发模式下的项目根目录。"""
    meipass = getattr(sys, '_MEIPASS', None)
    if meipass:
        return meipass
    return os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _data_dir_name():
    try:
        import paths
        return paths.DATA_DIR_NAME
    except Exception:
        return 'SPOT'


def user_root(b_root):
    """打包后使用 %APPDATA%\\SPOT，开发模式直接使用项目目录。"""
    if getattr(sys, 'frozen', False):
        appdata = os.environ.get('APPDATA') or os.path.expanduser('~')
        return os.path.join(appdata, _data_dir_name())
    return b_root


def copy_file_if_missing(src, dst):
    if not os.path.isfile(src) or os.path.isfile(dst):
        return
    os.makedirs(os.path.dirname(dst), exist_ok=True)
    shutil.copy2(src, dst)


def free_port():
    """向操作系统申请一个当前空闲的本地环回端口。"""
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        s.bind(('127.0.0.1', 0))
        return s.getsockname()[1]
    finally:
        s.close()


def _sync_missing(src, dst):
    if not os.path.isfile(src) or os.path.isfile(dst):
        return 'same'
    os.makedirs(os.path.dirname(dst), exist_ok=True)
    shutil.copy2(src, dst)
    return 'created'


def _copy_tree_missing(src_root, dst_root):
    if not os.path.isdir(src_root):
        return
    for dirpath, _dirnames, filenames in os.walk(src_root):
        rel = os.path.relpath(dirpath, src_root)
        out_dir = dst_root if rel == '.' else os.path.join(dst_root, rel)
        os.makedirs(out_dir, exist_ok=True)
        for fn in filenames:
            _sync_missing(os.path.join(dirpath, fn), os.path.join(out_dir, fn))


def _app_version():
    try:
        import paths
        return paths.APP_VERSION
    except Exception:
        return ''


def _write_log(user_root, report, version):
    p = os.path.join(user_root, SYNC_LOG_NAME)
    lines = ['time=%s' % time.strftime('%Y-%m-%d %H:%M:%S'),
             'version=%s' % version]
    for k in sorted(report):
        lines.append('%s = %s' % (k, report[k]))
    try:
        with open(p, 'w', encoding='utf-8') as f:
            f.write('\n'.join(lines) + '\n')
    except Exception:
        pass


def prepare(bundle_root, user_root):
    """
    把随包资源同步到可写的用户目录。开发模式（两者相同）直接返回空结果。
    返回 {相对路径: 动作} 便于调用方或测试断言。
    """
    if os.path.abspath(bundle_root) == os.path.abspath(user_root):
        return {}

    src_res = os.path.join(bundle_root, 'resources')
    dst_res = os.path.join(user_root, 'resources')
    os.makedirs(dst_res, exist_ok=True)

    manifest = _read_manifest(user_root)
    report = {}

    # 1) 必需资源：只补缺失，绝不覆盖（用户可能通过 SEC_MAP 自备解密表）
    report['decode.txt'] = _sync_missing(
        os.path.join(src_res, 'decode.txt'),
        os.path.join(dst_res, 'decode.txt'))

    # 2) 用户可改配置：只补缺失
    for name in USER_FILES:
        report[name] = _sync_missing(
            os.path.join(src_res, name), os.path.join(dst_res, name))

    # 3) 内置协议配置：按哈希判断是否需要升级
    src_map = os.path.join(src_res, 'mappings')
    dst_map = os.path.join(dst_res, 'mappings')
    os.makedirs(dst_map, exist_ok=True)
    if os.path.isdir(src_map):
        for fn in sorted(os.listdir(src_map)):
            if not fn.lower().endswith('.json'):
                continue
            report['mappings/' + fn] = _sync_builtin(
                os.path.join(src_map, fn),
                os.path.join(dst_map, fn),
                'resources/mappings/' + fn,
                manifest)

    # 4) 样本：只补缺失
    _copy_tree_missing(os.path.join(bundle_root, 'samples'),
                       os.path.join(user_root, 'samples'))

    # 5) 图标：只补缺失（打包版窗口图标 / favicon 从可写目录读取）
    _copy_tree_missing(os.path.join(src_res, 'icons'),
                       os.path.join(dst_res, 'icons'))

    for d in (dst_res, dst_map,
              os.path.join(user_root, 'samples'),
              os.path.join(user_root, 'output'),
              os.path.join(user_root, 'output', '_uploads')):
        os.makedirs(d, exist_ok=True)

    version = _app_version()
    manifest['version'] = version
    _write_manifest(user_root, manifest)
    _write_log(user_root, report, version)
    return report


def prepare_runtime(b_root, u_root):
    """供桌面端启动器复用的资源同步入口，异常时打印告警并降级为仅补缺失。"""
    try:
        return prepare(b_root, u_root)
    except Exception as exc:
        print('[WARN] user_data.prepare failed, fallback to copy-missing: %s' % exc,
              file=sys.stderr)
    src_res = os.path.join(b_root, 'resources')
    dst_res = os.path.join(u_root, 'resources')
    copy_file_if_missing(os.path.join(src_res, 'decode.txt'),
                         os.path.join(dst_res, 'decode.txt'))
    for name in USER_FILES:
        copy_file_if_missing(os.path.join(src_res, name),
                             os.path.join(dst_res, name))
    _copy_tree_missing(os.path.join(src_res, 'mappings'),
                       os.path.join(dst_res, 'mappings'))
    _copy_tree_missing(os.path.join(src_res, 'icons'),
                       os.path.join(dst_res, 'icons'))
    _copy_tree_missing(os.path.join(b_root, 'samples'),
                       os.path.join(u_root, 'samples'))
    for d in (dst_res, os.path.join(dst_res, 'mappings'),
              os.path.join(u_root, 'samples'),
              os.path.join(u_root, 'output'),
              os.path.join(u_root, 'output', '_uploads')):
        os.makedirs(d, exist_ok=True)
    return {}


def init_frozen_paths(b_root, u_root):
    """统一初始化 src 搜索路径及可写目录路径，供 pywebview / Electron sidecar 共用。"""
    src_dir = os.path.join(b_root, 'src')
    if os.path.isdir(src_dir) and src_dir not in sys.path:
        sys.path.insert(0, src_dir)
    import paths
    resources_dir = os.path.join(u_root, 'resources')
    paths.RESOURCES_DIR = resources_dir
    paths.MAPPINGS_DIR = os.path.join(resources_dir, 'mappings')
    paths.VENDOR_FAULTS_FILE = os.path.join(resources_dir, 'vendor_faults.json')
    paths.BIT_TABLES_FILE = os.path.join(resources_dir, 'bit_tables.json')
    paths.SAMPLES_DIR = os.path.join(u_root, 'samples')
    paths.OUTPUT_DIR = os.path.join(u_root, 'output')
    paths.ensure_dirs()
    return paths
