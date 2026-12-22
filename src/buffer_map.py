# -*- coding: utf-8 -*-
"""
buffer_map.py —— Buffer(.sec) 变桨通道 → 通讯协议字段 映射表

关键背景
========
Buffer 是**主控**把变桨发来的 TPDO 解析后记录下来的快照。
因此各通道的"完成度"不同：

  ① 已被主控解析成物理量  → 直接用，不做任何换算
  ② 仍是原始状态字/故障字 → 必须按 FDJL-JS-56-V2 协议位定义二次解码
  ③ 主控自有信号（安全链/运行控制等）→ 与协议无关

本模块只描述"变桨相关"的通道，并按上述三类标注。

轴编号约定
==========
    axis=1 / 2 / 3  →  变桨轴1 / 轴2 / 轴3（驱动器 TPDO 上报的轴级量）
    axis=0          →  **主控**（主控自有的整机状态、安全链、控制字等，
                        不属于任何一支轴，信号树中作为独立「主控」节点）

重要更正
========
参照 F374 实测数据：

  * 真正的协议 Pitch_StatWord 是 **guPit_StatWord[0/1/2]**（对应轴1/2/3）
    实测取值 0x00/0x01/0x02/0x08/0x81/0x82/0x88，完美吻合
    协议位定义（bit0 STANDBY / bit1 NORMAL / bit3 EMERGENCY_2 / bit7 Heartbeat）

  * **gPitch_StatWord 在 F374 上全程恒为 0**（废弃通道）；
    但 F325b2（W18000_260 原型机）恰恰相反：guPit_StatWord[0/1/2] 全为 0，
    gPitch_StatWord 才是运行状态字（0x1002/0x1082，bit7 心跳翻转）。
    故两者都不可盲目信任，解码时会检测整字全零并给出告警

  * **gPitch{n}Status1 就是协议表13 的 PitchStatus1（PDO word 14，16 位位域）**，
    按 STATUS1_BITS 位表逐位解析：F374 实测 0x0/0x1/0x2/0x3（bit0 使能 / bit1 91°开关），
    F325b2 实测 0x8001/0x8003/0x8002（bit15 抗涡激微调反馈 + bit0/bit1）。
    此前把它当成"0~3 状态机枚举"是错的，已改为逐位解析

  * **gPitch{n}Status2 / Status3 是 16 位状态字**，可直接套协议位定义
    （实测 0x8004 = bit2 驱动器总故障 + bit15 驱动器抱闸故障，语义正确）

  * **故障字在 buffer 中被拆成 _L / _H 两个 16 位通道**，
    需自行组合成 32 位，再按 2.5 代循环上传规则解码
"""

import os
import json
import paths

# ============================================================
# 一、通道角色分类
# ============================================================
# 角色说明:
#   'raw'      需按协议二次解码
#   'parsed'   主控已解析为物理量，直接使用
#   'unrelated' 主控自有信号，与变桨协议无关
#   'unknown'  语义待确认

# ---- 1. 已被主控解析成物理量的模拟量 (raw_value * 1 = 物理值) ----
PARSED_ANALOG = {
    # 通道名(模板)            : (中文名, 单位, 轴模板或None, 说明)
    'gPitPosEnc1[{}]':        ('编码器位置', '°',   'idx0', '协议 0.01°，主控已除100'),
    'gPitSpeed[{}]':          ('变桨实际速度', '°/s', 'idx0', '协议 0.01°/s，主控已除100'),
    'gPitDrvCurrentInv[{}]':  ('变桨驱动电流', 'A',  'idx0', '协议 0.1A，主控已除10'),
    'gPitch{}DCBusVoltage':   ('驱动器母线电压', 'V', 'one_based', '协议 V，未缩放'),
    'gPitAxisBattVolt[{}]':   ('后备电源电压', 'V',  'idx0', '协议 V，未缩放'),
    'gAxis{}BattCap':         ('后备电源容量', '%',  'one_based', '协议 %'),
    'gPitMotorTemp[{}]':      ('电机温度', '℃',     'idx0', '分时复用+(-40偏移)，主控已还原'),
    'gPitAxisBoxTemp[{}]':    ('轴柜温度', '℃',     'idx0', '分时复用，主控已解'),
    'gPitBattBoxTemp[{}]':    ('电容柜温度', '℃',   'idx0', '分时复用，主控已解'),
    'grPitGravitySensorTemp[{}]': ('重力传感器温度', '℃', 'idx0', '分时复用，主控已解'),
    'gPitHubTemp':            ('轮毂温度', '℃',     None, '分时复用，主控已解'),
    'grPitLockMotorCurrent[{}]': ('叶片电动锁电机电流', 'A', 'idx0', '协议 0.1A'),
    'grPitMotPow[{}]':        ('电机发电功率', 'W',  'idx0', '主控计算量'),
    'grPitMotPowAvg[{}]':     ('变桨电机平均功率', 'W', 'idx0', '主控计算量'),
    'grPitMotPowAvg10min[{}]': ('变桨电机10min平均功率', 'W', 'idx0', '主控计算量'),
    'grPitDrvCurrentStdVal[{}]': ('驱动电流标准差', '', 'idx0', '主控计算量'),
    'grPitDrvCurrentWarmValue[{}]': ('驱动电流热保护值', '', 'idx0', '主控计算量'),
    'grPitDrvCurrentPTPValue[{}]': ('驱动电流PTP值', '', 'idx0', '主控计算量'),
    'grPitDrvCurrentPTPWarnValue[{}]': ('驱动电流PTP报警值', '', 'idx0', '主控计算量'),
    'grPitchDrvCurrentNotch[{}]': ('驱动电流陷波值', '', 'idx0', '主控计算量'),
    # IMU —— 注意 F374 实测全为 0（该机型未配置 IMU 或未上传）
    'grPitAccelerationX_MPU[{}]': ('IMU X轴加速度', 'g', 'idx0', '协议 4/32768，主控已还原'),
    'grPitAccelerationY_MPU[{}]': ('IMU Y轴加速度', 'g', 'idx0', '协议 4/32768，主控已还原'),
    'grPitAccelerationZ_MPU[{}]': ('IMU Z轴加速度', 'g', 'idx0', '协议 4/32768，主控已还原'),
}

# ---- 2. 需要按协议二次解码的原始字段 ----
# 故障字：buffer 拆成 _L/_H，需组合
RAW_FAULT_WORDS = {
    # 轴: (L通道, H通道, 32位通道[可能全0不可用])
    1: ('gDriverErrWord1_L', 'gDriverErrWord1_H', 'gDriverErrorWord1', 0),
    2: ('gDriverErrWord2_L', 'gDriverErrWord2_H', 'gDriverErrorWord2', 1),
    3: ('gDriverErrWord3_L', 'gDriverErrWord3_H', 'gDriverErrorWord3', 2),
}

# 真正的 Pitch_StatWord（16位，协议表12）
STATWORD_CHANNEL = {
    1: 'guPit_StatWord[0]',
    2: 'guPit_StatWord[1]',
    3: 'guPit_StatWord[2]',
}

# PitchStatus2（16位，协议表15）——可直接套位定义
STATUS2_CHANNEL = {
    1: 'gPitch1Status2',
    2: 'gPitch2Status2',
    3: 'gPitch3Status2',
}

# PitchStatus3（16位，协议表17）——可直接套位定义
STATUS3_CHANNEL = {
    1: 'gPitch1Status3',
    2: 'gPitch2Status3',
    3: 'gPitch3Status3',
}

# ---- 3. 控制字（主控→变桨，回读到 buffer） ----
# 注意：PitContWord1 仅对应分轴 gPitchPitCtrlWord1[0/1/2]，与 gPitchCtrlWord1 无关
CTRLWORD1_CHANNEL = None
CTRLWORD2_CHANNEL = 'gPitchCtrlWord2'
CTRLWORD1_PER_AXIS = {1: 'gPitchPitCtrlWord1[0]',
                      2: 'gPitchPitCtrlWord1[1]',
                      3: 'gPitchPitCtrlWord1[2]'}
CTRLWORD3_PER_AXIS = {1: 'gPitchPitCtrlWord3[0]',
                      2: 'gPitchPitCtrlWord3[1]',
                      3: 'gPitchPitCtrlWord3[2]'}

# ---- 4. 开关量 / 设备状态 ----
SWITCH_DEVICE_CHANNEL = {
    1: 'guPitSwitchDeviceState[0]',
    2: 'guPitSwitchDeviceState[1]',
    3: 'guPitSwitchDeviceState[2]',
}

# 控制字1（主控→变桨）各轴心跳位：(通道名, bit位, 符号)
CTRLWORD1_HEARTBEAT = {
    1: ('gPitchPitCtrlWord1[0]', 4, 'Heartbeat1'),
    2: ('gPitchPitCtrlWord1[1]', 8, 'Heartbeat2'),
    3: ('gPitchPitCtrlWord1[2]', 9, 'Heartbeat3'),
}

CANOPEN_OK_CHANNEL = {
    1: 'gbPitCanOpenOk[0]',
    2: 'gbPitCanOpenOk[1]',
    3: 'gbPitCanOpenOk[2]',
}

# ---- 5. 给定值 / 反馈 ----
POS_SET_CHANNEL = {1: 'PitBladePosSetVal[0]',
                   2: 'PitBladePosSetVal[1]',
                   3: 'PitBladePosSetVal[2]'}
SPEED_SET_CHANNEL = {1: 'PitBladeSpeedSetVal[0]',
                     2: 'PitBladeSpeedSetVal[1]',
                     3: 'PitBladeSpeedSetVal[2]'}
ACC_SET_CHANNEL = {1: 'PitBladeAccSetVal[0]',
                   2: 'PitBladeAccSetVal[1]',
                   3: 'PitBladeAccSetVal[2]'}

# Pitch_StatWord 位定义（协议表12）
STATWORD_BITS = {
    0:  ('STANDBY',            '待机模式'),
    1:  ('NORMAL',             '正常模式'),
    2:  ('Reserved',           '预留'),
    3:  ('EMERGENCY_2',        '紧停模式2'),
    4:  ('MANUAL',             '手动模式'),
    5:  ('POWER_ON',           '上电状态'),
    6:  ('BattTest',           '后备电源测试模式'),
    7:  ('Heartbeat',          '心跳信号'),
    8:  ('OPC_MC_OpenedSL',    '接收到主控硬件安全链断开'),
    9:  ('OPC_FU_OpenedSL',    '变桨自身硬件安全链断开'),
    10: ('StandbyTimeout',     '待机模式超时故障'),
    11: ('BattTesting',        '后备电源测试中'),
    12: ('TyphoonBrakeDone',   '台风模式抱闸完成'),
    13: ('AntiVortexMode',     '抗涡激模式'),
    14: ('AntiVortexBrakeDone','抗涡激模式抱闸完成'),
    15: ('TyphoonMode',        '台风模式'),
}

# Pitch_StatWord 模式判定顺序（去掉上电，包含抗涡激/抗大风运行与抱闸）
STATWORD_MODE_BITS = (
    (3,  '紧停2'),
    (14, '抗涡激抱闸模式'),
    (13, '抗涡激运行模式'),
    (12, '抗大风抱闸模式'),
    (15, '抗大风运行模式'),
    (0,  '待机'),
    (1,  '正常'),
    (4,  '手动'),
    (6,  '后备电源测试'),
)

# PitchStatus1 位定义（协议表13）
STATUS1_BITS = {
    0:  ('STAT_Enpo',              '驱动器正常工作使能信号'),
    1:  ('STAT_LimitSwitch1',      '91度接近开关触发'),
    2:  ('STAT_LimitSwitch2',      '96度限位开关触发'),
    3:  ('STAT_DcLinkFuse',        '直流母线熔断器断开'),
    4:  ('BladeLockAbnormal',      '叶片电动锁异常'),
    5:  ('BattUnderVoltage',       '后备电源欠电压'),
    6:  ('BattOverVoltage',        '后备电源过电压'),
    7:  ('STAT_FuseCoolerHeater',  '冷却风扇或加热器断路器断开'),
    8:  ('BladeLockUnlockFail',    '叶片电动锁解锁失败'),
    9:  ('STAT_ChargError',        '充电器故障'),
    10: ('BladeLockDI',            '叶片电动锁锁定DI'),
    11: ('STAT_BattMainSwitch',    '后备电源主开关断开'),
    12: ('BladeUnlockDI',          '叶片电动锁解锁DI'),
    13: ('RotorOverspeedFault',    '检测到风轮超速故障'),
    14: ('SurgeArresterFault',     '避雷器故障(仅轴1)'),
    15: ('AntiVortexFineFeedback', '抗涡激微调模式反馈'),
}

# PitchStatus2 位定义（协议表15）
STATUS2_BITS = {
    0:  ('STAT_PositionReached',  '变桨到达目标位置'),
    1:  ('STAT_MotorStandStill',  '变桨电机待机状态'),
    2:  ('STAT_ErrorActiv',       '驱动器总故障'),
    3:  ('STAT_ControlActiv',     '驱动器已启动'),
    4:  ('STAT_ReadyToSwitchOn',  '驱动器已准备好运行'),
    5:  ('STAT_BatTestFault',     '后备电源衰减'),
    6:  ('AntiVortexTimeout',     '抗涡激模式超时故障'),
    7:  ('Reserved',              '预留'),
    8:  ('DriveInputAbnormal',    '驱动器进线异常'),
    9:  ('CapModuleOverVoltage',  '电容模块过压'),
    10: ('CapModuleOverTemp',     '电容模块过温'),
    11: ('HVRT',                  'HVRT高电压穿越故障'),
    12: ('Reserved',              '预留'),
    13: ('LimitSwitch1MisTrig',   '91度限位开关误触发故障'),
    14: ('LimitSwitch2MisTrig',   '96度限位开关误触发故障'),
    15: ('DriveBrakeFault',       '驱动器抱闸故障'),
}

# PitchStatus3 位定义（协议表17）
STATUS3_BITS = {
    0:  ('LubBearPump2LowLevel',  '轴承润滑泵2低液位(仅轴2)'),
    1:  ('LubBearPump2Plunger',   '轴承润滑泵2柱塞信号'),
    2:  ('IMUChipFault',          '加速度/陀螺仪IMU芯片故障'),
    3:  ('BleedResistorTempOpen', '泄放电阻温度检测断线'),
    4:  ('AutoFireRelease',       '自动消防喷放'),
    5:  ('LubBearPump1Plunger1',  '轴承润滑泵1柱塞信号1(仅轴2,A面,V5)'),
    6:  ('LubBearPump1Plunger3',  '轴承润滑泵1柱塞信号3(仅轴2,C面,V5)'),
    7:  ('BladeLockFineMode',     '叶片电动锁微调模式'),
    8:  ('LubP_24VOK',            '润滑24V电源报警(仅轴2)'),
    9:  ('LubGearLowLevel',       '齿轮润滑低液位(仅轴2)'),
    10: ('LubGearPlunger',        '齿轮润滑柱塞信号(仅轴2)'),
    11: ('LubBearPump1LowLevel',  '轴承润滑泵1低液位(仅轴2)'),
    12: ('LubBearPump1Plunger',   '轴承润滑泵1柱塞信号'),
    13: ('Manufacture_0',         'Manufacture bit0'),
    14: ('Manufacture_1',         'Manufacture bit1'),
    15: ('Manufacture_2',         'Manufacture bit2'),
}

# SwitchDeviceState 16位展开（协议文档未定义具体位含义，按 bit0~bit15 展开）
SWITCH_DEVICE_BITS = {
    b: ('Bit%d' % b, '开关状态 bit%d' % b)
    for b in range(16)
}

# 变桨控制字1（协议表5）—— 主控→变桨
CTRLWORD1_BITS = {
    0:  ('NormalOperation',       '变桨正常运行信号'),
    1:  ('Reserved',              '预留'),
    2:  ('EmergencyOperation2',   '紧急停机2'),
    3:  ('Reset',                 '复位信号'),
    4:  ('Heartbeat1',            '变桨1心跳信号'),
    5:  ('Reserved',              '预留'),
    6:  ('BackupTest',            '后备电源测试信号'),
    7:  ('Time_Calibration',      '零点对时'),
    8:  ('Heartbeat2',            '变桨2心跳信号'),
    9:  ('Heartbeat3',            '变桨3心跳信号'),
    10: ('VibSwitchFlag',         '主控振动开关标志位'),
    11: ('Reserved',              '预留'),
    12: ('Reserved',              '预留'),
    13: ('Reserved',              '预留'),
    14: ('Reserved',              '预留'),
    15: ('Reserved',              '预留'),
}

# 变桨控制字2（协议表6）
CTRLWORD2_BITS = {
    0:  ('LubPump_Con1',      '变桨齿轮润滑泵控制'),
    1:  ('LubPump_Con2',      '变桨轴承润滑1泵控制'),
    2:  ('Axis1Lock',         '变桨1锁定'),
    3:  ('Axis2Lock',         '变桨2锁定'),
    4:  ('Axis3Lock',         '变桨3锁定'),
    5:  ('Axis1Unlock',       '变桨1解锁'),
    6:  ('Axis2Unlock',       '变桨2解锁'),
    7:  ('Axis3Unlock',       '变桨3解锁'),
    8:  ('TyphoonModeCmd',    '台风模式命令'),
    9:  ('AntiVortexStart',   '抗涡激模式启动'),
    10: ('AntiVortexExit',    '抗涡激模式退出'),
    11: ('AntiVortexBrake',   '抗涡激模式抱闸'),
    12: ('AntiVortexFault',   '抗涡激模式故障'),
    13: ('LubPump_Con3',      '变桨轴承润滑2泵控制'),
    14: ('TyphoonModeBrake',  '台风模式抱闸'),
    15: ('BladeLockReset',    '叶片电动锁复位'),
}

# 变桨控制字3（协议表8）
CTRLWORD3_BITS = {
    0:  ('RemoteCal91',          '远程校准91°限位触发位置'),
    1:  ('BladeLockForceExit',   '叶片电动锁强制退出'),
    2:  ('LubGearPumpHeat',      '变桨润滑齿轮泵加热'),
    3:  ('LubBearPump1Heat',     '变桨润滑轴承泵1加热'),
    4:  ('LubBearPump2Heat',     '变桨润滑轴承泵2加热'),
    5:  ('HubHeater1',           '轮毂加热器1'),
    6:  ('HubHeater2',           '轮毂加热器2'),
    7:  ('BladeHeat230V',        '叶片加热230V电源控制'),
    8:  ('BladeLockManualFine',  '叶片电动锁手动微调'),
    9:  ('AntiVortexFineCmd',    '抗涡激微调模式命令'),
    10: ('AntiVortexShieldBatt', '抗涡屏蔽后备电源故障'),
    11: ('Reserved',             '预留'),
    12: ('Reserved',             '预留'),
    13: ('Reserved',             '预留'),
    14: ('Reserved',             '预留'),
    15: ('Reserved',             '预留'),
}

# 状态字/控制字 bit 位双向语义映射: sym -> (0→1置位描述, 1→0复位描述)
BIT_EDGE_LABELS = {
    # Pitch_StatWord
    'OPC_MC_OpenedSL':       ('接收到主控硬件安全链断开', '主控硬件安全链闭合(恢复)'),
    'OPC_FU_OpenedSL':       ('变桨自身硬件安全链断开',   '变桨自身硬件安全链闭合(恢复)'),
    'StandbyTimeout':        ('待机模式超时故障触发',     '待机模式超时故障解除'),
    'BattTesting':           ('开始后备电源测试',         '结束后备电源测试'),
    'TyphoonBrakeDone':      ('台风模式抱闸完成',         '台风模式抱闸释放'),
    'AntiVortexMode':        ('进入抗涡激模式',           '退出抗涡激模式'),
    'AntiVortexBrakeDone':   ('抗涡激模式抱闸完成',       '抗涡激模式抱闸释放'),
    'TyphoonMode':           ('进入台风模式',             '退出台风模式'),
    # PitchStatus1
    'STAT_Enpo':             ('驱动器使能开启',           '驱动器使能关闭'),
    'STAT_LimitSwitch1':     ('91度接近开关触发',         '91度接近开关脱离(恢复)'),
    'STAT_LimitSwitch2':     ('96度限位开关触发',         '96度限位开关脱离(恢复)'),
    'STAT_DcLinkFuse':       ('直流母线熔断器断开',       '直流母线熔断器闭合(恢复)'),
    'BladeLockAbnormal':     ('叶片电动锁异常触发',       '叶片电动锁异常解除'),
    'BattUnderVoltage':      ('后备电源欠电压发生',       '后备电源欠电压恢复'),
    'BattOverVoltage':       ('后备电源过电压发生',       '后备电源过电压恢复'),
    'STAT_FuseCoolerHeater': ('冷却风扇/加热器断路器断开', '冷却风扇/加热器断路器闭合(恢复)'),
    'BladeLockUnlockFail':   ('叶片电动锁解锁失败',       '叶片电动锁解锁失败解除'),
    'STAT_ChargError':       ('充电器故障发生',           '充电器故障解除'),
    'BladeLockDI':           ('叶片电动锁锁定DI有效',     '叶片电动锁锁定DI断开'),
    'STAT_BattMainSwitch':   ('后备电源主开关断开',       '后备电源主开关闭合(恢复)'),
    'BladeUnlockDI':         ('叶片电动锁解锁DI有效',     '叶片电动锁解锁DI断开'),
    'RotorOverspeedFault':   ('风轮超速故障触发',         '风轮超速故障解除'),
    'SurgeArresterFault':    ('避雷器故障触发(仅轴1)',     '避雷器故障解除(仅轴1)'),
    'AntiVortexFineFeedback':('抗涡激微调模式反馈置位',   '抗涡激微调模式反馈复位'),
    # PitchStatus2
    'STAT_PositionReached':  ('变桨到达目标位置',         '变桨离开目标位置'),
    'STAT_MotorStandStill':  ('变桨电机进入待机',         '变桨电机退出待机'),
    'STAT_ErrorActiv':       ('驱动器总故障触发',         '驱动器总故障解除'),
    'STAT_ControlActiv':     ('驱动器启动',               '驱动器停止'),
    'STAT_ReadyToSwitchOn':  ('驱动器运行就绪',           '驱动器退出就绪'),
    'STAT_BatTestFault':     ('后备电源衰减故障触发',     '后备电源衰减故障解除'),
    'AntiVortexTimeout':     ('抗涡激模式超时故障触发',   '抗涡激模式超时故障解除'),
    'DriveInputAbnormal':    ('驱动器进线异常发生',       '驱动器进线异常恢复'),
    'CapModuleOverVoltage':  ('电容模块过压触发',         '电容模块过压恢复'),
    'CapModuleOverTemp':     ('电容模块过温触发',         '电容模块过温恢复'),
    'HVRT':                  ('HVRT高电压穿越故障触发',   'HVRT高电压穿越故障解除'),
    'LimitSwitch1MisTrig':   ('91度限位开关误触发故障',   '91度限位开关误触发解除'),
    'LimitSwitch2MisTrig':   ('96度限位开关误触发故障',   '96度限位开关误触发解除'),
    'DriveBrakeFault':       ('驱动器抱闸故障触发',       '驱动器抱闸故障解除'),
    # PitchStatus3
    'LubBearPump2LowLevel':  ('轴承润滑泵2低液位触发(仅轴2)', '轴承润滑泵2低液位恢复(仅轴2)'),
    'LubBearPump2Plunger':   ('轴承润滑泵2柱塞信号有效',     '轴承润滑泵2柱塞信号复位'),
    'IMUChipFault':          ('IMU芯片故障触发',             'IMU芯片故障解除'),
    'BleedResistorTempOpen': ('泄放电阻温度检测断线',       '泄放电阻温度检测恢复'),
    'AutoFireRelease':       ('自动消防喷放触发',           '自动消防喷放复位'),
    'LubBearPump1Plunger1':  ('轴承润滑泵1柱塞信号1有效(仅轴2,A面,V5)', '轴承润滑泵1柱塞信号1复位(仅轴2,A面,V5)'),
    'LubBearPump1Plunger3':  ('轴承润滑泵1柱塞信号3有效(仅轴2,C面,V5)', '轴承润滑泵1柱塞信号3复位(仅轴2,C面,V5)'),
    'BladeLockFineMode':     ('进入叶片电动锁微调模式',     '退出叶片电动锁微调模式'),
    'LubP_24VOK':            ('润滑24V电源报警触发(仅轴2)',  '润滑24V电源报警恢复(仅轴2)'),
    'LubGearLowLevel':       ('齿轮润滑低液位触发(仅轴2)',   '齿轮润滑低液位恢复(仅轴2)'),
    'LubGearPlunger':        ('齿轮润滑柱塞信号有效(仅轴2)', '齿轮润滑柱塞信号复位(仅轴2)'),
    'LubBearPump1LowLevel':  ('轴承润滑泵1低液位触发(仅轴2)', '轴承润滑泵1低液位恢复(仅轴2)'),
    'LubBearPump1Plunger':   ('轴承润滑泵1柱塞信号有效',     '轴承润滑泵1柱塞信号复位'),
    # CtrlWord1
    'NormalOperation':       ('下发「正常运行」指令',       '撤消「正常运行」指令'),
    'EmergencyOperation2':   ('下发「紧急停机2」指令',      '撤消「紧急停机2」指令'),
    'Reset':                 ('下发「复位」指令',           '撤消「复位」指令'),
    'BackupTest':            ('下发「后备电源测试」指令',   '撤消「后备电源测试」指令'),
    'Time_Calibration':      ('下发「零点对时」指令',       '撤消「零点对时」指令'),
    'VibSwitchFlag':         ('主控振动开关标志置位',       '主控振动开关标志复位'),
    # CtrlWord2
    'LubPump_Con1':          ('开启「变桨齿轮润滑泵」',     '停止「变桨齿轮润滑泵」'),
    'LubPump_Con2':          ('开启「变桨轴承润滑1泵」',    '停止「变桨轴承润滑1泵」'),
    'Axis1Lock':             ('下发「变桨1锁定」指令',      '撤消「变桨1锁定」指令'),
    'Axis2Lock':             ('下发「变桨2锁定」指令',      '撤消「变桨2锁定」指令'),
    'Axis3Lock':             ('下发「变桨3锁定」指令',      '撤消「变桨3锁定」指令'),
    'Axis1Unlock':           ('下发「变桨1解锁」指令',      '撤消「变桨1解锁」指令'),
    'Axis2Unlock':           ('下发「变桨2解锁」指令',      '撤消「变桨2解锁」指令'),
    'Axis3Unlock':           ('下发「变桨3解锁」指令',      '撤消「变桨3解锁」指令'),
    'TyphoonModeCmd':        ('下发「台风模式」指令',       '撤消「台风模式」指令'),
    'AntiVortexStart':       ('下发「抗涡激启动」指令',     '撤消「抗涡激启动」指令'),
    'AntiVortexExit':        ('下发「抗涡激退出」指令',     '撤消「抗涡激退出」指令'),
    'AntiVortexBrake':       ('下发「抗涡激抱闸」指令',     '撤消「抗涡激抱闸」指令'),
    'AntiVortexFault':       ('抗涡激模式故障置位',         '抗涡激模式故障清除'),
    'LubPump_Con3':          ('开启「变桨轴承润滑2泵」',    '停止「变桨轴承润滑2泵」'),
    'TyphoonModeBrake':      ('下发「台风模式抱闸」指令',   '撤消「台风模式抱闸」指令'),
    'BladeLockReset':        ('下发「叶片电动锁复位」指令', '撤消「叶片电动锁复位」指令'),
    # CtrlWord3
    'RemoteCal91':           ('下发「远程校准91°限位」指令', '撤消「远程校准91°限位」指令'),
    'BladeLockForceExit':    ('下发「叶片电动锁强制退出」指令', '撤消「叶片电动锁强制退出」指令'),
    'LubGearPumpHeat':       ('开启「润滑齿轮泵加热」',     '关闭「润滑齿轮泵加热」'),
    'LubBearPump1Heat':      ('开启「润滑轴承泵1加热」',    '关闭「润滑轴承泵1加热」'),
    'LubBearPump2Heat':      ('开启「润滑轴承泵2加热」',    '关闭「润滑轴承泵2加热」'),
    'HubHeater1':            ('开启「轮毂加热器1」',        '关闭「轮毂加热器1」'),
    'HubHeater2':            ('开启「轮毂加热器2」',        '关闭「轮毂加热器2」'),
    'BladeHeat230V':         ('开启「叶片加热230V电源」',   '关闭「叶片加热230V电源」'),
    'BladeLockManualFine':   ('下发「叶片电动锁手动微调」指令', '撤消「叶片电动锁手动微调」指令'),
    'AntiVortexFineCmd':     ('下发「抗涡激微调模式」指令', '撤消「抗涡激微调模式」指令'),
    'AntiVortexShieldBatt':  ('开启「抗涡屏蔽后备电源故障」', '关闭「抗涡屏蔽后备电源故障」'),
}


def describe_bit_transition(sym, bdesc, old_val, new_val, bit_idx=None,
                            duration=None, dur_from_start=False):
    """生成状态/控制字 bit 跳变的双向中文描述（含可选持续时长）"""
    pair = BIT_EDGE_LABELS.get(sym)
    if pair:
        txt = pair[0] if new_val else pair[1]
    else:
        lbl = ('bit%d(%s)' % (bit_idx, bdesc)) if (sym == 'Reserved' and bit_idx is not None) else bdesc
        txt = '%s %s' % (lbl, '置位' if new_val else '复位')
    if not new_val and duration is not None and duration >= 0:
        prefix = '自记录起始持续' if dur_from_start else '持续'
        txt += ' (%s %.2fs)' % (prefix, duration)
    return txt

# ============================================================
# 各供应商驱动器故障字解析表已独立拆分为 vendor_faults.py，此处重导出保持兼容
# ============================================================
from vendor_faults import (  # noqa: E402, F401
    PFU_FRAME_TYPE,
    PFU_FRAME_LABEL,
    PFU_L_BITS,
    PFU_H_BITS,
    PFU_ALL,
    PFU_VALID_BITS,
    SSB_L_BITS,
    SSB_H_BITS,
    SSB_ALL,
    SSB_VALID_BITS,
    SUNGROW_L_BITS,
    SUNGROW_ALL,
    SUNGROW_VALID_BITS,
    VENDOR_FAULT_SPECS,
    decode_pfu32,
    decode_pfu_series,
    pfu_summary,
)


def combine_lh(l_val, h_val):
    """把 buffer 的 _L / _H 两个 16 位通道组合成 32 位"""
    l = int(l_val) & 0xFFFF
    h = int(h_val) & 0xFFFF
    return (h << 16) | l


def decode_word_bits(word, bit_table):
    """
    解码 16 位字。
    返回 [(bit, sym, desc, value), ...]
    """
    word = int(word) & 0xFFFF
    out = []
    for bit, (sym, desc) in bit_table.items():
        if sym == 'Reserved':
            continue
        out.append((bit, sym, desc, 1 if (word >> bit) & 1 else 0))
    return out


def word_active_bits(word, bit_table):
    """返回置位的位 [(bit, sym, desc)]"""
    return [(b, s, d) for b, s, d, v in decode_word_bits(word, bit_table) if v]


def manufacture_code(val):
    """PitchStatus3 bit13-15 制造商编码"""
    m = (int(val) >> 13) & 0x7
    return ENUM_TABLES.get('STATUS3_MANUFACTURE', MANUFACTURE_ENUM).get(m, '未知(%d)' % m)


# ============================================================
# 归类汇总：给 GUI 用的"变桨信号清单"
# ============================================================
# 每一项: (group, sub, 中文名, 单位, 来源, 轴)
#   group: analog/state/fault/temp/imu/ctrl/setpoint
#   来源: parsed（主控已解析）/ proto（协议解码）/ derived（组合派生）

def load_mapping_config(name_or_path=None):
    """
    从 resources/mappings/<name>.json 加载映射配置。
    name_or_path 可为配置名（如 'X3'）、文件路径或已解析的 dict；
    为 None 时使用默认配置（paths.DEFAULT_MAPPING_NAME，即 'X3'）。
    """
    if isinstance(name_or_path, dict):
        return name_or_path
    cfg_path = paths.find_mapping_config(name_or_path)
    if not cfg_path:
        raise FileNotFoundError(
            '找不到映射配置文件: %r（可用配置: %s）'
            % (name_or_path or paths.DEFAULT_MAPPING_NAME,
               ', '.join(paths.list_mapping_configs()) or '无'))
    with open(cfg_path, 'r', encoding='utf-8') as f:
        return json.load(f)


def build_catalog(names, mapping_config=None):
    """
    根据映射配置文件与实际存在的通道名，构建变桨信号清单。
    names: buffer 通道名列表
    mapping_config: 配置名（如 'X3'）、配置文件路径或 dict，默认为 X3
    返回 list of dict
    """
    cfg = load_mapping_config(mapping_config)
    nameset = set(names)
    cat = []

    def exists(n):
        return n in nameset

    axis_signals = cfg.get('axis_signals', [])
    fault_words = cfg.get('fault_word_channels', {})
    global_signals = cfg.get('global_signals', [])
    other_signals = cfg.get('其他', cfg.get('other', []))

    for axis in (1, 2, 3):
        ai = axis - 1   # 0-based
        axis_suffix = '' if axis == 1 else str(axis)

        # ---------- 分轴信号（协议信号 + 非协议信号，同一列表）----------
        for spec in axis_signals:
            tmpl = spec.get('key_template') or ''
            if not tmpl:
                continue
            key = tmpl.format(axis=axis, ai=ai, axis_suffix=axis_suffix)
            if not exists(key):
                continue
            item = dict(
                axis=axis,
                key=key,
                label=spec.get('label', ''),
                unit=spec.get('unit', ''),
                group=spec.get('group', 'other'),
                source=spec.get('source', 'parsed'),
                in_protocol=bool(spec.get('in_protocol', True)),
            )
            if 'scale' in spec:
                item['scale'] = spec['scale']
            if 'hf_scale' in spec:
                item['hf_scale'] = spec['hf_scale']
            if spec.get('note'):
                item['note'] = spec['note']
            if spec.get('bit_table'):
                item['bit_table'] = spec['bit_table']
            if spec.get('enum'):
                item['enum'] = spec['enum']
            cat.append(item)

        # ---------- 故障字（_L/_H 组合或直接 32 位 gDriverErrorWord）----------
        fw = fault_words.get(str(axis)) or fault_words.get(axis)
        if fw:
            lch = fw.get('l')
            hch = fw.get('h')
            fch = (fw.get('full_key') or fw.get('w32')
                   or ('gDriverErrorWord%d' % axis))
            if (lch and hch and exists(lch) and exists(hch)) or exists(fch):
                cat.append(dict(axis=axis, key='PFU32_%d' % axis,
                                label='驱动器故障字(2.5代,组合)',
                                unit='', group='fault', source='derived',
                                l=lch, h=hch, full_key=fch))

    # ---------- 主控信号（axis=0，协议 + 非协议同一列表）----------
    for spec in global_signals:
        key = spec.get('key') or ''
        if not key or not exists(key):
            continue
        item = dict(
            axis=spec.get('axis', 0),
            key=key,
            label=spec.get('label', ''),
            unit=spec.get('unit', ''),
            group=spec.get('group', 'other'),
            source=spec.get('source', 'parsed'),
            in_protocol=bool(spec.get('in_protocol', True)),
        )
        if spec.get('bit_table'):
            item['bit_table'] = spec['bit_table']
        if spec.get('note'):
            item['note'] = spec['note']
        cat.append(item)

    # ---------- 旧格式「其他」：仅为兼容旧配置文件保留 ----------
    # 新格式已把分轴项并入 axis_signals、主控项并入 global_signals，
    # 统一用 in_protocol 区分协议 / 非协议，此分支不再产生新数据。
    for spec in other_signals:
        ax_spec = spec.get('axis', 0)
        if ax_spec == 'per_axis':
            tmpl = spec.get('key_template') or ''
            if not tmpl:
                continue
            for axis in (1, 2, 3):
                ai = axis - 1
                key = tmpl.format(axis=axis, ai=ai, axis_suffix='' if axis == 1 else str(axis))
                if not exists(key):
                    continue
                item = dict(
                    axis=axis,
                    key=key,
                    label=spec.get('label', ''),
                    unit=spec.get('unit', ''),
                    group=spec.get('group', 'other'),
                    source=spec.get('source', 'parsed'),
                    in_protocol=False,
                )
                if spec.get('note'):
                    item['note'] = spec['note']
                cat.append(item)
        else:
            key = spec.get('key') or ''
            if not key or not exists(key):
                continue
            item = dict(
                axis=ax_spec,
                key=key,
                label=spec.get('label', ''),
                unit=spec.get('unit', ''),
                group=spec.get('group', 'other'),
                source=spec.get('source', 'parsed'),
                in_protocol=False,
            )
            if spec.get('note'):
                item['note'] = spec['note']
            cat.append(item)

    return cat


BIT_TABLES = {
    'STATWORD_BITS':      STATWORD_BITS,
    'STATUS1_BITS':       STATUS1_BITS,
    'STATUS2_BITS':       STATUS2_BITS,
    'STATUS3_BITS':       STATUS3_BITS,
    'SWITCH_DEVICE_BITS': SWITCH_DEVICE_BITS,
    'CTRLWORD1_BITS':     CTRLWORD1_BITS,
    'CTRLWORD2_BITS': CTRLWORD2_BITS,
    'CTRLWORD3_BITS': CTRLWORD3_BITS,
}

# PitchStatus3 bit13-15 制造商编码枚举
MANUFACTURE_ENUM = {
    0: '电力电子',
    1: '阳光电源',
    2: 'SSB',
    3: '国能信控',
    4: '电气风电',
    5: '未定义',
    6: '未定义',
    7: '未定义',
}

# 枚举表注册表（支持 bit_tables_io 持久化覆盖）
ENUM_TABLES = {
    'STATUS3_MANUFACTURE': MANUFACTURE_ENUM,
}

GROUP_LABEL = {
    'analog':   '模拟量(主控已解析)',
    'setpoint': '给定值',
    'temp':     '温度',
    'imu':      'IMU',
    'state':    '状态',
    'fault':    '驱动器故障',
    'ctrl':     '控制字',
    'device':   '设备信息',
    'other':    '其他(非协议)',
}

# 内置默认分组（有序）。配置文件里的 "groups" 优先，用于支持在 /config 中
# 自定义分组的增删改名与排序；配置未定义时回落到这里。
DEFAULT_GROUPS = [
    {'id': 'ctrl',     'label': '控制字',            'scope': 'axis'},
    {'id': 'setpoint', 'label': '给定值',            'scope': 'axis'},
    {'id': 'analog',   'label': '模拟量(主控已解析)', 'scope': 'axis'},
    {'id': 'temp',     'label': '温度',              'scope': 'axis'},
    {'id': 'imu',      'label': 'IMU',               'scope': 'axis'},
    {'id': 'state',    'label': '状态',              'scope': 'axis'},
    {'id': 'fault',    'label': '驱动器故障',         'scope': 'axis'},
    {'id': 'device',   'label': '设备信息',           'scope': 'axis'},
    {'id': 'other',    'label': '其他(非协议)',       'scope': 'both'},
]


# 分组作用域：axis=只用于分轴信号；global=只用于主控信号；both=两边都能选
GROUP_SCOPES = ('axis', 'global', 'both')


def _norm_scope(v, default='axis'):
    v = str(v or '').strip().lower()
    return v if v in GROUP_SCOPES else default


def group_list(cfg=None, scope=None):
    """返回有序分组定义 [{'id','label','scope'}]。

    cfg 可为配置 dict / 配置名 / 路径 / None（None 时读当前生效的配置）。
    配置里有非空 "groups" 列表则以其为准（顺序即显示顺序）；
    否则回落到内置 DEFAULT_GROUPS。配置里删掉的内置分组不会自动补回。
    scope 为 'axis' / 'global' 时只返回该作用域可用的分组（含 both）。
    """
    if cfg is None or isinstance(cfg, (str, os.PathLike)):
        try:
            cfg = load_mapping_config(cfg)
        except Exception:
            cfg = None
    raw = (cfg or {}).get('groups') if isinstance(cfg, dict) else None
    out = []
    if isinstance(raw, list):
        seen = set()
        for it in raw:
            if not isinstance(it, dict):
                continue
            gid = str(it.get('id') or '').strip()
            if not gid or gid in seen:
                continue
            seen.add(gid)
            label = str(it.get('label') or '').strip()
            out.append({
                'id': gid,
                'label': label or GROUP_LABEL.get(gid, gid),
                'scope': _norm_scope(it.get('scope')),
            })
    if not out:
        out = [dict(g) for g in DEFAULT_GROUPS]
    if scope in ('axis', 'global'):
        out = [g for g in out if g['scope'] in (scope, 'both')]
    return out


def group_ids(cfg=None, scope=None):
    """有序分组 id 列表（可按作用域过滤）"""
    return [g['id'] for g in group_list(cfg, scope)]


def group_labels(cfg=None):
    """分组 id -> 显示名"""
    return {g['id']: g['label'] for g in group_list(cfg)}


SOURCE_LABEL = {
    'parsed':  '主控已解析',
    'proto':   '协议二次解码',
    'derived': '组合派生',
}
