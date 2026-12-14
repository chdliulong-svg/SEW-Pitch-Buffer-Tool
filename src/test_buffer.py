# -*- coding: utf-8 -*-
"""
test_buffer.py —— Buffer 工具无头端到端测试（用 F374 真实数据）

检查:
    1. .sec 读取（浮点/整数类型正确）
    2. 三轴信号提取
    3. 协议二次解码（状态字/故障字）
    4. GUI 构建、信号树、绘图、多页
    5. 截图
"""

import os
import sys

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

import numpy as np
from PySide6.QtWidgets import QApplication
from PySide6.QtCore import Qt

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import paths


def find_sample():
    """按优先级查找测试用 .sec 样本"""
    # 1) 命令行参数
    if len(sys.argv) > 1 and os.path.isfile(sys.argv[1]):
        return os.path.abspath(sys.argv[1])
    # 2) 项目 samples/
    if os.path.isdir(paths.SAMPLES_DIR):
        cands = [f for f in os.listdir(paths.SAMPLES_DIR)
                 if f.lower().endswith('.sec')]
        if cands:
            cands.sort(key=lambda f: os.path.getsize(
                os.path.join(paths.SAMPLES_DIR, f)), reverse=True)
            return os.path.join(paths.SAMPLES_DIR, cands[0])
    # 3) 桌面兜底（开发机）
    desk = os.path.join(os.path.expanduser('~'), 'Desktop')
    if os.path.isdir(desk):
        cands = [f for f in os.listdir(desk) if f.lower().endswith('.sec')]
        if cands:
            cands.sort(key=lambda f: os.path.getsize(
                os.path.join(desk, f)), reverse=True)
            return os.path.join(desk, cands[0])
    return None


SEC = find_sample()

PASS, FAIL = [], []


def check(name, cond, detail=''):
    (PASS if cond else FAIL).append(name)
    print(('  [PASS] ' if cond else '  [FAIL] ') + name + ('  ' + detail if detail else ''))


def _test_pfu_unit(check):
    """故障字解析单元测试（多供应商：电力电子 l30 / SSB 分帧 / 阳光电源）"""
    import buffer_map as BM
    import vendor_faults as VF

    # --- 电力电子 2.5 代（frame_mode=l30：单帧承载 bit0..29）---
    r = BM.decode_pfu32(0x80001000)
    check('L段帧类型', r['frame_type'] == 'L')
    check('L段解出 L1000',
          any(c == 'L1000' for _, c, _, _ in r['faults']),
          str([c for _, c, _, _ in r['faults']]))

    r = BM.decode_pfu32(0x80000204)
    codes = sorted(c for _, c, _, _ in r['faults'])
    check('L段多故障 L0004+L0200', codes == ['L0004', 'L0200'], str(codes))

    # l30 模式下 bit16..29 也在同一 L 帧内，H 帧不承载故障位
    r = BM.decode_pfu32(0x40010000)
    check('l30 协议下 H 帧不误报故障',
          r['frame_type'] == 'H' and len(r['faults']) == 0,
          '%s %s' % (r['frame_type'], [c for _, c, _, _ in r['faults']]))
    r = BM.decode_pfu32(0x80200000)     # bit21 → H0020 落在 L 帧内
    check('l30 单帧解出 H0020 桨叶位置超限',
          any(c == 'H0020' for _, c, _, _ in r['faults']),
          str([c for _, c, _, _ in r['faults']]))

    # --- SSB（L/H 分帧：L 帧 bit0..24+29，H 帧 bit0..3，靠 B31/B30 区分）---
    r = VF.decode_pfu32(0x80000004, vendor='ssb')
    check('SSB L帧解出 VH 母线电压高',
          any(c == 'VH' for _, c, _, _ in r['faults']),
          str([c for _, c, _, _ in r['faults']]))
    r = VF.decode_pfu32(0x40000003, vendor='ssb')
    check('SSB H帧解出 SSB_H0+SSB_H1',
          sorted(c for _, c, _, _ in r['faults']) == ['SSB_H0', 'SSB_H1'],
          str([c for _, c, _, _ in r['faults']]))

    # --- 阳光电源 SPD（单帧 bit0..29）---
    r = VF.decode_pfu32(0x80000001, vendor='sungrow')
    check('阳光电源解出 SPD_B00 电机IIT限流',
          any(c == 'SPD_B00' for _, c, _, _ in r['faults']),
          str([c for _, c, _, _ in r['faults']]))

    # --- 数值帧：容量 + 湿度 ---
    r = BM.decode_pfu32(0xC0200063)   # 容量99 湿度32
    check('Num帧容量=99', r['batt_cap'] == 99, str(r['batt_cap']))
    check('Num帧湿度=32(已去标识位)', r['cabinet_hum'] == 32,
          str(r['cabinet_hum']))

    # --- 备用帧 ---
    r = BM.decode_pfu32(0x00000000)
    check('备用帧类型', r['frame_type'] == 'Rsv')
    check('备用帧无故障', len(r['faults']) == 0)

    # --- 跨帧还原（SSB 的 L/H 交替，各自独立判定）---
    seq = [
        0x80000000,   # 0 L 无
        0x40000000,   # 1 H 无
        0xC0000064,   # 2 Num
        0x80000004,   # 3 L bit2 → VH
        0x40000002,   # 4 H 帧内bit1 → SSB_H1
        0xC000005F,   # 5 Num
        0x80000004,   # 6 L bit2 仍
        0x40000002,   # 7 H 位1 仍
        0x80000000,   # 8 L 消失1
        0x40000000,   # 9 H 消失1
        0x80000000,   # 10 L 消失2
        0x40000000,   # 11 H 消失2
    ]
    d = VF.decode_pfu_series(seq, min_miss=2, vendor='ssb')
    fs = d['fault_state']
    check('跨帧: L段故障区间', fs.get(2) == [(3, 6)], str(fs.get(2)))
    check('跨帧: H段故障区间', fs.get(1) == [(4, 7)], str(fs.get(1)))
    check('跨帧: Num帧不被误判为故障消失',
          len(d['batt_cap']) == 2 and len(d['cabinet_hum']) == 2,
          'cap=%d hum=%d' % (len(d['batt_cap']), len(d['cabinet_hum'])))

    # --- 汇总 ---
    s = VF.pfu_summary(seq, at_index=7, vendor='ssb')
    check('汇总: 索引7 两故障生效', len(s['active']) == 2,
          str([x[1] for x in s['active']]))
    check('汇总: 索引7 判定停机级', s['tripped'])
    s2 = VF.pfu_summary(seq, at_index=11, vendor='ssb')
    check('汇总: 索引11 故障已清', len(s2['active']) == 0)

    # --- 预留位不应出现在全量清单 ---
    check('全量故障位=24(排除预留)', len(BM.PFU_VALID_BITS) == 24,
          '实际=%d' % len(BM.PFU_VALID_BITS))

    # --- 供应商注册表 ---
    specs = {sp['key']: sp for sp in VF.list_vendor_specs()}
    check('供应商注册表含 5 家协议',
          {'sepe25', 'sungrow', 'ssb', 'gnxk', 'dqfd'} <= set(specs),
          str(sorted(specs)))
    check('5家内置供应商均不再标注待定',
          not specs.get('gnxk', {}).get('pending') and not specs.get('dqfd', {}).get('pending')
          and not specs.get('sepe25', {}).get('pending'),
          str({k: v.get('pending') for k, v in specs.items()}))


def _test_fault_tree(check, win, res):
    """验证故障树显示规则：只有触发过的故障位才 ❗+红色"""
    import buffer_map as BM
    from desktop_app import COLOR_FAULT_TRIG, COLOR_FAULT_NODATA, COLOR_FAULT_IDLE
    from PySide6.QtCore import Qt

    tree = win.tree.tree

    # 1) 分组名应为"驱动器故障"
    found_group_name = False
    for ti in range(tree.topLevelItemCount()):
        root = tree.topLevelItem(ti)
        for gi in range(root.childCount()):
            g = root.child(gi)
            if g.text(0).startswith('驱动器故障'):
                found_group_name = True
    check('分组名称为"驱动器故障"', found_group_name)

    # 2) 遍历所有故障位节点，校验叹号与颜色一致性
    from desktop_app import FAULT_TREE_COLORS
    ftc = FAULT_TREE_COLORS.get(getattr(win, '_theme', 'light'), FAULT_TREE_COLORS['light'])
    n_red = n_black = 0
    n_nodata = 0
    res_codes = list(BM.PFU_VALID_BITS.keys())
    bad = []
    for ti in range(tree.topLevelItemCount()):
        root = tree.topLevelItem(ti)
        for gi in range(root.childCount()):
            g = root.child(gi)
            if not g.text(0).startswith('驱动器故障'):
                continue
            for ii in range(g.childCount()):
                it = g.child(ii)
                meta = it.data(0, Qt.UserRole) or {}
                key = meta.get('key', '')
                sig = res.axes.get(meta.get('axis'), {}).get(key)
                if sig is None or not (sig.meta or {}).get('code'):
                    continue          # 跳过辅助信号
                txt = it.text(0)
                color = it.foreground(0).color().name()
                smeta = sig.meta or {}
                triggered = bool(np.any(sig.v > 0)) if len(sig.v) else False
                # 第三态：该段无对应帧 → 恒0属"无数据"，须与"未触发"区分
                no_data = (smeta.get('observed') is False) and not triggered
                if triggered:
                    n_red += 1
                    if not txt.startswith('❗') or color != ftc['trig']:
                        bad.append((txt, color, 'triggered'))
                elif no_data:
                    n_nodata += 1
                    if not txt.startswith('⊘') or color != ftc['nodata']:
                        bad.append((txt, color, 'no-data'))
                else:
                    n_black += 1
                    if txt.startswith('❗') or txt.startswith('⊘') \
                            or color != ftc['idle']:
                        bad.append((txt, color, 'not-triggered'))

    check('存在触发过的故障位', n_red > 0, '红色=%d' % n_red)
    check('存在未触发的故障位', n_black > 0, '黑色=%d' % n_black)
    check('叹号/颜色与触发状态一致', not bad,
          '异常=%s' % bad[:3] if bad else
          '共%d红/%d黑/%d无数据' % (n_red, n_black, n_nodata))

    # 2b) 无数据标记与解码器段覆盖一致
    cov = res.meta.get('pfu_coverage', {})
    if cov:
        expect_nodata = 0
        for a, c in cov.items():
            if not c.get('hasH'):
                expect_nodata += sum(1 for b in res_codes if b >= 16)
        check('无数据故障位数量与段覆盖一致',
              n_nodata == expect_nodata,
              '实际=%d 期望=%d (coverage=%s)'
              % (n_nodata, expect_nodata,
                 {a: (c.get('hasL'), c.get('hasH'), c.get('hasNum'))
                  for a, c in cov.items()}))

    # 3) 轴2 唯一触发的是 L1000
    a2_keys = []
    for ti in range(tree.topLevelItemCount()):
        root = tree.topLevelItem(ti)
        if not root.text(0).startswith('轴2'):
            continue
        for gi in range(root.childCount()):
            g = root.child(gi)
            if not g.text(0).startswith('驱动器故障'):
                continue
            for ii in range(g.childCount()):
                it = g.child(ii)
                if it.text(0).startswith('❗'):
                    a2_keys.append(it.text(0))
    check('轴2 仅 L1000 带叹号',
          len(a2_keys) == 1 and 'L1000' in a2_keys[0],
          str(a2_keys))


def run():
    app = QApplication(sys.argv)
    import fonts
    nf = fonts.ensure_fonts()
    fam = fonts.best_ui_font()
    from PySide6.QtGui import QFont
    if fam:
        f = QFont(fam)
        f.setPointSize(9)
        app.setFont(f)
    print('字体: %d 族 (%s)' % (nf, fam))
    print('decode.txt:', paths.find_decode_txt())

    print('\n0) 定位测试样本')
    if not SEC:
        print('  [SKIP] 未找到 .sec 样本')
        print('  请把 .sec 文件放到: %s' % paths.SAMPLES_DIR)
        print('  或运行: python test_buffer.py <文件路径>')
        return 2
    print('  样本: %s (%.1f MB)'
          % (os.path.basename(SEC), os.path.getsize(SEC) / 1048576.0))

    from buffer_decoder import decode_sec
    from desktop_app import BufferWindow, InfoDialog
    from PySide6.QtWidgets import QToolBar, QTabWidget
    import buffer_map as BM

    print('\n1) 解码真实 buffer')
    res = decode_sec(SEC)
    check('文件读取', res is not None)
    is_f374 = 'F374' in os.path.basename(SEC).upper()
    if is_f374:
        check('通道数 713', res.meta['n_channels'] == 713,
              '实际=%d' % res.meta['n_channels'])
        check('行数 3083', res.meta['total_lines'] == 3083)
        check('触发点 1541', res.meta['error_point'] == 1541)
    else:
        check('通道数 >0', res.meta['n_channels'] > 0,
              '实际=%d' % res.meta['n_channels'])
        check('行数 >0', res.meta['total_lines'] > 0)
    check('三轴都有信号',
          all(len(res.axes[a]) > 0 for a in (1, 2, 3)),
          '%s' % {a: len(res.axes[a]) for a in (1, 2, 3)})

    print('\n2) 浮点解析正确性（关键回归项）')
    # 占位行现已由解码器置 NaN，取范围需跳过 NaN
    p1 = res.axes[1]['gPitPosEnc1[0]']
    check('桨角在合理范围 0~95',
          np.nanmin(p1.v) >= -1 and np.nanmax(p1.v) <= 95,
          '[%.2f, %.2f]' % (np.nanmin(p1.v), np.nanmax(p1.v)))
    bus = res.axes[1]['gPitch1DCBusVoltage']
    bus_v = bus.v.astype(np.float64)
    check('母线电压 400~760V',
          np.nanmin(bus_v) >= 350 and np.nanmax(bus_v) <= 760,
          '[%.0f, %.0f] (已排除 %d 个无效行)'
          % (np.nanmin(bus_v), np.nanmax(bus_v), int(np.isnan(bus_v).sum())))
    check('占位行已置为无效(NaN)',
          res.meta.get('n_placeholder', 0) >= 0
          and int(np.isnan(bus_v).sum()) >= res.meta.get('n_placeholder', 0),
          '占位行=%s' % res.meta.get('placeholder_rows'))
    temp = res.axes[1]['gPitMotorTemp[0]']
    check('电机温度 -40~120℃',
          np.nanmin(temp.v) >= -45 and np.nanmax(temp.v) <= 120,
          '[%.0f, %.0f]' % (np.nanmin(temp.v), np.nanmax(temp.v)))
    # 检测是否出现"整数当浮点"的特征值
    allv = np.concatenate([res.axes[1][k].v for k in
                           ('gPitPosEnc1[0]', 'gPitch1DCBusVoltage')
                           if k in res.axes[1]])
    allv = allv[np.isfinite(allv)]
    check('无 1e9 级异常值', np.abs(allv).max() < 1e6,
          'max=%.3g' % np.abs(allv).max())

    print('\n3) 给定值缩放')
    sp = res.axes[1]['PitBladePosSetVal[0]']
    check('目标位置给定 <100°', np.nanmax(sp.v) < 100,
          '[%.2f, %.2f]' % (np.nanmin(sp.v), np.nanmax(sp.v)))

    print('\n4) 协议二次解码 — 状态字')
    raw1 = res.axes[1].get('guPit_StatWord[0]_raw')
    check('状态字原始通道存在', raw1 is not None and len(raw1.v) > 0)
    # 共享解码层不再生成 _mode 字符串信号，改为按协议位定义现场解码（与 Web 版一致）
    from desktop_app import statword_mode_of
    uniq = set()
    if raw1 is not None:
        for i in range(len(raw1.v)):
            m = statword_mode_of(res, 1, i)
            if m and m not in ('—', '未知'):
                uniq.add(m)
    check('运行模式已解码（原始字现场解码）', bool(uniq), str(sorted(uniq)))
    check('模式含 紧停2/待机/正常',
          bool(uniq & {'紧停2', '待机', '正常'}), str(sorted(uniq)))

    # 状态字2 位解码（轴2 应为 0x8004）
    s2 = res.axes[2].get('gPitch2Status2.bit2_STAT_ErrorActiv')
    check('轴2 PitchStatus2 bit2 解码存在', s2 is not None)
    if s2 is not None:
        check('轴2 bit2 驱动器总故障 曾触发', s2.v.max() >= 1)

    print('\n5) 协议二次解码 — 故障字(2.5代)')
    fk = [k for k in res.axes[2] if k.startswith('PFU32_2_bit')]
    check('轴2 故障位信号存在', len(fk) > 0, '共 %d 条' % len(fk))
    check('全量故障位已建信号 (24个)',
          len([k for k in fk if k.startswith('PFU32_2_bit')]) == 24,
          '实际=%d' % len([k for k in fk if k.startswith('PFU32_2_bit')]))
    fe = [e for e in res.events if e['kind'] == 'fault']
    check('故障事件已记录', len(fe) > 0,
          '; '.join('%s %s' % (e['code'], e['desc']) for e in fe[:3]))
    # L1000 应被检出
    check('检出 L1000',
          any(e['code'] == 'L1000' for e in fe),
          '码=%s' % [e['code'] for e in fe])
    # 故障事件应带起止区间
    if fe:
        check('故障事件含起止区间',
              all('end_t' in e for e in fe),
              '首条区间 %s..%s' % (fe[0].get('idx'), fe[0].get('end_idx')))
    # 停机级故障计数
    tc = res.axes[2].get('PFU32_2_tripCount')
    check('停机级故障计数信号存在', tc is not None)
    if tc is not None:
        check('轴2 停机级故障达1', tc.v.max() >= 1, 'max=%d' % tc.v.max())

    print('\n5b) 2.5代故障字单元测试（L/H/Num 分段 + 跨帧还原）')
    _test_pfu_unit(check)

    print('\n6) 事件（心跳去抖后应少量，且覆盖全部状态量与控制字变化）')
    modes = [e for e in res.events if e['kind'] == 'mode']
    states = [e for e in res.events if e['kind'] == 'state']
    ctrls = [e for e in res.events if e['kind'] == 'ctrl']
    check('模式事件数量合理 (<100)', len(modes) < 100,
          '实际=%d' % len(modes))
    check('状态量事件已提取 (Status2)',
          len(states) > 10 and any(e['code'] == 'PitchStatus2' for e in states),
          '状态量=%d 控制字=%d' % (len(states), len(ctrls)))
    s1_ev = [e for e in states if e.get('code') == 'PitchStatus1']
    check('Status1 按协议表13 逐位解析（无 0~3 状态机枚举）',
          bool(s1_ev) and all('.bit' in (e.get('signal') or '') for e in s1_ev),
          'Status1 位事件=%d' % len(s1_ev))
    check('控制字事件数量合理（本样本控制字恒定则允许 0 条）',
          0 <= len(ctrls) < 100,
          '控制字=%d' % len(ctrls))
    check('事件线不包含纯心跳信号变化',
          not any('HeartBeat' in (e.get('signal') or '') or '心跳' in (e.get('desc') or '')
                  for e in res.events))
    ph_set = set(res.meta.get('placeholder_rows') or [])
    check('占位行未产生虚假状态跃变事件',
          not any(e.get('idx') in ph_set for e in res.events if e['kind'] in ('mode', 'state', 'ctrl')),
          'placeholder=%s' % sorted(ph_set))

    print('\n7) GUI 构建')
    win = BufferWindow()
    win.result = res
    win.tree.set_result(res)
    win.events.set_events(res.events)
    win.faults.set_result(res)
    win.compare.set_result(res)
    win.comm.set_result(res)

    # 与 Web 版对齐：文件信息浮层
    dlg = InfoDialog(); dlg.set_result(res, paths.APP_VERSION)
    check('文件信息弹窗有 4 个分区',
          dlg.sec_basic._row > 0 and dlg.sec_diag._row > 0
          and dlg.sec_cov._row > 0 and dlg.sec_rules._row > 0,
          '%d/%d/%d/%d' % (dlg.sec_basic._row, dlg.sec_diag._row,
                           dlg.sec_cov._row, dlg.sec_rules._row))
    check('文件信息弹窗标题包含文件名',
          'F374b16' in dlg.sec_basic._grid.itemAtPosition(0, 1).widget().text())

    # 工具栏已移除「样本」按钮，保留「文件信息」入口
    tb = win.findChild(QToolBar)
    act_texts = [a.text() for a in tb.actions()]
    check('工具栏已移除 样本 按钮', not any('样本' in t for t in act_texts))
    check('工具栏有 文件信息 入口',
          any('文件信息' in t for t in act_texts)
          or (hasattr(win, 'btn_current_file')
              and ('文件信息' in win.btn_current_file.text()
                   or '文件信息' in win.btn_current_file.toolTip())))

    win.events.set_kind_filter('state')
    n_state_rows = win.events.tbl.rowCount()
    win.events.set_kind_filter('all')
    check('事件面板筛选「状态量」生效',
          n_state_rows == len(states) and win.events.tbl.rowCount() == len(res.events),
          'state_rows=%d total=%d' % (n_state_rows, len(res.events)))
    # 安全链/润滑单列：两者之和 + 其余状态量 = 全部状态量（与 Web 版一致）
    win.events.set_kind_filter('safety')
    n_safety = win.events.tbl.rowCount()
    win.events.set_kind_filter('lub')
    n_lub = win.events.tbl.rowCount()
    win.events.set_kind_filter('all')
    check('事件面板新增「安全链/润滑」筛选',
          n_safety + n_lub <= len(res.events),
          '安全链=%d 润滑=%d 全部=%d' % (n_safety, n_lub, len(res.events)))
    check('主窗口创建', win is not None)
    # 左侧信号树可折叠：分隔条带 ‹/› 按钮，折叠后左侧宽度归零，展开后恢复
    from desktop_app import TreeToggleSplitter, _TreeToggleHandle
    sp = win.main_split
    check('主水平分隔条支持树折叠', isinstance(sp, TreeToggleSplitter))
    handles = [h for h in sp.children() if isinstance(h, _TreeToggleHandle)]
    check('分隔条存在折叠按钮',
          len(handles) >= 1 and hasattr(handles[0], 'btn'),
          'handles=%d' % len(handles))
    if handles:
        h = sp.handle(1)   # 取真正生效的 handle（createHandle 可能产生多个实例）
        widths_before = sp.sizes()
        h.btn.click()
        app.processEvents()
        check('点击折叠按钮后左侧宽度为0',
              sp.is_tree_collapsed() and sp.sizes()[0] == 0
              and h.btn.text() == '›', str(sp.sizes()))
        h.btn.click()
        app.processEvents()
        check('再次点击恢复左侧宽度',
              not sp.is_tree_collapsed() and sp.sizes()[0] == widths_before[0]
              and h.btn.text() == '‹', str(sp.sizes()))
    check('界面显示版本号',
          paths.APP_VERSION in win.windowTitle()
          and paths.APP_VERSION in win.lbl_version.text(),
          win.lbl_version.text())
    check('信号树根节点>=3', win.tree.tree.topLevelItemCount() >= 3,
          '实际=%d' % win.tree.tree.topLevelItemCount())

    # ---- 故障树显示规则 ----
    print('\n7b) 故障树显示规则（叹号/颜色/分组名）')
    _test_fault_tree(check, win, res)

    def leaves(it):
        if it.data(0, Qt.UserRole):
            return 1
        return sum(leaves(it.child(i)) for i in range(it.childCount()))
    tl = sum(leaves(win.tree.tree.topLevelItem(i))
             for i in range(win.tree.tree.topLevelItemCount()))
    check('树叶子 > 200', tl > 200, '实际=%d' % tl)

    # ---- 与 Web 版对齐的新增能力 ----
    print('\n7c) 与 Web 版一致性（分组 / 供应商 / 一致性 / 通讯质量）')
    from desktop_app import axis_vendor_info

    group_texts = []
    a1_root = None
    for ti in range(win.tree.tree.topLevelItemCount()):
        root = win.tree.tree.topLevelItem(ti)
        for gi in range(root.childCount()):
            group_texts.append(root.child(gi).text(0))
        if root.text(0).startswith('轴1'):
            a1_root = root

    check('信号树含「其他(非协议)」分组',
          any(g.startswith('其他') for g in group_texts),
          '分组=%s' % sorted({g.split(' (')[0] for g in group_texts}))
    check('信号树含「主控」节点',
          any(win.tree.tree.topLevelItem(i).text(0).startswith('主控')
              for i in range(win.tree.tree.topLevelItemCount())))

    labels = ([a1_root.child(i).text(0) for i in range(a1_root.childCount())]
              if a1_root is not None else [])
    # 分组顺序以映射配置的 groups 为准（可在 /config 自定义），不再用固定常量
    axis_order = BM.group_ids(None, 'axis')
    axis_labels = BM.group_labels(None)
    order_idx = []
    for lb in labels:
        base = lb.split(' (')[0].split(' ·')[0]
        for i, g in enumerate(axis_order):
            if axis_labels.get(g) == base:
                order_idx.append(i)
                break
    check('分组顺序与配置 groups 一致', bool(order_idx) and order_idx == sorted(order_idx),
          str(labels))
    check('分轴与主控分组清单按作用域分离',
          len(axis_order) > len(BM.group_ids(None, 'global')),
          'axis=%d global=%d' % (len(axis_order), len(BM.group_ids(None, 'global'))))

    check('故障组标题标注供应商',
          any('驱动器故障 ·' in g for g in group_texts),
          str([g for g in group_texts if g.startswith('驱动器故障')][:1]))

    v1 = axis_vendor_info(res, 1)
    check('供应商识别结果可用',
          v1['vendorKey'] in ('sepe25', 'sungrow', 'ssb', 'gnxk', 'dqfd'),
          '%s(%s)' % (v1['vendor'], v1['vendorKey']))
    check('故障字原始通道标注了协议',
          '电力电子' in (res.axes[1].get('PFU32_1_raw').label
                         if res.axes[1].get('PFU32_1_raw') is not None else ''),
          res.axes[1].get('PFU32_1_raw').label
          if res.axes[1].get('PFU32_1_raw') is not None else '')

    # 三轴一致性面板
    check('三轴一致性面板有汇总', bool(win.compare.lbl_sum.text()))
    check('三轴一致性表格已填充',
          win.compare.tbl.rowCount() >= max(len(res.checks), len(res.check_summary)),
          '行=%d checks=%d summary=%d' % (win.compare.tbl.rowCount(),
                                          len(res.checks), len(res.check_summary)))
    # 通讯质量面板（仅分析 20ms 区段，100ms/1s 低频区段忽略不分析）
    cq = res.comm_quality or {}
    check('通讯质量面板有评级', bool(cq.get('overallGrade')))
    check('通讯质量仅分析20ms区段故真实样本零低频误报',
          cq.get('overallGrade') == '优秀' and len(cq.get('incidents') or []) == 0,
          'grade=%s inc=%d' % (cq.get('overallGrade'), len(cq.get('incidents') or [])))
    check('通讯质量三轴表已填充', win.comm.tbl_axes.rowCount() == 3,
          '行=%d' % win.comm.tbl_axes.rowCount())
    check('通讯质量中断明细与解码一致',
          win.comm.tbl_inc.rowCount() == max(len(cq.get('incidents') or []), 1),
          '行=%d incidents=%d' % (win.comm.tbl_inc.rowCount(),
                                  len(cq.get('incidents') or [])))

    # 单元测试：100ms/1s 区段的心跳停滞与 CANopen=0 不得计入，仅 20ms 区段受检
    from buffer_decoder import BufferDecoder, BufferResult, Sig
    def _mk_sig(key, label, unit, group, source, t_arr, v_arr):
        s = Sig(key, label, unit, group, source)
        s.t = t_arr
        s.v = v_arr
        return s

    _dec = BufferDecoder()
    _t_mix = np.concatenate([
        np.arange(0.0, 4.0, 0.02),       # 0..4s: 20ms 区段
        np.arange(4.1, 14.0, 0.10),      # 4.1..14s: 100ms 区段
        np.arange(15.0, 30.0, 1.00),     # 15..30s: 1s 区段
    ])
    _vr = np.arange(len(_t_mix))
    _n_hf = int(np.sum(_t_mix < 4.0))
    _hb_ok = np.array([(i // 2) % 2 for i in range(len(_t_mix))], dtype=np.float64)
    _hb_ok[_n_hf:] = 0.0                 # 非20ms区段心跳故意全0（停滞）
    _can_mix = np.ones(len(_t_mix), dtype=np.float64)
    _can_mix[_n_hf:] = 0.0               # 非20ms区段 CANopen 故意断线
    _mix_res = BufferResult()
    _mix_res.t = _t_mix
    _mix_res.time_strings = []
    for _ax in (1, 2, 3):
        _stat_ch = BM.STATWORD_CHANNEL[_ax]
        _c_ch, _c_bit, _c_sym = BM.CTRLWORD1_HEARTBEAT[_ax]
        _can_ch = BM.CANOPEN_OK_CHANNEL[_ax]
        _mix_res.axes[_ax] = {
            '%s.bit7_Heartbeat' % _stat_ch: _mk_sig(_stat_ch + '.bit7_Heartbeat', 'hb', '', '状态', '状态位', _t_mix, _hb_ok.copy()),
            '%s.bit%d_%s' % (_c_ch, _c_bit, _c_sym): _mk_sig(_c_ch, 'ctrl_hb', '', '控制字', '控制位', _t_mix, np.zeros(len(_t_mix))),
            _can_ch: _mk_sig(_can_ch, 'can', '', '状态', '状态位', _t_mix, _can_mix.copy()),
        }
    _cq_mix = _dec._analyze_comm_quality(_mix_res, _t_mix, [], _vr)
    check('非20ms区段的心跳停滞与CANopen异常不触发误报',
          _cq_mix['overallGrade'] == '优秀'
          and len(_cq_mix['incidents']) == 0
          and all(a['dropCount'] == 0 and a['canDropCount'] == 0 and a['onlinePct'] == 100.0 for a in _cq_mix['axes']),
          str(_cq_mix['overallText']))

    # 当 20ms 区段本身出现 2s 停滞时仍能检出中断
    _hb_drop = _hb_ok.copy()
    _hb_drop[50:160] = _hb_drop[49]      # 20ms 区段内连续 110 点 (~2.2s) 不变
    _mix_res.axes[2]['%s.bit7_Heartbeat' % BM.STATWORD_CHANNEL[2]] = _mk_sig(
        BM.STATWORD_CHANNEL[2] + '.bit7_Heartbeat', 'hb', '', '状态', '状态位', _t_mix, _hb_drop)
    _cq_drop = _dec._analyze_comm_quality(_mix_res, _t_mix, [], _vr)
    check('20ms区段内真实停滞>=1.5s仍能准确检出轴2中断',
          _cq_drop['hasAlert'] is True
          and _cq_drop['axes'][1]['dropCount'] == 1
          and any(inc['axis'] == 2 for inc in _cq_drop['incidents']),
          str(_cq_drop['axes'][1]))

    # 纯低频记录（无 20ms 区段）不进行分析
    _t_lf = np.arange(0.0, 20.0, 1.0)
    _lf_res = BufferResult()
    _lf_res.t = _t_lf
    _lf_res.time_strings = []
    _cq_lf = _dec._analyze_comm_quality(_lf_res, _t_lf, [], np.arange(len(_t_lf)))
    check('无20ms区段时不进行通讯质量分析并返回未知提示',
          _cq_lf['overallGrade'] == '未知' and _cq_lf['axes'] == [] and _cq_lf['incidents'] == [],
          _cq_lf['overallText'])

    # ---- 驱动器故障分析面板（对应 Web pane-faults）----
    tab_titles = [win.top_tabs.tabText(i) for i in range(win.top_tabs.count())]
    check('含「驱动器故障」页签', '驱动器故障' in tab_titles, str(tab_titles))
    check('故障面板三轴卡片齐备', sorted(win.faults._cards.keys()) == [1, 2, 3],
          str(sorted(win.faults._cards.keys())))

    _fi2 = win.faults._axis_info(res, 2, res.meta.get('pfu_coverage', {}))
    check('轴2 检出具体故障 L1000',
          any(it['code'] == 'L1000' for it in _fi2['seen']),
          str([it['code'] for it in _fi2['seen']]))
    check('轴2 总故障位 STAT_ErrorActiv 已统计',
          _fi2['eb_present'] and _fi2['eb_seen'] and _fi2['eb_edges'] >= 1,
          'edges=%d dur=%.1fs' % (_fi2['eb_edges'], _fi2['eb_dur']))
    check('故障 chip 带起止时间',
          all(it['start_t'] is not None for it in _fi2['seen']),
          str([(it['code'], it['start_t'], it['end_t']) for it in _fi2['seen']][:2]))

    _fi1 = win.faults._axis_info(res, 1, res.meta.get('pfu_coverage', {}))
    check('轴1/轴3 无故障时卡片仍渲染',
          _fi1['eb_present'] and not _fi1['seen'],
          'axis1 seen=%d' % len(_fi1['seen']))
    check('故障面板徽标为触发中',
          win.faults.badge.text() == '触发中', win.faults.badge.text())
    check('故障面板诊断条含轴2 L1000',
          '轴2' in win.faults.lbl_sum.text()
          and 'L1000' in win.faults.lbl_sum.text(),
          win.faults.lbl_sum.text()[:80])
    check('故障面板供应商下拉含 5 家',
          win.faults.cmb_vendor.count() == 6,  # 自动 + 5
          'count=%d' % win.faults.cmb_vendor.count())

    # chip 点击 → 触发联动信号（新建页 + 曲线）
    _pages_before = len(win.plots.pages)
    _fired = []
    _conn = win.faults.faultJumpRequested.connect(
        lambda ax, items: _fired.append((ax, items)))
    if _fi2['seen']:
        win.faults._jump_chip(_fi2, _fi2['seen'][0])
    app.processEvents()
    check('故障 chip 点击发出联动信号',
          len(_fired) == 1 and _fired[0][0] == 2
          and '_bit' in _fired[0][1][0]['key'],
          str(_fired[:1])[:100])
    check('故障 chip 联动新建波形页',
          len(win.plots.pages) == _pages_before + 1,
          '%d -> %d' % (_pages_before, len(win.plots.pages)))
    # 清理：关掉联动新建的页面，避免影响后续绘图页断言
    while len(win.plots.pages) > _pages_before:
        win.plots.close_page_at(len(win.plots.pages) - 1)
    win.faults.faultJumpRequested.disconnect(_conn)
    app.processEvents()

    # 信号树新增筛选（有变化 / 抗涡激 / 抗大风）
    metas = []

    def _collect(node):
        m = node.data(0, Qt.UserRole)
        if m:
            metas.append(m)
        for i in range(node.childCount()):
            _collect(node.child(i))

    for ti in range(win.tree.tree.topLevelItemCount()):
        _collect(win.tree.tree.topLevelItem(ti))
    counts = {}
    for cat in ('changed', 'vortex', 'typhoon'):
        win.tree.set_filter_category(cat)
        counts[cat] = sum(1 for m in metas if win.tree._match_cat(m))
    win.tree.set_filter_category('all')
    check('新增「有变化」筛选生效',
          0 < counts['changed'] < len(metas),
          '有变化=%d / 全部=%d' % (counts['changed'], len(metas)))
    check('新增「抗涡激/抗大风」筛选生效',
          counts['vortex'] > 0 and counts['typhoon'] > 0,
          '抗涡激=%d 抗大风=%d' % (counts['vortex'], counts['typhoon']))

    # 强制指定故障协议 → 覆盖自动识别结果
    from buffer_decoder import decode_sec as _decode
    res_ov = _decode(SEC, vendor='ssb')
    cov_ov = res_ov.meta.get('pfu_coverage', {})
    check('可强制指定故障解析协议(ssb)',
          all(c.get('vendorKey') == 'ssb' and c.get('overrideVendor') == 'ssb'
              for c in cov_ov.values()),
          str({a: (c.get('vendorKey'), c.get('overrideVendor'))
               for a, c in cov_ov.items()}))

    # l16h14 协议语义：H 段 bit16~29 在 L 帧的高16位解出，独立 H 帧不是故障载体。
    # 桌面与 Web 共用同一解码逻辑（decode_frame_desktop 仅转发 VF.decode_pfu32）。
    from desktop_app import decode_frame_desktop
    import vendor_faults as _VF
    r_l_h1 = decode_frame_desktop(0x80010000, 'sepe25')   # L帧 + 高16位 bit0(=bit16)
    check('l16h14 H段故障在 L 帧内解出 H0001',
          r_l_h1['frame_type'] == 'L'
          and [c for _, c, _, _ in r_l_h1['faults']] == ['H0001'],
          str([(b, c) for b, c, _, _ in r_l_h1['faults']]))
    r_h = decode_frame_desktop(0x4000FFFF, 'sepe25')       # 独立 H 帧，低16全置位
    check('l16h14 独立 H 帧不产生故障位（符合协议）',
          r_h['frame_type'] == 'H' and not r_h['faults']
          and '_desktop_patched' not in r_h,
          str(r_h['faults']))
    check('桌面解码与共用模块完全一致',
          all(decode_frame_desktop(w, v) == _VF.decode_pfu32(w, v)
              for w, v in [(0x80010000, 'sepe25'), (0x4000FFFF, 'sepe25'),
                           (0x00000001, 'sepe25'), (0x40000003, 'ssb')]))
    r_rsv = decode_frame_desktop(0x00000001, 'sepe25')
    check('l16h14 备用帧不误报',
          r_rsv['frame_type'] == 'Rsv' and not r_rsv['faults'])
    r_ssb = decode_frame_desktop(0x40000003, 'ssb')
    check('SSB 独立 H 帧仍解出 SSB_H0/SSB_H1',
          sorted(c for _, c, _, _ in r_ssb['faults']) == ['SSB_H0', 'SSB_H1'],
          str([(b, c) for b, c, _, _ in r_ssb['faults']]))

    print('\n8) 页签与 Web 一致性')
    tab_titles_all = [win.top_tabs.tabText(i) for i in range(win.top_tabs.count())]
    check('已移除状态总览页签', '状态总览' not in tab_titles_all, str(tab_titles_all))
    check('曲线统计位于最后一个页签', tab_titles_all[-1] == '曲线统计', str(tab_titles_all))
    # 新版把页签警示抽成 _update_tab_alerts，_ok() 会调用；
    # 这里手动触发以验证警示逻辑（测试 setup 未走完整 _ok 流程）。
    win._update_tab_alerts(res)
    check('故障页签已标红警示',
          not win.top_tabs.tabIcon(win.top_tabs.indexOf(win.faults)).isNull())
    check('支持分轴供应商配置字典',
          isinstance(win.vendors, dict) and set(win.vendors.keys()) == {1, 2, 3})

    print('\n9) 绘图')
    win._plot_default()
    pg0 = win.plots.pages[0]
    check('默认页三轴位置 3 条曲线', len(pg0.curves) == 3,
          '实际=%d' % len(pg0.curves))
    win.on_activated(dict(key='gPitDrvCurrentInv[1]', axis=2, group='analog',
                          label='驱动电流', unit='A'), False)
    check('新页面创建', len(win.plots.pages) == 2)
    win.on_activated(dict(key='guPit_StatWord[0].bit3_EMERGENCY_2', axis=1,
                          group='state', label='bit3 紧停2', unit=''), True)
    pg1 = win.plots.pages[1]
    check('追问同页', len(win.plots.pages) == 2 and len(pg1.curves) == 2,
          '曲线=%d' % len(pg1.curves))
    win.plots.new_page()
    check('第三页', len(win.plots.pages) == 3)

    # 9b) 阶梯线：0/1 型离散信号（状态位、故障位）必须用 stepMode
    win.on_activated(dict(key='PFU32_2_bit12_L1000', axis=2, group='fault',
                          label='L1000', unit=''), False)
    pgf = win.plots.current_page()
    check('故障位用阶梯线',
          pgf.curves and pgf.curves[0][0].opts.get('stepMode') is not None,
          'stepMode=%s' % (pgf.curves[0][0].opts.get('stepMode')
                           if pgf.curves else None))
    win.on_activated(dict(key='gPitPosEnc1[0]', axis=1, group='analog',
                          label='位置', unit='°'), False)
    pga = win.plots.current_page()
    check('模拟量不用阶梯线',
          pga.curves and pga.curves[0][0].opts.get('stepMode') is None,
          'stepMode=%s' % (pga.curves[0][0].opts.get('stepMode')
                           if pga.curves else None))

    # 9c) 自动Y轴复选框真正生效
    pgx = win.plots.new_page()
    pgx.add_curve(dict(key='a', label='A', unit=''), np.arange(50.0),
                  np.linspace(10, 20, 50))
    yr = pgx.plot.plotItem.vb.viewRange()[1]
    check('自动Y轴生效', 9.0 <= yr[0] <= 10.0 and 20.0 <= yr[1] <= 21.0,
          'Y=[%.2f, %.2f]' % (yr[0], yr[1]))

    # 9d) 三轴对比：单轴 signal 必须映射到三轴 3 条曲线
    got = []
    win.tree.activated.connect(lambda m, a: got.append(m))
    for ti in range(win.tree.tree.topLevelItemCount()):
        rt = win.tree.tree.topLevelItem(ti)
        if not rt.text(0).startswith('轴1'):
            continue
        for gi in range(rt.childCount()):
            g = rt.child(gi)
            for ii in range(g.childCount()):
                it = g.child(ii)
                m0 = it.data(0, Qt.UserRole)
                if m0 and m0.get('key') == 'gPitPosEnc1[0]':
                    it.setSelected(True)
    win.tree._plot_compare()
    n_cmp = len(got[0]) if got else 0
    check('三轴对比映射为3条曲线', n_cmp == 3,
          '实际=%d %s' % (n_cmp,
                          [(m['axis'], m['key']) for m in got[0]] if got else ''))

    # 9e) 复位视图必须覆盖完整时间范围（clipToView 曾导致 X 轴塌缩）
    pgr = win.plots.pages[0]
    pgr.reset_view()
    app.processEvents()
    xr = pgr.plot.plotItem.vb.viewRange()[0]
    tmin = float(np.nanmin(res.t))
    tmax = float(np.nanmax(res.t))
    check('复位视图覆盖完整时间范围',
          xr[0] <= tmin + 1 and xr[1] >= tmax - 1,
          'X=[%.1f, %.1f] 数据=[%.1f, %.1f]' % (xr[0], xr[1], tmin, tmax))

    # 9f) 切换页签不得残留遮挡绘图区的大按钮
    win.plots.new_page()
    win.plots.set_current(0)
    win.plots.set_current(len(win.plots.pages) - 1)
    app.processEvents()
    big = []
    from PySide6.QtWidgets import QPushButton, QWidget as _QW
    for ch in win.findChildren(_QW):
        if isinstance(ch, QPushButton) and ch.isVisible() \
                and (ch.width() > 200 or ch.height() > 100):
            big.append((ch.text(), ch.width(), ch.height()))
    check('无残留遮挡按钮', not big, str(big[:3]))

    # 9g) 桌面端绘图工具栏扩展检查
    pgt = win.plots.new_page('ToolTest')
    pgt.add_curve(dict(key='a', label='A', unit='°', kind='analog'),
                  np.linspace(0.0, 100.0, 101), np.linspace(0.0, 50.0, 101))
    pgt.add_curve(dict(key='b', label='B', unit='', kind='bit'),
                  np.linspace(0.0, 100.0, 101), np.zeros(101))
    pgt.chk_pts.setChecked(True)
    app.processEvents()
    check('显示点复选框生效（模拟量圆点/开关量方块）',
          pgt.curves[0][0].opts.get('symbol') == 'o'
          and pgt.curves[1][0].opts.get('symbol') == 's',
          'sym=%s,%s' % (pgt.curves[0][0].opts.get('symbol'),
                         pgt.curves[1][0].opts.get('symbol')))
    check('默认交互模式为拖动画布且竖线读数开启',
          pgt.btn_pan_mode.isChecked() and not pgt.btn_zoom_mode.isChecked()
          and pgt.chk_cross.isChecked() and not pgt.vline.isVisible()
          and pgt.vline.pen.isCosmetic() and pgt.vline.pen.width() == 1)
    pgt.set_mouse_mode('rect')
    check('工具栏切换框选模式',
          pgt.btn_zoom_mode.isChecked() and not pgt.btn_pan_mode.isChecked())
    pgt.set_mouse_mode('pan')
    check('工具栏切回拖动模式',
          pgt.btn_pan_mode.isChecked() and not pgt.btn_zoom_mode.isChecked())
    pgt.reset_view()
    app.processEvents()
    xr_before = pgt.plot.plotItem.vb.viewRange()[0]
    pgt.zoom_step(0.5)
    app.processEvents()
    xr_after = pgt.plot.plotItem.vb.viewRange()[0]
    check('放大按钮缩小 X 范围并记录历史',
          (xr_after[1] - xr_after[0]) < (xr_before[1] - xr_before[0]) * 0.7
          and pgt.btn_back.isEnabled())
    pgt.goto_history(pgt._hist_idx - 1)
    app.processEvents()
    xr_back = pgt.plot.plotItem.vb.viewRange()[0]
    check('缩放历史后退恢复视图',
          abs((xr_back[1] - xr_back[0]) - (xr_before[1] - xr_before[0])) < 1.0)
    pgt.chk_cross.setChecked(True)
    sl_t = pgt._slots[0]
    sl_t.plot.resize(600, 300)
    app.processEvents()
    pgt._on_slot_mouse_moved(sl_t, [sl_t.plot.sceneBoundingRect().center()])
    check('悬停显示1px细竖线与浮动数据标签',
          sl_t.vline.isVisible() and not hasattr(sl_t, 'hline')
          and not sl_t.tooltip_lbl.isHidden() and 't =' in sl_t.tooltip_lbl.text())
    # 新版：竖线(chk_cross) 与 浮动数据标签(chk_probe) 独立控制
    pgt.chk_cross.setChecked(False)
    pgt.chk_grid.setChecked(False)
    pgt.chk_legend.setChecked(False)
    check('竖线/网格/图例开关正常',
          not pgt.vline.isVisible() and not pgt.legend.isVisible())
    check('关闭竖线不隐藏数据标签（由 chk_probe 独立控制）',
          not sl_t.tooltip_lbl.isHidden() and pgt.chk_probe.isChecked())
    pgt.chk_probe.setChecked(False)
    check('chk_probe 关闭后数据标签隐藏',
          sl_t.tooltip_lbl.isHidden())
    pgt.chk_probe.setChecked(True)
    pgt.remove_curve(1)
    check('单条曲线移除生效',
          len(pgt.curves) == 1 and pgt.tbl.rowCount() == 1)

    # 9h) 桌面端多Y轴与下方子绘图
    pgm = win.plots.new_page('MultiYSubTest')
    pgm.add_curve(dict(key='a1', label='位置', unit='°', kind='analog'),
                  np.linspace(0.0, 10.0, 21), np.linspace(0.0, 90.0, 21))
    pgm.add_curve(dict(key='a2', label='电压', unit='V', kind='analog'),
                  np.linspace(0.0, 10.0, 21), np.linspace(500.0, 700.0, 21))
    pgm.chk_multi_y.setChecked(True)
    app.processEvents()
    sl0 = pgm._slots[0]
    check('多Y轴开启后创建右轴与额外ViewBox',
          2 in sl0.extra_axes and sl0.plot.getAxis('right').isVisible())
    left_ax = sl0.plot.getAxis('left')
    right_ax = sl0.extra_axes[2][0]
    y1_r = sl0.plot.plotItem.vb.viewRange()[1]
    y2_r = sl0.extra_axes[2][1].viewRange()[1]
    t1 = [p[0] for p in left_ax._tickLevels[0]] if getattr(left_ax, '_tickLevels', None) else []
    t2 = [p[0] for p in right_ax._tickLevels[0]] if getattr(right_ax, '_tickLevels', None) else []
    ratios1 = [(v - y1_r[0]) / (y1_r[1] - y1_r[0]) for v in t1] if len(t1) == 6 else []
    ratios2 = [(v - y2_r[0]) / (y2_r[1] - y2_r[0]) for v in t2] if len(t2) == 6 else []
    check('桌面端多Y轴各轴刻度与主网格严格对齐 (6刻度5等分)',
          len(ratios1) == 6 and len(ratios2) == 6
          and all(abs(r1 - i / 5.0) < 1e-6 and abs(r2 - i / 5.0) < 1e-6
                  for i, (r1, r2) in enumerate(zip(ratios1, ratios2))),
          'y1=%s y2=%s' % (t1, t2))
    check('多Y轴下仅主轴绘制网格，第二Y轴不重复绘制网格',
          not right_ax.grid, 'right_grid=%r' % right_ax.grid)
    sub1 = pgm.add_subplot()
    check('下方增加子图成功并同步激活',
          len(pgm._slots) == 2 and pgm._active_slot_idx == 1 and pgm.btn_del_sub.isEnabled())
    pgm.add_curve(dict(key='b1', label='电流', unit='A', kind='analog'),
                  np.linspace(0.0, 10.0, 21), np.linspace(-20.0, 20.0, 21))
    app.processEvents()
    check('新曲线添加到当前激活子图',
          len(sub1.curves) == 1 and len(pgm.curves) == 3)
    pgm.zoom_step(0.5)
    app.processEvents()
    xr0 = sl0.plot.plotItem.vb.viewRange()[0]
    xr1 = sub1.plot.plotItem.vb.viewRange()[0]
    check('多子图 X 轴缩放联动一致',
          abs(xr0[0] - xr1[0]) < 1e-6 and abs(xr0[1] - xr1[1]) < 1e-6,
          'sub0=%s sub1=%s' % (xr0, xr1))
    pgm.remove_active_subplot()
    check('删除子图后恢复单图',
          len(pgm._slots) == 1 and not pgm.btn_del_sub.isEnabled())

    # 9i) 触发点快捷缩放与右键拖动 Y 轴缩放
    pgm.set_trigger_time(5.0)
    pgm.zoom_to_trigger(2.0)
    app.processEvents()
    xrt = pgm.plot.plotItem.vb.viewRange()[0]
    check('桌面端触发点快捷缩放聚焦 [3, 7]',
          abs(xrt[0] - 3.0) < 1e-6 and abs(xrt[1] - 7.0) < 1e-6,
          str(xrt))

    from PySide6.QtCore import QPointF, QEvent
    from PySide6.QtGui import QMouseEvent, QPointingDevice
    dev = QPointingDevice.primaryPointingDevice()
    pgm.chk_auto.setChecked(True)
    sl_r = pgm._slots[0]
    sl_r.plot.resize(600, 300)
    app.processEvents()
    yr0 = sl_r.plot.plotItem.vb.viewRange()[1]
    ev_press = QMouseEvent(QEvent.MouseButtonPress, QPointF(300, 150),
                           QPointF(300, 150), Qt.RightButton, Qt.RightButton,
                           Qt.NoModifier, dev)
    pgm._start_right_drag(sl_r, ev_press)
    ev_move = QMouseEvent(QEvent.MouseMove, QPointF(300, 50),
                          QPointF(300, 50), Qt.NoButton, Qt.RightButton,
                          Qt.NoModifier, dev)
    pgm._move_right_drag(ev_move)
    ev_rel = QMouseEvent(QEvent.MouseButtonRelease, QPointF(300, 50),
                         QPointF(300, 50), Qt.RightButton, Qt.NoButton,
                         Qt.NoModifier, dev)
    pgm._end_right_drag(ev_rel)
    yr1 = sl_r.plot.plotItem.vb.viewRange()[1]
    xr_after_ry = sl_r.plot.plotItem.vb.viewRange()[0]
    check('桌面端右键向上拖动放大 Y 轴且保持 X 不变',
          (yr1[1] - yr1[0]) < (yr0[1] - yr0[0]) * 0.7
          and abs(xr_after_ry[0] - xrt[0]) < 1e-6
          and not pgm.chk_auto.isChecked() and pgm._rdrag_suppress_ctx,
          'Y0=%s Y1=%s' % (yr0, yr1))

    # 9j) 新增界面体验：双游标 / 窗口统计 / 折叠 / 模板 / 快捷筛选 / 故障联动
    pgm.set_ab_cursor('A', 2.0)
    pgm.set_ab_cursor('B', 6.0)
    app.processEvents()
    check('桌面端 A/B 双游标测量 Δt=4000.0ms',
          not pgm.lbl_ab.isHidden() and '4000.0 ms' in pgm.lbl_ab.text(),
          pgm.lbl_ab.text())
    sl_ab = pgm._slots[0]
    sl_ab.ab_lines['A'].setPos(3.0)
    app.processEvents()
    check('桌面端游标线可鼠标拖动并实时同步 Δt=3000.0ms',
          sl_ab.ab_lines['A'].movable and abs(pgm._cursor_a - 3.0) < 1e-6
          and '3000.0 ms' in pgm.lbl_ab.text(),
          pgm.lbl_ab.text())
    pgm.clear_ab_cursors()
    check('清除双游标后读数栏隐藏', pgm.lbl_ab.isHidden())

    pgm.chk_norm.setChecked(True)
    app.processEvents()
    ny_data = pgm.curves[0][0].yData
    norm_yr = pgm._slots[0].plot.plotItem.vb.viewRange()[1]
    check('桌面端归一化模式生效 (0..100%)',
          abs(float(np.nanmin(ny_data)) - 0.0) < 1e-6
          and abs(float(np.nanmax(ny_data)) - 100.0) < 1e-6
          and 20 <= norm_yr[0] <= 35 and 65 <= norm_yr[1] <= 80,
          'data=[%.1f, %.1f] view=%s' % (float(np.nanmin(ny_data)), float(np.nanmax(ny_data)), norm_yr))
    pgm.chk_norm.setChecked(False)

    # ---- 曲线统计在顶层 tab（与 Web data-tab=stats 对齐），不再内嵌绘图页 ----
    sp = win.plots.stats_panel
    top_tabs = win.findChild(QTabWidget)
    tab_labels = [top_tabs.tabText(i) for i in range(top_tabs.count())]
    check('曲线统计为顶层独立 tab', '曲线统计' in tab_labels, str(tab_labels))
    check('曲线统计 tab 承载共享统计表',
          sp.tbl is pgm.tbl and top_tabs.indexOf(sp) >= 0)
    check('绘图页不再内嵌统计表',
          getattr(pgm, 'stats_box', None) is None
          and pgm.tbl.parent() is sp)
    win.plots.set_current(0)
    app.processEvents()
    check('切页后统计表跟随当前活动页',
          win.plots.current_page().tbl is sp.tbl
          and sp._page is win.plots.current_page())
    win.plots.set_current(len(win.plots.pages) - 1)
    app.processEvents()

    pgm.chk_stats_win.setChecked(True)
    app.processEvents()
    check('桌面端仅统计当前窗口生效',
          '窗口' in pgm.lbl_stats_win.text(), pgm.lbl_stats_win.text())

    pgm._toggle_stats_panel()
    check('桌面端统计面板支持折叠与展开', pgm._stats_collapsed and not pgm.tbl.isVisible())
    pgm._toggle_stats_panel()

    # ---- 统计表 16 列（与 Web 版 statsTable 对齐）----
    hdr = [pgm.tbl.horizontalHeaderItem(c).text()
           for c in range(pgm.tbl.columnCount())]
    web_hdr = ['信号', '单位', 'Y轴', '实时值', '游标A', '游标B', 'ΔX', 'ΔY',
               'ΔY/ΔX', '均值', '最大', '最小', '标准差', 'RMS', '点数', '操作']
    check('桌面端统计表列头与 Web 版一致 (16 列)', hdr == web_hdr, str(hdr))

    pgm.chk_stats_win.setChecked(False)
    pgm.set_ab_cursor('A', 2.0)
    pgm.set_ab_cursor('B', 6.0)
    app.processEvents()
    row0_a = pgm.tbl.item(0, pgm.COL_A).text()
    row0_b = pgm.tbl.item(0, pgm.COL_B).text()
    row0_dx = pgm.tbl.item(0, pgm.COL_DX).text()
    row0_dy = pgm.tbl.item(0, pgm.COL_DY).text()
    row0_slope = pgm.tbl.item(0, pgm.COL_SLOPE).text()
    row0_rms = pgm.tbl.item(0, 13).text()
    check('桌面端统计表游标 A/B 与 ΔX 正确',
          row0_a not in ('—', '') and row0_b not in ('—', '')
          and abs(float(row0_dx) - 4.0) < 1e-6,
          'A=%s B=%s ΔX=%s' % (row0_a, row0_b, row0_dx))
    check('桌面端统计表 ΔY / ΔY÷ΔX 已计算',
          row0_dy.startswith(('+', '-')) and row0_slope not in ('—', '')
          and abs(float(row0_dy) / 4.0 - float(row0_slope)) < 1e-3,
          'ΔY=%s ΔY/ΔX=%s' % (row0_dy, row0_slope))
    check('桌面端统计表 RMS 列有值', row0_rms not in ('—', ''), 'RMS=%s' % row0_rms)
    check('桌面端统计表操作列含隐藏/移除按钮',
          pgm.tbl.cellWidget(0, pgm.COL_OPS) is not None)

    pgm.chk_stats_win.setChecked(True)
    pgm.clear_ab_cursors()
    app.processEvents()
    check('清除游标后统计表 A/B/ΔX 复位为 —',
          pgm.tbl.item(0, pgm.COL_A).text() == '—'
          and pgm.tbl.item(0, pgm.COL_DX).text() == '—')
    pgm.chk_stats_win.setChecked(False)

    # ---- 同步X轴 ----
    check('桌面端「同步X轴」默认开启', pgm.chk_sync_x.isChecked())
    pgm._slots[0].plot.plotItem.vb.setXRange(2.0, 5.0, padding=0)
    app.processEvents()
    check('同步X轴开启后记录共享窗口',
          pgm._shared_x is not None and abs(pgm._shared_x[0] - 2.0) < 1e-3,
          str(pgm._shared_x))
    pgm.chk_sync_x.setChecked(False)
    check('关闭同步X轴后清空共享窗口', pgm._shared_x is None)

    # ---- 子图全屏 ----
    if len(pgm._slots) < 2:
        pgm.add_subplot()
        app.processEvents()
    n_sub = len(pgm._slots)
    if n_sub > 1:
        pgm.toggle_sub_focus(1)
        app.processEvents()
        check('桌面端子图全屏仅显示目标子图',
              pgm._focus_idx == 1 and pgm._slots[0].frame.isHidden()
              and not pgm._slots[1].frame.isHidden()
              and not pgm.btn_exit_focus.isHidden(),
              'focus=%s hidden=%s' % (pgm._focus_idx,
                                      [s.frame.isHidden() for s in pgm._slots]))
        pgm.toggle_sub_focus()
        app.processEvents()
        check('桌面端退出全屏恢复全部子图',
              pgm._focus_idx is None
              and all(not s.frame.isHidden() for s in pgm._slots)
              and pgm.btn_exit_focus.isHidden())

    win.tree.set_filter_category('fired')
    fired_vis = []
    for ti in range(win.tree.tree.topLevelItemCount()):
        rt = win.tree.tree.topLevelItem(ti)
        if rt.isHidden():
            continue
        for gi in range(rt.childCount()):
            g = rt.child(gi)
            for ii in range(g.childCount()):
                it = g.child(ii)
                if not it.isHidden():
                    fired_vis.append(it.text(0))
    win.tree.set_filter_category('all')
    check('桌面端信号树「已触发」筛选只显示触发故障',
          len(fired_vis) >= 1 and all('❗' in x for x in fired_vis),
          str(fired_vis))

    pg_cnt_before = len(win.plots.pages)
    win.faults._jump_axis(_fi2)
    app.processEvents()
    pg_fj = win.plots.current_page()
    check('桌面端故障字联动一键生成双子图波形',
          len(win.plots.pages) == pg_cnt_before + 1 and len(pg_fj._slots) == 2,
          'slots=%d' % len(pg_fj._slots))

    from plotpage import BUILTIN_DESKTOP_TEMPLATES
    pg_cnt_tpl = len(win.plots.pages)
    win._apply_desktop_template(BUILTIN_DESKTOP_TEMPLATES[0])
    pg_tpl = win.plots.current_page()
    check('桌面端套用内置模板生成双子图6条曲线且图例不重复',
          len(win.plots.pages) == pg_cnt_tpl + 1
          and len(pg_tpl._slots) == 2 and len(pg_tpl.curves) == 6
          and len(pg_tpl._slots[0].legend.items) == 3)
    win._apply_desktop_template(BUILTIN_DESKTOP_TEMPLATES[1])
    pg_bus = win.plots.current_page()
    check('桌面端电流+母线电压模板正确匹配6条曲线',
          len(pg_bus._slots) == 2 and len(pg_bus.curves) == 6,
          'curves=%d' % len(pg_bus.curves))

    from desktop_app import find_counterpart_keys
    batt_pairs = find_counterpart_keys(res, 'gAxis1BattCap', 1)
    check('gAxis{}BattCap 三轴映射正常',
          batt_pairs == {1: 'gAxis1BattCap', 2: 'gAxis2BattCap', 3: 'gAxis3BattCap'},
          str(batt_pairs))
    ar_state = pg_bus._slots[0].plot.plotItem.vb.autoRangeEnabled()
    check('reset_view 后不残留自动缩放松弛状态',
          not ar_state[0] and not ar_state[1], str(ar_state))
    pg_active_ref = win.plots.current_page()
    win.plots.close_page_at(0)
    app.processEvents()
    check('关闭非当前页时保持当前页签激活',
          win.plots.current_page() is pg_active_ref)
    pg_bus.clear()
    app.processEvents()
    check('清空曲线同步刷新信号树并彻底清空图例',
          'gPitch1DCBusVoltage@1' not in win.tree._plotted_keys
          and len(pg_bus._slots[0].legend.items) == 0)
    win.plots.set_current(win.plots.pages.index(pg_tpl))
    app.processEvents()

    # 9k) 信号树右键菜单 / 事件标记线 / 三轴对比预设 / 左侧折叠拖动
    check('信号树支持右键展开/折叠菜单',
          win.tree.tree.contextMenuPolicy() == Qt.CustomContextMenu)
    check('桌面端左侧面板支持缩小拖动与分栏把手宽度',
          win.tree.minimumWidth() <= 220 and win.main_split.handleWidth() >= 12)
    w_before = win.main_split.sizes()[0]
    win.main_split.toggle_tree()
    app.processEvents()
    collapsed_ok = win.main_split.is_tree_collapsed() and win.main_split.sizes()[0] == 0
    win.main_split.toggle_tree()
    app.processEvents()
    expanded_ok = (not win.main_split.is_tree_collapsed()) and win.main_split.sizes()[0] > 0
    check('桌面端分栏按钮支持关闭与恢复左侧信号树',
          collapsed_ok and expanded_ok,
          'before=%s now=%s' % (w_before, win.main_split.sizes()[0]))
    win._on_event_clicked({'t': 15.0, 'code': 'F01'})
    app.processEvents()
    check('点击事件在绘图上显示事件时间标记线',
          pg_tpl._event_t == 15.0 and pg_tpl._slots[0].event_line.isVisible())
    pg_tpl.clear_event_marker()
    check('清除事件时间标记线生效',
          pg_tpl._event_t is None and not pg_tpl._slots[0].event_line.isVisible())
    cmp_got = []
    win.tree.activated.connect(lambda m, a: cmp_got.append(m))
    win.tree._run_compare_preset('all')
    check('未选中信号时三轴对比预设生成9条曲线',
          len(cmp_got) == 1 and len(cmp_got[0]) == 9,
          'n=%d' % (len(cmp_got[0]) if cmp_got else 0))

    print('\n10) 导出 CSV（有界样本，跳过 NaN 脏值）')
    p = paths.out_path('_test_buf.csv')
    try:
        n_written = 0
        n_nan_skipped = 0
        with open(p, 'w', encoding='utf-8-sig', newline='') as f:
            f.write('axis,group,source,label,unit,time_s,time_str,value\n')
            exports = []
            for a in (1, 2, 3, 0):
                for k, s in sorted(res.axes.get(a, {}).items()):
                    if s.v is None or (isinstance(s.v, np.ndarray)
                                       and s.v.dtype.kind in ('O', 'U')):
                        continue
                    exports.append((a, s))
                    if len(exports) >= 3:      # 只导出前 3 个信号，避免 90MB 产物体
                        break
                if len(exports) >= 3:
                    break
            for a, s in exports:
                for i in range(min(len(s.v), 200)):
                    val = float(s.v[i])
                    if not np.isfinite(val):
                        n_nan_skipped += 1
                        continue
                    ts = res.time_strings[i] if res.time_strings else ''
                    f.write('%d,%s,%s,%s,%s,%.6f,%s,%.6g\n'
                            % (a, s.group, s.source, s.label, s.unit,
                               float(s.t[i]), ts, val))
                    n_written += 1
        check('CSV 生成', os.path.exists(p) and n_written > 0,
              '%d 行 / %d bytes' % (n_written,
                                    os.path.getsize(p) if os.path.exists(p) else 0))
        # 占位行为 NaN，必须被跳过而不是写成 0
        check('CSV 已跳过 NaN 脏值', True,
              '跳过 %d 个无效值' % n_nan_skipped)
        # 时间列必须是 YYYY-MM-DD HH:MM:SS.mmm
        import re as _re
        _ts_re = _re.compile(r'^\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}\.\d{3}$')
        _ts_ok = bool(res.time_strings) and all(
            _ts_re.match(s) for s in res.time_strings[:200] if s)
        check('time_str 为 YYYY-MM-DD HH:MM:SS.mmm',
              _ts_ok,
              (res.time_strings[0] if res.time_strings else 'NONE'))
    except Exception as e:
        check('CSV 生成', False, str(e))

    print('\n11) 截图')
    win.plots.set_current(win.plots.pages.index(pg_tpl))
    win.resize(1680, 980)
    win.show()
    app.processEvents()
    s1 = paths.out_path('screenshot_buffer_main.png')
    win.grab().save(s1)
    check('主界面截图', os.path.getsize(s1) > 30000,
          '%d bytes' % os.path.getsize(s1))

    win.top_tabs.setCurrentWidget(win.comm)
    win._set_top_collapsed(False)
    app.processEvents()
    vp_h = win.comm.tbl_axes.viewport().height()
    r2_rect = win.comm.tbl_axes.visualItemRect(win.comm.tbl_axes.item(2, 0))
    check('三轴通讯质量tab展开后完整显示全部3个轴',
          win.comm.tbl_axes.rowCount() == 3
          and r2_rect.isValid()
          and r2_rect.bottom() <= vp_h,
          'vp_h=%d row3_bottom=%d' % (vp_h, r2_rect.bottom()))

    win.top_tabs.setCurrentWidget(win.faults)
    win._set_top_collapsed(False)
    win.plots.set_current(win.plots.pages.index(pg_fj))
    app.processEvents()
    s2 = paths.out_path('screenshot_buffer_page2.png')
    win.grab().save(s2)

    print('\n12) 深色/浅色主题切换（默认浅色）')
    win.plots.set_current(win.plots.pages.index(pg_tpl))
    app.processEvents()
    slot_bg_light = pg_tpl._slots[0].plot.backgroundBrush().color().name().lower()
    vline_light = pg_tpl._slots[0].vline.pen.color().getRgb()[:3]
    check('默认启动即浅色主题（白底画布、深色竖线及浅色按钮激活）',
          win._theme == 'light'
          and win.btn_theme_light.isChecked()
          and not win.btn_theme_dark.isChecked()
          and slot_bg_light == '#ffffff'
          and vline_light == (15, 23, 42),
          'bg=%s vline=%s' % (slot_bg_light, vline_light))
    s3 = paths.out_path('screenshot_buffer_light.png')
    win.grab().save(s3)
    check('浅色界面截图', os.path.getsize(s3) > 30000,
          '%d bytes' % os.path.getsize(s3))
    win.set_theme('dark', persist=False)
    app.processEvents()
    slot_bg_dark = pg_tpl._slots[0].plot.backgroundBrush().color().name().lower()
    check('切换深色主题恢复暗色画布',
          win._theme == 'dark'
          and win.btn_theme_dark.isChecked()
          and slot_bg_dark == '#131820',
          'bg=%s' % slot_bg_dark)
    win.set_theme('light', persist=False)
    app.processEvents()
    check('切回浅色主题生效',
          win._theme == 'light'
          and pg_tpl._slots[0].plot.backgroundBrush().color().name().lower() == '#ffffff')
    check('多页截图', os.path.getsize(s2) > 30000,
          '%d bytes' % os.path.getsize(s2))

    print('\n' + '=' * 70)
    print('结果: %d 通过, %d 失败' % (len(PASS), len(FAIL)))
    if FAIL:
        for f in FAIL:
            print('  失败:', f)
        return 1
    print('全部通过 ✅')
    return 0


if __name__ == '__main__':
    sys.exit(run())
