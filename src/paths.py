# -*- coding: utf-8 -*-
"""
paths.py —— 项目路径解析

所有资源路径集中在此管理，避免源码里出现硬编码绝对路径。

decode.txt 查找顺序:
    1. 环境变量 SEC_MAP 指定
    2. 项目 resources/decode.txt      ← 默认（已随项目附带）
"""

import os
import sys

# 本文件位于 <项目根>/src/paths.py
SRC_DIR = os.path.dirname(os.path.abspath(__file__))
PROJECT_ROOT = os.path.dirname(SRC_DIR)

APP_VERSION = 'v2.5.0'


def _resolve_commit():
    """当前代码对应的 Git 提交短编号（如 df240cf），取不到时返回 ''。

    顺序：环境变量 SPOT_COMMIT → 开发态直接问 git → 打包时生成的 _build_info。
    打包版没有 .git，所以只能靠构建时写进包里的 _build_info；开发态优先问 git，
    这样 _build_info 即使残留成旧值也不会影响源码运行。
    """
    v = (os.environ.get('SPOT_COMMIT') or '').strip()
    if v:
        return v
    if not getattr(sys, 'frozen', False):
        try:
            import subprocess
            p = subprocess.run(['git', 'rev-parse', '--short', 'HEAD'],
                               cwd=PROJECT_ROOT, capture_output=True,
                               text=True, timeout=3)
            if p.returncode == 0 and p.stdout.strip():
                return p.stdout.strip()
        except Exception:
            pass
    try:
        from _build_info import COMMIT  # 打包时自动生成，源码树里通常不存在
        if COMMIT:
            return str(COMMIT).strip()
    except Exception:
        pass
    return ''


APP_COMMIT = _resolve_commit()

# ---- 软件标识（窗口标题 / 页面标题 / 安装包名统一取这里）----
APP_NAME = 'SPOT'
APP_NAME_FULL = 'SPOT — SEW Pitch-buffer Observation Tool'
APP_TITLE = '%s %s' % (APP_NAME_FULL, APP_VERSION)
# 可写数据目录名：%APPDATA%\<DATA_DIR_NAME>（打包版）、%LOCALAPPDATA%\<DATA_DIR_NAME>（登录凭证）
DATA_DIR_NAME = 'SPOT'

RESOURCES_DIR = os.path.join(PROJECT_ROOT, 'resources')
MAPPINGS_DIR = os.path.join(RESOURCES_DIR, 'mappings')
VENDOR_FAULTS_FILE = os.path.join(RESOURCES_DIR, 'vendor_faults.json')
BIT_TABLES_FILE = os.path.join(RESOURCES_DIR, 'bit_tables.json')
ICON_DIR = os.path.join(RESOURCES_DIR, 'icons')
SAMPLES_DIR = os.path.join(PROJECT_ROOT, 'samples')
OUTPUT_DIR = os.path.join(PROJECT_ROOT, 'output')
DOCS_DIR = os.path.join(PROJECT_ROOT, 'docs')
TESTS_DIR = os.path.join(PROJECT_ROOT, 'tests')


def icon_path(filename='SPOT.ico'):
    """图标路径。RESOURCES_DIR 在打包版会被改写到可写目录，故每次调用时现取。"""
    return os.path.join(RESOURCES_DIR, 'icons', filename)


# 旧安装路径兜底列表（默认空，不再硬编码个人机器路径，可用 SEC_MAP 覆盖）
LEGACY_DECODE_CANDIDATES = []

DECODE_FILENAME = 'decode.txt'
DEFAULT_MAPPING_NAME = 'X3'


def ensure_dirs():
    for d in (RESOURCES_DIR, MAPPINGS_DIR, SAMPLES_DIR, OUTPUT_DIR):
        os.makedirs(d, exist_ok=True)


def list_mapping_configs():
    """列出 resources/mappings 下所有可用的映射配置名称（不含 .json 后缀与 .default.json 模板）。"""
    if not os.path.isdir(MAPPINGS_DIR):
        return []
    out = []
    for fn in sorted(os.listdir(MAPPINGS_DIR)):
        low = fn.lower()
        if low.endswith('.json') and not low.endswith('.default.json'):
            out.append(os.path.splitext(fn)[0])
    return out


def find_mapping_config(name_or_path=None):
    """
    定位映射配置文件。支持传入配置名（如 'X3'）、文件名（'X3.json'）或绝对/相对路径。
    未指定时优先读取环境变量 PITCH_MAPPING_CONFIG，否则使用默认配置 X3。
    若目标 <name>.json 尚未初始化，则回退查找同名 <name>.default.json 模板。
    """
    target = name_or_path or os.environ.get('PITCH_MAPPING_CONFIG') or DEFAULT_MAPPING_NAME
    if os.path.isfile(target):
        return os.path.abspath(target)
    fn = target if target.lower().endswith('.json') else (target + '.json')
    p = os.path.join(MAPPINGS_DIR, fn)
    if os.path.isfile(p):
        return p
    if not fn.lower().endswith('.default.json'):
        stem = os.path.splitext(fn)[0]
        p_def = os.path.join(MAPPINGS_DIR, stem + '.default.json')
        if os.path.isfile(p_def):
            return p_def
    return None


def find_decode_txt():
    """
    定位 decode.txt。返回绝对路径；找不到返回 None。
    """
    # 1) 环境变量优先
    env = os.environ.get('SEC_MAP')
    if env and os.path.isfile(env):
        return os.path.abspath(env)

    # 2) 项目自带
    p = os.path.join(RESOURCES_DIR, DECODE_FILENAME)
    if os.path.isfile(p):
        return p

    # 3) 旧安装目录兜底
    for c in LEGACY_DECODE_CANDIDATES:
        if os.path.isfile(c):
            return os.path.abspath(c)

    return None


def decode_txt_path():
    """获取 decode.txt 路径，找不到时抛出明确异常"""
    p = find_decode_txt()
    if p is None:
        raise FileNotFoundError(
            '找不到 decode.txt（buffer 解密映射表）。\n'
            '期望位置: %s\n'
            '可通过环境变量 SEC_MAP 指定其他位置。'
            % os.path.join(RESOURCES_DIR, DECODE_FILENAME))
    return p


def out_path(name):
    """输出文件路径（放到 output/ 下）"""
    ensure_dirs()
    return os.path.join(OUTPUT_DIR, name)


if __name__ == '__main__':
    print('项目根目录 :', PROJECT_ROOT)
    print('源码目录   :', SRC_DIR)
    print('资源目录   :', RESOURCES_DIR)
    print('decode.txt :', find_decode_txt())
