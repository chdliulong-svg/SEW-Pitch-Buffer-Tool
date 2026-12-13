# -*- coding: utf-8 -*-
"""
test_user_data.py —— 打包版资源同步逻辑回归测试

覆盖 user_data.prepare 的五种场景：
    A 全新安装           → 内置配置全部创建
    B 重复启动           → 全部判定为 same，不重复写盘
    C 内置配置升级（用户没改过）→ 覆盖为新版本
    D 用户改过配置后升级 → 保留用户文件，新版另存 .new
    E 旧版安装（无清单） → 先备份再覆盖，升级能真正生效

运行：.venv\\Scripts\\python.exe src\\test_user_data.py
"""

import json
import os
import shutil
import sys
import tempfile

import user_data as UD

PASS = []
FAIL = []


def check(name, cond, detail=''):
    if cond:
        PASS.append(name)
        print('  [PASS] %s %s' % (name, detail))
    else:
        FAIL.append(name)
        print('  [FAIL] %s %s' % (name, detail))


def _make_bundle(root, mapping_body):
    bundle = os.path.join(root, 'bundle')
    res = os.path.join(bundle, 'resources')
    os.makedirs(os.path.join(res, 'mappings'))
    os.makedirs(os.path.join(bundle, 'samples'))
    with open(os.path.join(res, 'decode.txt'), 'w', encoding='utf-8') as f:
        f.write('decode-map')
    with open(os.path.join(bundle, 'samples', 'demo.sec'), 'w', encoding='utf-8') as f:
        f.write('sample')
    _write_json(os.path.join(res, 'mappings', 'X3.json'), mapping_body)
    return bundle


def _write_json(path, body):
    with open(path, 'w', encoding='utf-8') as f:
        json.dump(body, f, ensure_ascii=False)


def _read_json(path):
    with open(path, encoding='utf-8') as f:
        return json.load(f)


def run():
    root = tempfile.mkdtemp(prefix='pitch_ud_')
    try:
        bundle = _make_bundle(root, {'gen': 1})
        user = os.path.join(root, 'user')
        mp = os.path.join(user, 'resources', 'mappings')

        print('A 全新安装')
        rep = UD.prepare(bundle, user)
        check('内置配置已创建', rep.get('mappings/X3.json') == 'created', str(rep))
        check('decode.txt 已复制', os.path.isfile(os.path.join(user, 'resources', 'decode.txt')))
        check('样本已复制', os.path.isfile(os.path.join(user, 'samples', 'demo.sec')))
        check('输出目录已建立', os.path.isdir(os.path.join(user, 'output', '_uploads')))

        print('B 重复启动')
        rep = UD.prepare(bundle, user)
        check('不重复写盘', rep.get('mappings/X3.json') == 'same', str(rep))

        print('C 内置升级（用户未改）')
        _write_json(os.path.join(bundle, 'resources', 'mappings', 'X3.json'), {'gen': 2})
        rep = UD.prepare(bundle, user)
        check('已覆盖为新版本', rep.get('mappings/X3.json') == 'updated', str(rep))
        check('磁盘内容为新版本', _read_json(os.path.join(mp, 'X3.json')).get('gen') == 2)

        print('D 用户改过再升级')
        _write_json(os.path.join(mp, 'X3.json'), {'gen': 'user'})
        _write_json(os.path.join(bundle, 'resources', 'mappings', 'X3.json'), {'gen': 3})
        rep = UD.prepare(bundle, user)
        check('保留用户版本', rep.get('mappings/X3.json') == 'kept-user', str(rep))
        check('用户内容未被覆盖', _read_json(os.path.join(mp, 'X3.json')).get('gen') == 'user')
        check('新版另存为 .new', _read_json(os.path.join(mp, 'X3.json.new')).get('gen') == 3)

        print('E 旧版安装（无清单）')
        user2 = os.path.join(root, 'user2')
        os.makedirs(os.path.join(user2, 'resources', 'mappings'))
        with open(os.path.join(user2, 'resources', 'decode.txt'), 'w', encoding='utf-8') as f:
            f.write('decode-map')
        _write_json(os.path.join(user2, 'resources', 'mappings', 'X3.json'), {'gen': 'legacy'})
        rep = UD.prepare(bundle, user2)
        check('旧安装被升级', rep.get('mappings/X3.json') == 'updated-legacy', str(rep))
        mp2 = os.path.join(user2, 'resources', 'mappings')
        check('磁盘内容为新版本', _read_json(os.path.join(mp2, 'X3.json')).get('gen') == 3)
        baks = [f for f in os.listdir(mp2) if '.bak-' in f]
        check('旧文件已备份', len(baks) == 1, str(baks))

        print('清单与日志')
        man = _read_json(os.path.join(user, '.bundle_manifest.json'))
        check('清单记录内置文件哈希',
              'resources/mappings/X3.json' in man.get('files', {}), str(list(man.get('files', {}))))
        check('同步日志已生成', os.path.isfile(os.path.join(user, '.bundle_sync.log')))

        print('\n' + '=' * 70)
        print('结果: %d 通过, %d 失败' % (len(PASS), len(FAIL)))
        if FAIL:
            for f in FAIL:
                print('  失败:', f)
            return 1
        print('全部通过 ✅')
        return 0
    finally:
        shutil.rmtree(root, ignore_errors=True)


if __name__ == '__main__':
    sys.exit(run())
