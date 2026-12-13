# SEPE_DriverG2 CANopen EDS 对象字典解析

- **源文件**: `SEPE_DriverG2_2026-0509 Add Rsv1-3.eds`
- **对象总数**: 222（Mandatory: 3，Optional: 94，Manufacturer: 125）

## 1. 文件与设备信息

### FileInfo
| 字段 | 值 |
|---|---|
| CreatedBy | CHY |
| ModifiedBy | WuYM |
| Description | SHE_SERVO |
| CreationTime | 10:30AM |
| CreationDate | 05-09-2026 |
| ModificationTime | 10:30AM |
| ModificationDate | 05-09-2026 |
| FileName | SEPE_DriverG2_2026-0509 Add Rsv1-3.eds |
| FileVersion | 2 |
| FileRevision | 3 |
| EDSVersion | 5.0 |

### DeviceInfo
| 字段 | 值 |
|---|---|
| VendorName | SHE_ST |
| VendorNumber | 123456 |
| ProductName | Pitch_20E |
| ProductNumber | 1 |
| RevisionNumber | 3 |
| SimpleBootUpMaster | 0 |
| SimpleBootUpSlave | 1 |
| Granularity | 8 |
| DynamicChannelsSupported | 0 |
| CompactPDO | 0 |
| GroupMessaging | 0 |
| NrOfRXPDO | 4 |
| NrOfTXPDO | 5 |
| LSS_Supported | 1 |
| 支持波特率 | 10kbps, 20kbps, 50kbps, 125kbps, 250kbps, 500kbps, 800kbps, 1000kbps |

## 2. 默认 PDO 映射汇总

### RPDO1 (`0x1400` / `0x1600`)
- COB-ID 默认值: `$NODEID+0x200` | 传输类型: `1` | 映射数量: 4

| 槽位 | 目标索引 | 子索引 | 位长(bit) | 参数名 | 数据类型 |
|---|---|---|---|---|---|
| 1 | `0x6100` | `0x00` | 16 | MC_Target_Position | INTEGER16 |
| 2 | `0x6101` | `0x00` | 16 | RefSpeed | INTEGER16 |
| 3 | `0x6103` | `0x00` | 16 | RefAcc | INTEGER16 |
| 4 | `0x6104` | `0x00` | 16 | RefEncValue | INTEGER16 |

### RPDO2 (`0x1401` / `0x1601`)
- COB-ID 默认值: `$NODEID+0x300` | 传输类型: `0` | 映射数量: 4

| 槽位 | 目标索引 | 子索引 | 位长(bit) | 参数名 | 数据类型 |
|---|---|---|---|---|---|
| 1 | `0x6105` | `0x00` | 16 | Year_Calibration | INTEGER16 |
| 2 | `0x6106` | `0x00` | 16 | Month_Calibration | INTEGER16 |
| 3 | `0x6107` | `0x00` | 16 | Day_Calibration | INTEGER16 |
| 4 | `0x6407` | `0x00` | 16 | Reserve | INTEGER16 |

### RPDO3 (`0x1402` / `0x1602`)
- COB-ID 默认值: `$NODEID+0x400` | 传输类型: `0` | 映射数量: 4

| 槽位 | 目标索引 | 子索引 | 位长(bit) | 参数名 | 数据类型 |
|---|---|---|---|---|---|
| 1 | `0x6108` | `0x00` | 16 | PitContWord1 | UNSIGNED16 |
| 2 | `0x6109` | `0x00` | 16 | PitContWord2 | UNSIGNED16 |
| 3 | `0x6119` | `0x00` | 16 | PitPos_Another1 | INTEGER16 |
| 4 | `0x611A` | `0x00` | 16 | PitPos_Another2 | INTEGER16 |

### RPDO4 (`0x1403` / `0x1603`)
- COB-ID 默认值: `$NODEID+0x500` | 传输类型: `0` | 映射数量: 4

| 槽位 | 目标索引 | 子索引 | 位长(bit) | 参数名 | 数据类型 |
|---|---|---|---|---|---|
| 1 | `0x6403` | `0x00` | 16 | PitContWord3 | UNSIGNED16 |
| 2 | `0x6404` | `0x00` | 16 | ReserveWord1 | INTEGER16 |
| 3 | `0x6405` | `0x00` | 16 | ReserveWord2 | INTEGER16 |
| 4 | `0x6406` | `0x00` | 16 | ReserveWord3 | INTEGER16 |

### TPDO1 (`0x1800` / `0x1A00`)
- COB-ID 默认值: `$NODEID+0x180` | 传输类型: `1` | 映射数量: 4

| 槽位 | 目标索引 | 子索引 | 位长(bit) | 参数名 | 数据类型 |
|---|---|---|---|---|---|
| 1 | `0x610A` | `0x00` | 16 | ActPosition | INTEGER16 |
| 2 | `0x610B` | `0x00` | 16 | PitchVersion | INTEGER16 |
| 3 | `0x610C` | `0x00` | 16 | ActSpeed | INTEGER16 |
| 4 | `0x610D` | `0x00` | 16 | ActCurrent | INTEGER16 |

### TPDO2 (`0x1801` / `0x1A01`)
- COB-ID 默认值: `$NODEID+0x280` | 传输类型: `1` | 映射数量: 4

| 槽位 | 目标索引 | 子索引 | 位长(bit) | 参数名 | 数据类型 |
|---|---|---|---|---|---|
| 1 | `0x610E` | `0x00` | 16 | BattVolt | INTEGER16 |
| 2 | `0x610F` | `0x00` | 16 | Temp | INTEGER16 |
| 3 | `0x6110` | `0x00` | 16 | Pitch_StatWord | UNSIGNED16 |
| 4 | `0x6111` | `0x00` | 16 | PitchStatus1 | UNSIGNED16 |

### TPDO3 (`0x1802` / `0x1A02`)
- COB-ID 默认值: `$NODEID+0x380` | 传输类型: `1` | 映射数量: 3

| 槽位 | 目标索引 | 子索引 | 位长(bit) | 参数名 | 数据类型 |
|---|---|---|---|---|---|
| 1 | `0x6112` | `0x00` | 16 | PitchStatus2 | UNSIGNED16 |
| 2 | `0x6113` | `0x00` | 32 | P_FU1_Error | UNSIGNED32 |
| 3 | `0x611B` | `0x00` | 16 | BBM_Current | INTEGER16 |

### TPDO4 (`0x1803` / `0x1A03`)
- COB-ID 默认值: `$NODEID+0x480` | 传输类型: `1` | 映射数量: 4

| 槽位 | 目标索引 | 子索引 | 位长(bit) | 参数名 | 数据类型 |
|---|---|---|---|---|---|
| 1 | `0x6115` | `0x00` | 16 | PitchStatus3 | UNSIGNED16 |
| 2 | `0x6116` | `0x00` | 16 | DCBus | UNSIGNED16 |
| 3 | `0x6117` | `0x00` | 16 | SwitchDeviceState | UNSIGNED16 |
| 4 | `0x6118` | `0x00` | 16 | BattCap | UNSIGNED16 |

### TPDO5 (`0x1804` / `0x1A04`)
- COB-ID 默认值: `$NODEID+0x490` | 传输类型: `1` | 映射数量: 4

| 槽位 | 目标索引 | 子索引 | 位长(bit) | 参数名 | 数据类型 |
|---|---|---|---|---|---|
| 1 | `0x611C` | `0x00` | 16 | AccelerationXandY_IMU | INTEGER16 |
| 2 | `0x611D` | `0x00` | 16 | AccelerationZ_IMU | INTEGER16 |
| 3 | `0x611E` | `0x00` | 16 | XandZ_angularVelocity_Gyro | INTEGER16 |
| 4 | `0x611F` | `0x00` | 16 | Y_angularVelocity_Gyro | INTEGER16 |

## 3. 完整对象字典

### Mandatory Objects (强制对象) (3)

| 索引 | 子索引 | 参数名称 | 对象类型 | 数据类型 | 访问权限 | 默认值 | PDO映射 | 范围 |
|---|---|---|---|---|---|---|---|---|
| `0x1000` | - | Device Type | VAR | UNSIGNED32 | ro | `0x20192` | 否 |  |
| `0x1001` | - | Error Register | VAR | UNSIGNED8 | ro | `0` | 是 |  |
| `0x1018` | - | Identity | RECORD |  |  | `` |  |  |
| `0x1018` | `0x00` | Number of Entries | VAR | UNSIGNED8 | ro | `4` | 否 |  |
| `0x1018` | `0x01` | Vendor ID | VAR | UNSIGNED32 | ro | `123456` | 否 |  |
| `0x1018` | `0x02` | Product Code | VAR | UNSIGNED32 | ro | `1` | 否 |  |
| `0x1018` | `0x03` | Revision Number | VAR | UNSIGNED32 | ro | `3` | 否 |  |
| `0x1018` | `0x04` | Serial Number | VAR | UNSIGNED32 | ro | `789` | 否 |  |

### Optional Objects (可选对象) (94)

| 索引 | 子索引 | 参数名称 | 对象类型 | 数据类型 | 访问权限 | 默认值 | PDO映射 | 范围 |
|---|---|---|---|---|---|---|---|---|
| `0x1005` | - | SYNC COB ID | VAR | UNSIGNED32 | rw | `0x00000080` | 否 |  |
| `0x1006` | - | Communication Cycle Period | VAR | UNSIGNED32 | rw | `0` | 否 |  |
| `0x1008` | - | Manufacturer Device Name | VAR | VISIBLE_STRING | const | `Pitch_20E` | 否 |  |
| `0x100C` | - | Guard Time | VAR | UNSIGNED16 | rw | `0` | 否 | 0~10000 |
| `0x100D` | - | Life Time Factor | VAR | UNSIGNED8 | rw | `0` | 否 | 0~10 |
| `0x1010` | - | Store parameters | ARRAY |  |  | `` |  |  |
| `0x1010` | `0x00` | Number of Entries | VAR | UNSIGNED8 | ro | `4` | 否 |  |
| `0x1010` | `0x01` | Save All Parameters | VAR | UNSIGNED32 | rw | `0` | 否 |  |
| `0x1010` | `0x02` | Save Communication Parameters | VAR | UNSIGNED32 | rw | `0` | 否 |  |
| `0x1010` | `0x03` | Save Application Parameters | VAR | UNSIGNED32 | rw | `0` | 否 |  |
| `0x1010` | `0x04` | Save Manufacturer Parameters 1 | VAR | UNSIGNED32 | rw | `0` | 否 |  |
| `0x1014` | - | Emergency COB ID | VAR | UNSIGNED32 | rw | `$NODEID+0x80` | 否 |  |
| `0x1016` | - | Consumer Heartbeat Time | ARRAY |  |  | `` |  |  |
| `0x1016` | `0x00` | largest supported Subindex | VAR | UNSIGNED8 | ro | `1` | 否 |  |
| `0x1016` | `0x01` | Consumer Heartbeat Time | VAR | UNSIGNED32 | rw | `0x00` | 否 |  |
| `0x1017` | - | Producer Heartbeat Time | VAR | UNSIGNED16 | rw | `0` | 否 |  |
| `0x1200` | - | Server SDO Parameter | RECORD |  |  | `` |  |  |
| `0x1200` | `0x00` | Number of Entries | VAR | UNSIGNED8 | ro | `2` | 否 |  |
| `0x1200` | `0x01` | COB ID Client to Server (Receive SDO) | VAR | UNSIGNED32 | ro | `$NODEID+0x600` | 否 |  |
| `0x1200` | `0x02` | COB ID Server to Client (Transmit SDO) | VAR | UNSIGNED32 | ro | `$NODEID+0x580` | 否 |  |
| `0x1400` | - | Receive PDO 1 Parameter | RECORD |  |  | `` |  |  |
| `0x1400` | `0x00` | Highest SubIndex Supported | VAR | UNSIGNED8 | ro | `5` | 否 |  |
| `0x1400` | `0x01` | COB ID used by PDO | VAR | UNSIGNED32 | rw | `$NODEID+0x200` | 否 |  |
| `0x1400` | `0x02` | Transmission Type | VAR | UNSIGNED8 | rw | `1` | 否 |  |
| `0x1400` | `0x03` | Inhibit Time | VAR | UNSIGNED16 | rw | `0` | 否 |  |
| `0x1400` | `0x05` | Event Timer | VAR | UNSIGNED16 | rw | `0` | 否 |  |
| `0x1401` | - | Receive PDO 2 Parameter | RECORD |  |  | `` |  |  |
| `0x1401` | `0x00` | Highest SubIndex Supported | VAR | UNSIGNED8 | ro | `5` | 否 |  |
| `0x1401` | `0x01` | COB ID used by PDO | VAR | UNSIGNED32 | rw | `$NODEID+0x300` | 否 |  |
| `0x1401` | `0x02` | Transmission Type | VAR | UNSIGNED8 | rw | `0` | 否 |  |
| `0x1401` | `0x03` | Inhibit Time | VAR | UNSIGNED16 | rw | `0` | 否 |  |
| `0x1401` | `0x05` | Event Timer | VAR | UNSIGNED16 | rw | `0` | 否 |  |
| `0x1402` | - | Receive PDO 3 Parameter | RECORD |  |  | `` |  |  |
| `0x1402` | `0x00` | Highest SubIndex Supported | VAR | UNSIGNED8 | ro | `5` | 否 |  |
| `0x1402` | `0x01` | COB ID used by PDO | VAR | UNSIGNED32 | rw | `$NODEID+0x400` | 否 |  |
| `0x1402` | `0x02` | Transmission Type | VAR | UNSIGNED8 | rw | `0` | 否 |  |
| `0x1402` | `0x03` | Inhibit Time | VAR | UNSIGNED16 | rw | `0` | 否 |  |
| `0x1402` | `0x05` | Event Timer | VAR | UNSIGNED16 | rw | `0` | 否 |  |
| `0x1403` | - | Receive PDO 4 Parameter | RECORD |  |  | `` |  |  |
| `0x1403` | `0x00` | Highest SubIndex Supported | VAR | UNSIGNED8 | ro | `5` | 否 |  |
| `0x1403` | `0x01` | COB ID used by PDO | VAR | UNSIGNED32 | rw | `$NODEID+0x500` | 否 |  |
| `0x1403` | `0x02` | Transmission Type | VAR | UNSIGNED8 | rw | `0` | 否 |  |
| `0x1403` | `0x03` | Inhibit Time | VAR | UNSIGNED16 | rw | `0` | 否 |  |
| `0x1403` | `0x05` | Event Timer | VAR | UNSIGNED16 | rw | `0` | 否 |  |
| `0x1600` | - | Receive PDO 1 Mapping | RECORD |  |  | `` |  |  |
| `0x1600` | `0x00` | Number of Entries | VAR | UNSIGNED8 | rw | `4` | 否 | ~8 |
| `0x1600` | `0x01` | PDO 1 Mapping for an application object 1 | VAR | UNSIGNED32 | rw | `0x61000010` | 否 |  |
| `0x1600` | `0x02` | PDO 1 Mapping for an application object 2 | VAR | UNSIGNED32 | rw | `0x61010010` | 否 |  |
| `0x1600` | `0x03` | PDO 1 Mapping for an application object 3 | VAR | UNSIGNED32 | rw | `0x61030010` | 否 |  |
| `0x1600` | `0x04` | PDO 1 Mapping for an application object 4 | VAR | UNSIGNED32 | rw | `0x61040010` | 否 |  |
| `0x1601` | - | Receive PDO 2 Mapping | RECORD |  |  | `` |  |  |
| `0x1601` | `0x00` | Number of Entries | VAR | UNSIGNED8 | rw | `4` | 否 | ~8 |
| `0x1601` | `0x01` | PDO 2 Mapping for an application object 1 | VAR | UNSIGNED32 | rw | `0x61050010` | 否 |  |
| `0x1601` | `0x02` | PDO 2 Mapping for an application object 2 | VAR | UNSIGNED32 | rw | `0x61060010` | 否 |  |
| `0x1601` | `0x03` | PDO 2 Mapping for an application object 3 | VAR | UNSIGNED32 | rw | `0x61070010` | 否 |  |
| `0x1601` | `0x04` | PDO 2 Mapping for an application object 4 | VAR | UNSIGNED32 | rw | `0x64070010` | 否 |  |
| `0x1602` | - | Receive PDO 3 Mapping | RECORD |  |  | `` |  |  |
| `0x1602` | `0x00` | Number of Entries | VAR | UNSIGNED8 | rw | `4` | 否 | ~8 |
| `0x1602` | `0x01` | PDO 3 Mapping for an application object 1 | VAR | UNSIGNED32 | rw | `0x61080010` | 否 |  |
| `0x1602` | `0x02` | PDO 3 Mapping for an application object 2 | VAR | UNSIGNED32 | rw | `0x61090010` | 否 |  |
| `0x1602` | `0x03` | PDO 3 Mapping for an application object 3 | VAR | UNSIGNED32 | rw | `0x61190010` | 否 |  |
| `0x1602` | `0x04` | PDO 3 Mapping for an application object 4 | VAR | UNSIGNED32 | rw | `0x611a0010` | 否 |  |
| `0x1603` | - | Receive PDO 4 Mapping | RECORD |  |  | `` |  |  |
| `0x1603` | `0x00` | Number of Entries | VAR | UNSIGNED8 | rw | `4` | 否 | ~8 |
| `0x1603` | `0x01` | PDO 4 Mapping for an application object 1 | VAR | UNSIGNED32 | rw | `0x64030010` | 否 |  |
| `0x1603` | `0x02` | PDO 4 Mapping for an application object 2 | VAR | UNSIGNED32 | rw | `0x64040010` | 否 |  |
| `0x1603` | `0x03` | PDO 4 Mapping for an application object 3 | VAR | UNSIGNED32 | rw | `0x64050010` | 否 |  |
| `0x1603` | `0x04` | PDO 4 Mapping for an application object 4 | VAR | UNSIGNED32 | rw | `0x64060010` | 否 |  |
| `0x1800` | - | Transmit PDO 1 Parameter | RECORD |  |  | `` |  |  |
| `0x1800` | `0x00` | Highest SubIndex Supported | VAR | UNSIGNED8 | ro | `5` | 否 |  |
| `0x1800` | `0x01` | COB ID used by PDO | VAR | UNSIGNED32 | rw | `$NODEID+0x180` | 否 |  |
| `0x1800` | `0x02` | Transmission Type | VAR | UNSIGNED8 | rw | `1` | 否 |  |
| `0x1800` | `0x03` | Inhibit Time | VAR | UNSIGNED16 | rw | `0` | 否 |  |
| `0x1800` | `0x05` | Event Timer | VAR | UNSIGNED16 | rw | `0` | 否 |  |
| `0x1801` | - | Transmit PDO 2 Parameter | RECORD |  |  | `` |  |  |
| `0x1801` | `0x00` | Highest SubIndex Supported | VAR | UNSIGNED8 | ro | `5` | 否 |  |
| `0x1801` | `0x01` | COB ID used by PDO | VAR | UNSIGNED32 | rw | `$NODEID+0x280` | 否 |  |
| `0x1801` | `0x02` | Transmission Type | VAR | UNSIGNED8 | rw | `1` | 否 |  |
| `0x1801` | `0x03` | Inhibit Time | VAR | UNSIGNED16 | rw | `0` | 否 |  |
| `0x1801` | `0x05` | Event Timer | VAR | UNSIGNED16 | rw | `0` | 否 |  |
| `0x1802` | - | Transmit PDO 3 Parameter | RECORD |  |  | `` |  |  |
| `0x1802` | `0x00` | Highest SubIndex Supported | VAR | UNSIGNED8 | ro | `5` | 否 |  |
| `0x1802` | `0x01` | COB ID used by PDO | VAR | UNSIGNED32 | rw | `$NODEID+0x380` | 否 |  |
| `0x1802` | `0x02` | Transmission Type | VAR | UNSIGNED8 | rw | `1` | 否 |  |
| `0x1802` | `0x03` | Inhibit Time | VAR | UNSIGNED16 | rw | `0` | 否 |  |
| `0x1802` | `0x05` | Event Timer | VAR | UNSIGNED16 | rw | `0` | 否 |  |
| `0x1803` | - | Transmit PDO 4 Parameter | RECORD |  |  | `` |  |  |
| `0x1803` | `0x00` | Highest SubIndex Supported | VAR | UNSIGNED8 | ro | `5` | 否 |  |
| `0x1803` | `0x01` | COB ID used by PDO | VAR | UNSIGNED32 | rw | `$NODEID+0x480` | 否 |  |
| `0x1803` | `0x02` | Transmission Type | VAR | UNSIGNED8 | rw | `1` | 否 |  |
| `0x1803` | `0x03` | Inhibit Time | VAR | UNSIGNED16 | rw | `0` | 否 |  |
| `0x1803` | `0x05` | Event Timer | VAR | UNSIGNED16 | rw | `0` | 否 |  |
| `0x1804` | - | Transmit PDO 5 Parameter | RECORD |  |  | `` |  |  |
| `0x1804` | `0x00` | Highest SubIndex Supported | VAR | UNSIGNED8 | ro | `5` | 否 |  |
| `0x1804` | `0x01` | COB ID used by PDO | VAR | UNSIGNED32 | rw | `$NODEID+0x490` | 否 |  |
| `0x1804` | `0x02` | Transmission Type | VAR | UNSIGNED8 | rw | `1` | 否 |  |
| `0x1804` | `0x03` | Inhibit Time | VAR | UNSIGNED16 | rw | `0` | 否 |  |
| `0x1804` | `0x05` | Event Timer | VAR | UNSIGNED16 | rw | `0` | 否 |  |
| `0x1A00` | - | Transmit PDO 1 Mapping | RECORD |  |  | `` |  |  |
| `0x1A00` | `0x00` | Number of Entries | VAR | UNSIGNED8 | rw | `4` | 否 | ~8 |
| `0x1A00` | `0x01` | PDO 1 Mapping for a process data variable 1 | VAR | UNSIGNED32 | rw | `0x610a0010` | 否 |  |
| `0x1A00` | `0x02` | PDO 1 Mapping for a process data variable 2 | VAR | UNSIGNED32 | rw | `0x610b0010` | 否 |  |
| `0x1A00` | `0x03` | PDO 1 Mapping for a process data variable 3 | VAR | UNSIGNED32 | rw | `0x610c0010` | 否 |  |
| `0x1A00` | `0x04` | PDO 1 Mapping for a process data variable 4 | VAR | UNSIGNED32 | rw | `0x610d0010` | 否 |  |
| `0x1A01` | - | Transmit PDO 2 Mapping | RECORD |  |  | `` |  |  |
| `0x1A01` | `0x00` | Number of Entries | VAR | UNSIGNED8 | rw | `4` | 否 | ~8 |
| `0x1A01` | `0x01` | PDO 2 Mapping for a process data variable 1 | VAR | UNSIGNED32 | rw | `0x610e0010` | 否 |  |
| `0x1A01` | `0x02` | PDO 2 Mapping for a process data variable 2 | VAR | UNSIGNED32 | rw | `0x610f0010` | 否 |  |
| `0x1A01` | `0x03` | PDO 2 Mapping for a process data variable 3 | VAR | UNSIGNED32 | rw | `0x61100010` | 否 |  |
| `0x1A01` | `0x04` | PDO 2 Mapping for a process data variable 4 | VAR | UNSIGNED32 | rw | `0x61110010` | 否 |  |
| `0x1A02` | - | Transmit PDO 3 Mapping | RECORD |  |  | `` |  |  |
| `0x1A02` | `0x00` | Number of Entries | VAR | UNSIGNED8 | rw | `3` | 否 | ~8 |
| `0x1A02` | `0x01` | PDO 3 Mapping for a process data variable 1 | VAR | UNSIGNED32 | rw | `0x61120010` | 否 |  |
| `0x1A02` | `0x02` | PDO 3 Mapping for a process data variable 2 | VAR | UNSIGNED32 | rw | `0x61130020` | 否 |  |
| `0x1A02` | `0x03` | PDO 3 Mapping for a process data variable 3 | VAR | UNSIGNED32 | rw | `0x611b0010` | 否 |  |
| `0x1A03` | - | Transmit PDO 4 Mapping | RECORD |  |  | `` |  |  |
| `0x1A03` | `0x00` | Number of Entries | VAR | UNSIGNED8 | rw | `4` | 否 | ~8 |
| `0x1A03` | `0x01` | PDO 4 Mapping for a process data variable 1 | VAR | UNSIGNED32 | rw | `0x61150010` | 否 |  |
| `0x1A03` | `0x02` | PDO 4 Mapping for a process data variable 2 | VAR | UNSIGNED32 | rw | `0x61160010` | 否 |  |
| `0x1A03` | `0x03` | PDO 4 Mapping for a process data variable 3 | VAR | UNSIGNED32 | rw | `0x61170010` | 否 |  |
| `0x1A03` | `0x04` | PDO 4 Mapping for a process data variable 4 | VAR | UNSIGNED32 | rw | `0x61180010` | 否 |  |
| `0x1A04` | - | Transmit PDO 5 Mapping | RECORD |  |  | `` |  |  |
| `0x1A04` | `0x00` | Number of entries | VAR | UNSIGNED8 | rw | `4` | 否 | ~8 |
| `0x1A04` | `0x01` | PDO 5 Mapping for a process data variable 1 | VAR | UNSIGNED32 | rw | `0x611c0010` | 否 |  |
| `0x1A04` | `0x02` | PDO 5 Mapping for a process data variable 2 | VAR | UNSIGNED32 | rw | `0x611d0010` | 否 |  |
| `0x1A04` | `0x03` | PDO 5 Mapping for a process data variable 3 | VAR | UNSIGNED32 | rw | `0x611e0010` | 否 |  |
| `0x1A04` | `0x04` | PDO 5 Mapping for a process data variable 4 | VAR | UNSIGNED32 | rw | `0x611f0010` | 否 |  |
| `0x603F` | - | Error_code1 | VAR | UNSIGNED32 | ro | `0` | 否 |  |
| `0x6040` | - | Controlword | VAR | UNSIGNED16 | rw | `0` | 是 | 0~500 |
| `0x6041` | - | Statusword | VAR | UNSIGNED16 | ro | `0` | 是 |  |
| `0x604F` | - | vl_ramp_function_time | VAR | UNSIGNED16 | rw | `0` | 否 | 0~3000 |
| `0x6050` | - | vl_slow_down_time | VAR | UNSIGNED16 | rw | `0` | 否 | 0~3000 |
| `0x6060` | - | Modes_of _operation | VAR | INTEGER8 | rw | `1` | 是 | 1~5 |
| `0x6061` | - | Modes_of_operation_display | VAR | INTEGER8 | ro | `0` | 是 |  |
| `0x6064` | - | Position_actual_value | VAR | INTEGER32 | ro | `0` | 是 |  |
| `0x6069` | - | Velocity_sensor_actual_value | VAR | INTEGER32 | ro | `0` | 是 |  |
| `0x606B` | - | Velocity_demand_value | VAR | INTEGER32 | ro | `0` | 否 |  |
| `0x606C` | - | Velocity_actual_value | VAR | INTEGER16 | ro | `0` | 是 |  |
| `0x6078` | - | Current_actual_value | VAR | INTEGER16 | ro | `0` | 是 |  |
| `0x6079` | - | DC link_circuit_voltage | VAR | UNSIGNED16 | ro | `0` | 是 |  |
| `0x607A` | - | Target_Position | VAR | INTEGER32 | rw | `0` | 是 |  |
| `0x6080` | - | Max_motor_speed | VAR | UNSIGNED16 | rw | `3000` | 否 | 1~10000 |
| `0x6081` | - | Profile_velocity | VAR | UNSIGNED16 | rw | `850` | 是 |  |
| `0x6083` | - | Profile_acceleration | VAR | UNSIGNED16 | rw | `15` | 否 | 0~1000 |
| `0x6084` | - | Profile_deceleration | VAR | UNSIGNED16 | rw | `15` | 否 | 0~1000 |
| `0x6088` | - | Torque_profile_type | VAR | INTEGER16 | rw | `0` | 否 |  |
| `0x608D` | - | Acceleration_notation_index | VAR | INTEGER8 | rw | `0` | 否 |  |
| `0x608E` | - | Acceleration_dimension_index | VAR | UNSIGNED8 | rw | `0` | 否 |  |
| `0x608F` | - | Position_encoder_resolution_Encoder_increments | RECORD |  |  | `` |  |  |
| `0x608F` | `0x00` | Number of Entries | VAR | UNSIGNED8 | ro | `2` | 否 |  |
| `0x608F` | `0x01` | a | VAR | UNSIGNED16 | rw | `11` | 否 | 0~65535 |
| `0x608F` | `0x02` | b | VAR | UNSIGNED16 | rw | `163` | 否 | 1~65535 |
| `0x6091` | - | Gear_ratio_Motor_revolutions | RECORD |  |  | `` |  |  |
| `0x6091` | `0x00` | Number of Entries | VAR | UNSIGNED8 | ro | `2` | 否 |  |
| `0x6091` | `0x01` | a | VAR | UNSIGNED16 | rw | `1` | 否 | 1~65535 |
| `0x6091` | `0x02` | b | VAR | UNSIGNED16 | rw | `1783` | 否 | 1~65535 |
| `0x6099` | - | Homing_speeds | VAR | UNSIGNED16 | rw | `1500` | 否 | 0~3000 |
| `0x60F9` | - | Velocity_control_parameter | RECORD |  |  | `` |  |  |
| `0x60F9` | `0x00` | Number of Entries | VAR | UNSIGNED8 | rw | `5` | 否 | 0~5 |
| `0x60F9` | `0x01` | set_Gain | VAR | UNSIGNED16 | rw | `2500` | 否 | 0~10000 |
| `0x60F9` | `0x02` | null2 | VAR | UNSIGNED8 | rw | `0` | 否 |  |
| `0x60F9` | `0x03` | null3 | VAR | UNSIGNED16 | rw | `0` | 否 |  |
| `0x60F9` | `0x04` | null4 | VAR | INTEGER16 | rw | `0` | 否 |  |
| `0x60F9` | `0x05` | v_fiterNum | VAR | UNSIGNED16 | rw | `1` | 否 | 1~1000 |
| `0x60FB` | - | Position_control_parameter_set_manufacturer | RECORD |  |  | `` |  |  |
| `0x60FB` | `0x00` | Number of Entries | VAR | UNSIGNED8 | rw | `5` | 否 | 0~5 |
| `0x60FB` | `0x01` | specific1 | VAR | UNSIGNED16 | rw | `5000` | 否 | 0~65535 |
| `0x60FB` | `0x02` | specific2 | VAR | UNSIGNED16 | rw | `700` | 否 | 0~65535 |
| `0x60FB` | `0x03` | specific3 | VAR | UNSIGNED16 | rw | `0` | 否 |  |
| `0x60FB` | `0x04` | specific4 | VAR | UNSIGNED16 | rw | `0` | 否 |  |
| `0x60FB` | `0x05` | specific5 | VAR | UNSIGNED16 | rw | `40` | 否 | 1~1000 |
| `0x60FD` | - | Digital_inputs | VAR | UNSIGNED32 | ro | `0` | 是 |  |
| `0x60FE` | - | Digital_outputs | RECORD |  |  | `` |  |  |
| `0x60FE` | `0x00` | Number of Entries | VAR | UNSIGNED8 | ro | `2` | 否 |  |
| `0x60FE` | `0x01` | DO | VAR | UNSIGNED16 | wo | `0` | 是 |  |
| `0x60FE` | `0x02` | Bitmask | VAR | UNSIGNED16 | wo | `0` | 否 |  |
| `0x60FF` | - | Target_velocity | VAR | INTEGER32 | rw | `0` | 是 |  |
| `0x6100` | - | MC_Target_Position | VAR | INTEGER16 | rw | `0` | 是 |  |
| `0x6101` | - | RefSpeed | VAR | INTEGER16 | rw | `0` | 是 |  |
| `0x6103` | - | RefAcc | VAR | INTEGER16 | rw | `0` | 是 |  |
| `0x6104` | - | RefEncValue | VAR | INTEGER16 | rw | `0` | 是 |  |
| `0x6105` | - | Year_Calibration | VAR | INTEGER16 | rw | `0` | 是 |  |
| `0x6106` | - | Month_Calibration | VAR | INTEGER16 | rw | `0` | 是 |  |
| `0x6107` | - | Day_Calibration | VAR | INTEGER16 | rw | `0` | 是 |  |
| `0x6108` | - | PitContWord1 | VAR | UNSIGNED16 | rw | `0` | 是 |  |
| `0x6109` | - | PitContWord2 | VAR | UNSIGNED16 | rw | `0` | 是 |  |
| `0x610A` | - | ActPosition | VAR | INTEGER16 | ro | `0` | 是 |  |
| `0x610B` | - | PitchVersion | VAR | INTEGER16 | ro | `0` | 是 |  |
| `0x610C` | - | ActSpeed | VAR | INTEGER16 | ro | `0` | 是 |  |
| `0x610D` | - | ActCurrent | VAR | INTEGER16 | ro | `0` | 是 |  |
| `0x610E` | - | BattVolt | VAR | INTEGER16 | ro | `0` | 是 |  |
| `0x610F` | - | Temp | VAR | INTEGER16 | ro | `0` | 是 |  |
| `0x6110` | - | Pitch_StatWord | VAR | UNSIGNED16 | ro | `0` | 是 |  |
| `0x6111` | - | PitchStatus1 | VAR | UNSIGNED16 | ro | `0` | 是 |  |
| `0x6112` | - | PitchStatus2 | VAR | UNSIGNED16 | ro | `0` | 是 |  |
| `0x6113` | - | P_FU1_Error | VAR | UNSIGNED32 | ro | `0` | 是 |  |
| `0x6114` | - | ActTorque | VAR | INTEGER16 | ro | `0` | 是 |  |
| `0x6115` | - | PitchStatus3 | VAR | UNSIGNED16 | ro | `0` | 是 |  |
| `0x6116` | - | DCBus | VAR | UNSIGNED16 | ro | `0` | 是 |  |
| `0x6117` | - | SwitchDeviceState | VAR | UNSIGNED16 | ro | `0` | 是 |  |
| `0x6118` | - | BattCap | VAR | UNSIGNED16 | ro | `0` | 是 |  |
| `0x6119` | - | PitPos_Another1 | VAR | INTEGER16 | rw | `0` | 是 |  |
| `0x611A` | - | PitPos_Another2 | VAR | INTEGER16 | rw | `0` | 是 |  |
| `0x611B` | - | BBM_Current | VAR | INTEGER16 | ro | `0` | 是 |  |
| `0x611C` | - | AccelerationXandY_IMU | VAR | INTEGER16 | ro | `0` | 是 |  |
| `0x611D` | - | AccelerationZ_IMU | VAR | INTEGER16 | ro | `0` | 是 |  |
| `0x611E` | - | XandZ_angularVelocity_Gyro | VAR | INTEGER16 | ro | `0` | 是 |  |
| `0x611F` | - | Y_angularVelocity_Gyro | VAR | INTEGER16 | ro | `0` | 是 |  |
| `0x6402` | - | Motor_type | VAR | UNSIGNED16 | rw | `3` | 否 | 0~10 |
| `0x6403` | - | PitContWord3 | VAR | UNSIGNED16 | rw | `0` | 是 |  |
| `0x6404` | - | ReserveWord1 | VAR | INTEGER16 | rw | `0` | 是 |  |
| `0x6405` | - | ReserveWord2 | VAR | INTEGER16 | rw | `0` | 是 |  |
| `0x6406` | - | ReserveWord3 | VAR | INTEGER16 | rw | `0` | 是 |  |
| `0x6407` | - | Reserve | VAR | INTEGER16 | rw | `0` | 是 |  |

### Manufacturer Objects (厂商自定义对象) (125)

| 索引 | 子索引 | 参数名称 | 对象类型 | 数据类型 | 访问权限 | 默认值 | PDO映射 | 范围 |
|---|---|---|---|---|---|---|---|---|
| `0x2006` | - | t_set | VAR | INTEGER16 | ro | `0` | 否 |  |
| `0x200B` | - | User_C_Vol | VAR | INTEGER16 | ro | `0` | 是 |  |
| `0x200C` | - | moto_humid_en | VAR | UNSIGNED16 | rw | `0` | 否 | 0~1 |
| `0x200D` | - | Service_Time_Delay | VAR | UNSIGNED16 | rw | `500` | 否 | 0~65535 |
| `0x200E` | - | MotorAngelNew | VAR | INTEGER32 | ro | `0` | 是 |  |
| `0x2011` | - | igbt_temp | VAR | INTEGER16 | ro | `0` | 是 |  |
| `0x2012` | - | moto_temp | VAR | INTEGER16 | ro | `0` | 是 |  |
| `0x2013` | - | AxleCab_Temp | VAR | INTEGER16 | ro | `0` | 是 |  |
| `0x2014` | - | CapCab_Temp | VAR | INTEGER16 | ro | `0` | 是 |  |
| `0x2015` | - | Hub_Humi/Temp | VAR | INTEGER16 | ro | `0` | 是 |  |
| `0x2016` | - | Over_I_Total | VAR | UNSIGNED16 | ro | `0` | 否 |  |
| `0x2017` | - | SpeedOverproofT | VAR | UNSIGNED16 | ro | `0` | 否 |  |
| `0x2019` | - | v_pi | VAR | UNSIGNED16 | rw | `50` | 否 | 1~65535 |
| `0x201A` | - | p_pv | VAR | UNSIGNED16 | rw | `30000` | 否 | 0~60000 |
| `0x2024` | - | max_i | VAR | UNSIGNED16 | ro | `105` | 否 | 1~300 |
| `0x2025` | - | RatedCurrent | VAR | UNSIGNED16 | rw | `400` | 否 | 1~3000 |
| `0x2026` | - | max_t | VAR | UNSIGNED16 | rw | `105` | 否 | 0~65535 |
| `0x2027` | - | moto_safe_temp | VAR | UNSIGNED16 | rw | `140` | 否 | 25~150 |
| `0x2028` | - | igbt_safe_temp | VAR | UNSIGNED16 | rw | `90` | 否 | 25~100 |
| `0x2033` | - | work_mod | VAR | UNSIGNED16 | rw | `2` | 否 | 1~3 |
| `0x2034` | - | ModeCtrl | VAR | UNSIGNED16 | rw | `0` | 否 | 0~65535 |
| `0x2035` | - | err_rst | VAR | INTEGER8 | rw | `0` | 否 | 0~1 |
| `0x2036` | - | motor_pos_rst | VAR | UNSIGNED16 | rw | `0` | 否 | 0~1 |
| `0x2037` | - | BK_Switch | VAR | UNSIGNED16 | rw | `0` | 否 | 0~2 |
| `0x2043` | - | s_up_time | VAR | UNSIGNED16 | rw | `0` | 否 | 0~3000 |
| `0x2044` | - | s_down_time | VAR | UNSIGNED16 | rw | `0` | 否 | 0~3000 |
| `0x2047` | - | v_dir_mod | VAR | UNSIGNED16 | rw | `1` | 否 | 0~1 |
| `0x2050` | - | limit_t | VAR | UNSIGNED16 | rw | `27648` | 否 | 0~27648 |
| `0x2051` | - | limit_v | VAR | UNSIGNED16 | rw | `27648` | 否 | 0~27648 |
| `0x2056` | - | BKOnDelay | VAR | INTEGER16 | rw | `200` | 否 | -5000~5000 |
| `0x2057` | - | BKOffDelay | VAR | INTEGER16 | rw | `120` | 否 | -5000~5000 |
| `0x2059` | - | safe_close_up_time | VAR | UNSIGNED16 | rw | `30` | 否 | 0~3000 |
| `0x205A` | - | safe_close_down_time | VAR | UNSIGNED16 | rw | `30` | 否 | 0~3000 |
| `0x205C` | - | SecCoderDir | VAR | UNSIGNED16 | rw | `1` | 否 | 0~3000 |
| `0x2060` | - | motor_pos_num | VAR | INTEGER16 | ro | `0` | 否 |  |
| `0x2061` | - | motor_pos | VAR | UNSIGNED16 | ro | `0` | 否 |  |
| `0x2063` | - | sec_pos_num | VAR | INTEGER16 | ro | `0` | 否 |  |
| `0x2064` | - | sec_pos | VAR | UNSIGNED16 | ro | `0` | 否 |  |
| `0x2065` | - | SecCoderAngle | VAR | INTEGER32 | rw | `0` | 是 |  |
| `0x2071` | - | PortOutData | VAR | UNSIGNED16 | ro | `0` | 否 |  |
| `0x2073` | - | SafeDI_Dly | VAR | UNSIGNED16 | rw | `500` | 否 | 2~1000 |
| `0x2080` | - | UserPara1 | VAR | UNSIGNED32 | rw | `0` | 否 | 0~4294967295 |
| `0x2081` | - | UserPara2 | VAR | UNSIGNED32 | rw | `0` | 否 | 0~4294967295 |
| `0x2082` | - | DischargeTime | VAR | UNSIGNED16 | ro | `150` | 否 | 0~65535 |
| `0x2083` | - | DischargeAccTime | VAR | UNSIGNED16 | ro | `300` | 否 | 0~65535 |
| `0x2084` | - | DischargeTimeOutSlope | VAR | UNSIGNED16 | rw | `300` | 否 | 1~65535 |
| `0x2085` | - | DischargeTimeThreshold | VAR | UNSIGNED16 | rw | `150` | 否 | 1~65535 |
| `0x2086` | - | UserPara3 | VAR | UNSIGNED32 | rw | `0` | 否 | 0~4294967295 |
| `0x2090` | - | charg_defect_code | VAR | UNSIGNED16 | ro | `` | 否 |  |
| `0x2091` | - | charg_sys_st_code | VAR | UNSIGNED16 | ro | `` | 否 |  |
| `0x2092` | - | charg_igbt_temp | VAR | INTEGER16 | ro | `` | 否 |  |
| `0x2093` | - | charg_vol | VAR | UNSIGNED16 | ro | `` | 否 |  |
| `0x2094` | - | VoltageOfUser | VAR | UNSIGNED16 | rw | `` | 是 |  |
| `0x2095` | - | charg_i_feedback | VAR | INTEGER16 | ro | `` | 否 |  |
| `0x2096` | - | charg_v_set | VAR | UNSIGNED16 | rw | `450` | 否 | 50~500 |
| `0x2097` | - | charg_i_set | VAR | INTEGER16 | rw | `250` | 否 | 100~400 |
| `0x2098` | - | charg_ctrl_reg | VAR | UNSIGNED16 | rw | `0` | 否 | 0~1 |
| `0x2099` | - | charg_ctrl_mod | VAR | UNSIGNED16 | rw | `0` | 否 | 0~1 |
| `0x2100` | - | Error_code2 | VAR | UNSIGNED32 | ro | `0` | 否 |  |
| `0x2101` | - | IO_Control | VAR | UNSIGNED16 | rw | `0` | 否 | 0~65535 |
| `0x2102` | - | DI_Error_OutSide_Choose | VAR | UNSIGNED16 | rw | `0` | 否 | 0~65535 |
| `0x2103` | - | FltPraOfCurrent | VAR | UNSIGNED16 | rw | `256` | 否 | 1~65535 |
| `0x2104` | - | UserPara4 | VAR | UNSIGNED16 | rw | `0` | 是 | 0~65535 |
| `0x2105` | - | UserPara5 | VAR | UNSIGNED16 | rw | `0` | 否 | 0~65535 |
| `0x2106` | - | UserPara6 | VAR | UNSIGNED16 | rw | `0` | 否 | 0~65535 |
| `0x2107` | - | UserPara7 | VAR | UNSIGNED16 | rw | `0` | 否 | 0~65535 |
| `0x2108` | - | UserPara8 | VAR | UNSIGNED16 | rw | `0` | 否 | 0~65535 |
| `0x2109` | - | UserPara9 | VAR | UNSIGNED16 | rw | `0` | 否 | 0~65535 |
| `0x210A` | - | UserPara10 | VAR | UNSIGNED16 | rw | `0` | 否 | 0~65535 |
| `0x210B` | - | SafeCloseACC_PD | VAR | INTEGER16 | rw | `15` | 否 | 0~25 |
| `0x210C` | - | SafeCloseDec_PD | VAR | INTEGER16 | rw | `15` | 否 | 0~25 |
| `0x210D` | - | FltPraOfDCVol | VAR | UNSIGNED16 | rw | `0` | 否 |  |
| `0x210E` | - | FltPraOfVelocity | VAR | UNSIGNED16 | rw | `0` | 否 |  |
| `0x3013` | - | EncAUserActPos | VAR | INTEGER32 | ro | `0` | 否 |  |
| `0x3014` | - | EncBUserActPos | VAR | INTEGER32 | ro | `0` | 否 |  |
| `0x4003` | - | sn_on | VAR | UNSIGNED16 | rw | `0` | 否 |  |
| `0x4004` | - | sn_off | VAR | UNSIGNED16 | rw | `0` | 否 |  |
| `0x4005` | - | save_para | VAR | UNSIGNED16 | rw | `0` | 否 |  |
| `0x4006` | - | RWParaComm | VAR | UNSIGNED32 | rw | `0` | 否 |  |
| `0x4007` | - | RWParaData | VAR | UNSIGNED32 | ro | `0` | 否 |  |
| `0x4009` | - | esc_remote | VAR | UNSIGNED16 | rw | `0` | 否 |  |
| `0x5000` | - | Servo_Err_OverLoad | RECORD |  |  | `` |  |  |
| `0x5000` | `0x00` | Number of Entries | VAR | UNSIGNED8 | ro | `7` | 否 | 0~7 |
| `0x5000` | `0x01` | On_Off | VAR | UNSIGNED16 | rwr | `1` | 否 | 0~1 |
| `0x5000` | `0x02` | Operating_Mode | VAR | UNSIGNED16 | rw | `0` | 否 | 0~4 |
| `0x5000` | `0x03` | Ena_Delay | VAR | UNSIGNED16 | rw | `0` | 否 | 0~500 |
| `0x5000` | `0x04` | Res_Delay | VAR | UNSIGNED16 | rw | `0` | 否 | 0~500 |
| `0x5000` | `0x05` | Res_Type | VAR | UNSIGNED16 | rw | `0` | 否 | 0~1 |
| `0x5000` | `0x06` | Trigger_Conditions | VAR | UNSIGNED16 | rw | `5` | 否 | 0~300 |
| `0x5000` | `0x07` | Safer_Off | VAR | UNSIGNED16 | rw | `1` | 否 | 0~1 |
| `0x5001` | - | Servo_Err_OverVol | RECORD |  |  | `` |  |  |
| `0x5001` | `0x00` | Number of Entries | VAR | UNSIGNED8 | ro | `7` | 否 | 0~7 |
| `0x5001` | `0x01` | On_Off | VAR | UNSIGNED16 | rwr | `1` | 否 | 0~1 |
| `0x5001` | `0x02` | Operating_Mode | VAR | UNSIGNED16 | rw | `0` | 否 | 0~4 |
| `0x5001` | `0x03` | Ena_Delay | VAR | UNSIGNED16 | rw | `0` | 否 | 0~500 |
| `0x5001` | `0x04` | Res_Delay | VAR | UNSIGNED16 | rw | `0` | 否 | 0~500 |
| `0x5001` | `0x05` | Res_Type | VAR | UNSIGNED16 | rw | `1` | 否 | 0~1 |
| `0x5001` | `0x06` | Trigger_Conditions | VAR | UNSIGNED16 | rw | `780` | 否 | 500~900 |
| `0x5001` | `0x07` | Safer_Off | VAR | UNSIGNED16 | rw | `1` | 否 | 0~1 |
| `0x5002` | - | Servo_Err_LowVol | RECORD |  |  | `` |  |  |
| `0x5002` | `0x00` | Number of Entries | VAR | UNSIGNED8 | ro | `7` | 否 | 0~7 |
| `0x5002` | `0x01` | On_Off | VAR | UNSIGNED16 | rwr | `1` | 否 | 0~1 |
| `0x5002` | `0x02` | Operating_Mode | VAR | UNSIGNED16 | rw | `0` | 否 | 0~4 |
| `0x5002` | `0x03` | Ena_Delay | VAR | UNSIGNED16 | rw | `0` | 否 | 0~500 |
| `0x5002` | `0x04` | Res_Delay | VAR | UNSIGNED16 | rw | `0` | 否 | 0~500 |
| `0x5002` | `0x05` | Res_Type | VAR | UNSIGNED16 | rw | `1` | 否 | 0~1 |
| `0x5002` | `0x06` | Trigger_Conditions | VAR | UNSIGNED16 | rw | `150` | 否 | 0~300 |
| `0x5002` | `0x07` | Safer_Off | VAR | UNSIGNED16 | rw | `1` | 否 | 0~1 |
| `0x5003` | - | Servo_Err_Outer24VLost | RECORD |  |  | `` |  |  |
| `0x5003` | `0x00` | Number of Entries | VAR | UNSIGNED8 | ro | `7` | 否 | 0~7 |
| `0x5003` | `0x01` | On_Off | VAR | UNSIGNED16 | rwr | `1` | 否 | 0~1 |
| `0x5003` | `0x02` | Operating_Mode | VAR | UNSIGNED16 | rw | `2` | 否 | 0~4 |
| `0x5003` | `0x03` | Ena_Delay | VAR | UNSIGNED16 | rw | `20` | 否 | 0~500 |
| `0x5003` | `0x04` | Res_Delay | VAR | UNSIGNED16 | rw | `0` | 否 | 0~500 |
| `0x5003` | `0x05` | Res_Type | VAR | UNSIGNED16 | rw | `1` | 否 | 0~1 |
| `0x5003` | `0x06` | Trigger_Conditions | VAR | UNSIGNED16 | rw | `16382` | 否 | 16381~16384 |
| `0x5003` | `0x07` | Safer_Off | VAR | UNSIGNED16 | rw | `1` | 否 | 0~1 |
| `0x5004` | - | Servo_Err_PosLost | RECORD |  |  | `` |  |  |
| `0x5004` | `0x00` | Number of Entries | VAR | UNSIGNED8 | ro | `7` | 否 | 0~7 |
| `0x5004` | `0x01` | On_Off | VAR | UNSIGNED16 | rwr | `1` | 否 | 0~1 |
| `0x5004` | `0x02` | Operating_Mode | VAR | UNSIGNED16 | rw | `4` | 否 | 0~4 |
| `0x5004` | `0x03` | Ena_Delay | VAR | UNSIGNED16 | rw | `0` | 否 | 0~500 |
| `0x5004` | `0x04` | Res_Delay | VAR | UNSIGNED16 | rw | `0` | 否 | 0~500 |
| `0x5004` | `0x05` | Res_Type | VAR | UNSIGNED16 | rw | `0` | 否 | 0~1 |
| `0x5004` | `0x06` | Trigger_Conditions | VAR | UNSIGNED16 | rw | `0` | 否 | 0~0 |
| `0x5004` | `0x07` | Safer_Off | VAR | UNSIGNED16 | rw | `1` | 否 | 0~1 |
| `0x5005` | - | Servo_Err_CANOpenLineOff | RECORD |  |  | `` |  |  |
| `0x5005` | `0x00` | Number of Entries | VAR | UNSIGNED8 | ro | `7` | 否 | 0~7 |
| `0x5005` | `0x01` | On_Off | VAR | UNSIGNED16 | rwr | `1` | 否 | 0~1 |
| `0x5005` | `0x02` | Operating_Mode | VAR | UNSIGNED16 | rw | `2` | 否 | 0~4 |
| `0x5005` | `0x03` | Ena_Delay | VAR | UNSIGNED16 | rw | `500` | 否 | 0~500 |
| `0x5005` | `0x04` | Res_Delay | VAR | UNSIGNED16 | rw | `0` | 否 | 0~500 |
| `0x5005` | `0x05` | Res_Type | VAR | UNSIGNED16 | rw | `0` | 否 | 0~1 |
| `0x5005` | `0x06` | Trigger_Conditions | VAR | UNSIGNED16 | rw | `0` | 否 | 0~0 |
| `0x5005` | `0x07` | Safer_Off | VAR | UNSIGNED16 | rw | `1` | 否 | 0~1 |
| `0x5006` | - | Servo_Err_IGBTOverTemper | RECORD |  |  | `` |  |  |
| `0x5006` | `0x00` | Number of Entries | VAR | UNSIGNED8 | ro | `7` | 否 | 0~7 |
| `0x5006` | `0x01` | On_Off | VAR | UNSIGNED16 | rwr | `1` | 否 | 0~1 |
| `0x5006` | `0x02` | Operating_Mode | VAR | UNSIGNED16 | rw | `0` | 否 | 0~4 |
| `0x5006` | `0x03` | Ena_Delay | VAR | UNSIGNED16 | rw | `1` | 否 | 0~500 |
| `0x5006` | `0x04` | Res_Delay | VAR | UNSIGNED16 | rw | `0` | 否 | 0~500 |
| `0x5006` | `0x05` | Res_Type | VAR | UNSIGNED16 | rw | `0` | 否 | 0~1 |
| `0x5006` | `0x06` | Trigger_Conditions | VAR | UNSIGNED16 | rw | `90` | 否 | 0~100 |
| `0x5006` | `0x07` | Safer_Off | VAR | UNSIGNED16 | rw | `1` | 否 | 0~1 |
| `0x5007` | - | Servo_Err_SSILineOff | RECORD |  |  | `` |  |  |
| `0x5007` | `0x00` | Number of Entries | VAR | UNSIGNED8 | ro | `7` | 否 | 0~7 |
| `0x5007` | `0x01` | On_Off | VAR | UNSIGNED16 | rwr | `1` | 否 | 0~1 |
| `0x5007` | `0x02` | Operating_Mode | VAR | UNSIGNED16 | rw | `2` | 否 | 0~4 |
| `0x5007` | `0x03` | Ena_Delay | VAR | UNSIGNED16 | rw | `100` | 否 | 0~500 |
| `0x5007` | `0x04` | Res_Delay | VAR | UNSIGNED16 | rw | `0` | 否 | 0~500 |
| `0x5007` | `0x05` | Res_Type | VAR | UNSIGNED16 | rw | `0` | 否 | 0~1 |
| `0x5007` | `0x06` | Trigger_Conditions | VAR | UNSIGNED16 | rw | `0` | 否 | 0~0 |
| `0x5007` | `0x07` | Safer_Off | VAR | UNSIGNED16 | rw | `1` | 否 | 0~1 |
| `0x5008` | - | Servo_Err_MotoOverTemper | RECORD |  |  | `` |  |  |
| `0x5008` | `0x00` | Number of Entries | VAR | UNSIGNED8 | ro | `7` | 否 | 0~8 |
| `0x5008` | `0x01` | On_Off | VAR | UNSIGNED16 | rwr | `1` | 否 | 0~1 |
| `0x5008` | `0x02` | Operating_Mode | VAR | UNSIGNED16 | rw | `3` | 否 | 0~4 |
| `0x5008` | `0x03` | Ena_Delay | VAR | UNSIGNED16 | rw | `2` | 否 | 0~500 |
| `0x5008` | `0x04` | Res_Delay | VAR | UNSIGNED16 | rw | `0` | 否 | 0~500 |
| `0x5008` | `0x05` | Res_Type | VAR | UNSIGNED16 | rw | `0` | 否 | 0~1 |
| `0x5008` | `0x06` | Trigger_Conditions | VAR | UNSIGNED16 | rw | `140` | 否 | 0~200 |
| `0x5008` | `0x07` | Safer_Off | VAR | UNSIGNED16 | rw | `1` | 否 | 0~1 |
| `0x5009` | - | Servo_Err_OverCurrent | RECORD |  |  | `` |  |  |
| `0x5009` | `0x00` | Number of Entries | VAR | UNSIGNED8 | ro | `7` | 否 | 0~7 |
| `0x5009` | `0x01` | On_Off | VAR | UNSIGNED16 | rwr | `1` | 否 | 0~1 |
| `0x5009` | `0x02` | Operating_Mode | VAR | UNSIGNED16 | rw | `0` | 否 | 0~4 |
| `0x5009` | `0x03` | Ena_Delay | VAR | UNSIGNED16 | rw | `0` | 否 | 0~500 |
| `0x5009` | `0x04` | Res_Delay | VAR | UNSIGNED16 | rw | `0` | 否 | 0~500 |
| `0x5009` | `0x05` | Res_Type | VAR | UNSIGNED16 | rw | `0` | 否 | 0~1 |
| `0x5009` | `0x06` | Trigger_Conditions | VAR | UNSIGNED16 | rw | `0` | 否 | 0~0 |
| `0x5009` | `0x07` | Safer_Off | VAR | UNSIGNED16 | rw | `1` | 否 | 0~1 |
| `0x500A` | - | Servo_Err_ShortCircuit | RECORD |  |  | `` |  |  |
| `0x500A` | `0x00` | Number of Entries | VAR | UNSIGNED8 | ro | `7` | 否 | 0~7 |
| `0x500A` | `0x01` | On_Off | VAR | UNSIGNED16 | rwr | `1` | 否 | 0~1 |
| `0x500A` | `0x02` | Operating_Mode | VAR | UNSIGNED16 | rw | `2` | 否 | 0~4 |
| `0x500A` | `0x03` | Ena_Delay | VAR | UNSIGNED16 | rw | `0` | 否 | 0~500 |
| `0x500A` | `0x04` | Res_Delay | VAR | UNSIGNED16 | rw | `0` | 否 | 0~500 |
| `0x500A` | `0x05` | Res_Type | VAR | UNSIGNED16 | rw | `0` | 否 | 0~1 |
| `0x500A` | `0x06` | Trigger_Conditions | VAR | UNSIGNED16 | rw | `0` | 否 | 0~0 |
| `0x500A` | `0x07` | Safer_Off | VAR | UNSIGNED16 | rw | `1` | 否 | 0~1 |
| `0x500B` | - | Servo_Err_CurrentOver | RECORD |  |  | `` |  |  |
| `0x500B` | `0x00` | Number of Entries | VAR | UNSIGNED8 | ro | `7` | 否 | 0~7 |
| `0x500B` | `0x01` | On_Off | VAR | UNSIGNED16 | rwr | `1` | 否 | 0~1 |
| `0x500B` | `0x02` | Operating_Mode | VAR | UNSIGNED16 | rw | `3` | 否 | 0~4 |
| `0x500B` | `0x03` | Ena_Delay | VAR | UNSIGNED16 | rw | `0` | 否 | 0~500 |
| `0x500B` | `0x04` | Res_Delay | VAR | UNSIGNED16 | rw | `0` | 否 | 0~500 |
| `0x500B` | `0x05` | Res_Type | VAR | UNSIGNED16 | rw | `1` | 否 | 0~1 |
| `0x500B` | `0x06` | Trigger_Conditions | VAR | UNSIGNED16 | rw | `0` | 否 | 0~0 |
| `0x500B` | `0x07` | Safer_Off | VAR | UNSIGNED16 | rw | `1` | 否 | 0~1 |
| `0x500C` | - | Servo_Err_Limit96 | RECORD |  |  | `` |  |  |
| `0x500C` | `0x00` | Number of Entries | VAR | UNSIGNED8 | ro | `7` | 否 | 0~7 |
| `0x500C` | `0x01` | On_Off | VAR | UNSIGNED16 | rwr | `1` | 否 | 0~1 |
| `0x500C` | `0x02` | Operating_Mode | VAR | UNSIGNED16 | rw | `0` | 否 | 0~4 |
| `0x500C` | `0x03` | Ena_Delay | VAR | UNSIGNED16 | rw | `30` | 否 | 0~500 |
| `0x500C` | `0x04` | Res_Delay | VAR | UNSIGNED16 | rw | `0` | 否 | 0~500 |
| `0x500C` | `0x05` | Res_Type | VAR | UNSIGNED16 | rw | `0` | 否 | 0~1 |
| `0x500C` | `0x06` | Trigger_Conditions | VAR | UNSIGNED16 | rw | `16384` | 否 | 16381~16384 |
| `0x500C` | `0x07` | Safer_Off | VAR | UNSIGNED16 | rw | `1` | 否 | 0~1 |
| `0x500D` | - | Servo_Err_380VErr | RECORD |  |  | `` |  |  |
| `0x500D` | `0x00` | Number of Entries | VAR | UNSIGNED8 | ro | `7` | 否 | 0~7 |
| `0x500D` | `0x01` | On_Off | VAR | UNSIGNED16 | rwr | `1` | 否 | 0~1 |
| `0x500D` | `0x02` | Operating_Mode | VAR | UNSIGNED16 | rw | `2` | 否 | 0~4 |
| `0x500D` | `0x03` | Ena_Delay | VAR | UNSIGNED16 | rw | `3500` | 否 | 0~4000 |
| `0x500D` | `0x04` | Res_Delay | VAR | UNSIGNED16 | rw | `0` | 否 | 0~500 |
| `0x500D` | `0x05` | Res_Type | VAR | UNSIGNED16 | rw | `0` | 否 | 0~1 |
| `0x500D` | `0x06` | Trigger_Conditions | VAR | UNSIGNED16 | rw | `0` | 否 | 0~0 |
| `0x500D` | `0x07` | Safer_Off | VAR | UNSIGNED16 | rw | `1` | 否 | 0~1 |
| `0x500E` | - | Servo_Err_VelocityOver | RECORD |  |  | `` |  |  |
| `0x500E` | `0x00` | Number of Entries | VAR | UNSIGNED8 | ro | `7` | 否 | 0~7 |
| `0x500E` | `0x01` | On_Off | VAR | UNSIGNED16 | rwr | `1` | 否 | 0~1 |
| `0x500E` | `0x02` | Operating_Mode | VAR | UNSIGNED16 | rw | `3` | 否 | 0~4 |
| `0x500E` | `0x03` | Ena_Delay | VAR | UNSIGNED16 | rw | `0` | 否 | 0~500 |
| `0x500E` | `0x04` | Res_Delay | VAR | UNSIGNED16 | rw | `0` | 否 | 0~500 |
| `0x500E` | `0x05` | Res_Type | VAR | UNSIGNED16 | rw | `1` | 否 | 0~1 |
| `0x500E` | `0x06` | Trigger_Conditions | VAR | UNSIGNED16 | rw | `0` | 否 | 0~0 |
| `0x500E` | `0x07` | Safer_Off | VAR | UNSIGNED16 | rw | `1` | 否 | 0~1 |
| `0x500F` | - | Servo_Err_DischargeFail | RECORD |  |  | `` |  |  |
| `0x500F` | `0x00` | Number of Entries | VAR | UNSIGNED8 | ro | `7` | 否 | 0~7 |
| `0x500F` | `0x01` | On_Off | VAR | UNSIGNED16 | rwr | `1` | 否 | 0~1 |
| `0x500F` | `0x02` | Operating_Mode | VAR | UNSIGNED16 | rw | `0` | 否 | 0~4 |
| `0x500F` | `0x03` | Ena_Delay | VAR | UNSIGNED16 | rw | `0` | 否 | 0~500 |
| `0x500F` | `0x04` | Res_Delay | VAR | UNSIGNED16 | rw | `0` | 否 | 0~500 |
| `0x500F` | `0x05` | Res_Type | VAR | UNSIGNED16 | rw | `1` | 否 | 0~1 |
| `0x500F` | `0x06` | Trigger_Conditions | VAR | UNSIGNED16 | rw | `0` | 否 | 0~0 |
| `0x500F` | `0x07` | Safer_Off | VAR | UNSIGNED16 | rw | `1` | 否 | 0~1 |
| `0x5010` | - | Servo_Err_BK24VLost | RECORD |  |  | `` |  |  |
| `0x5010` | `0x00` | Number of Entries | VAR | UNSIGNED8 | ro | `7` | 否 | 0~7 |
| `0x5010` | `0x01` | On_Off | VAR | UNSIGNED16 | rwr | `1` | 否 | 0~1 |
| `0x5010` | `0x02` | Operating_Mode | VAR | UNSIGNED16 | rw | `2` | 否 | 0~4 |
| `0x5010` | `0x03` | Ena_Delay | VAR | UNSIGNED16 | rw | `20` | 否 | 0~500 |
| `0x5010` | `0x04` | Res_Delay | VAR | UNSIGNED16 | rw | `0` | 否 | 0~500 |
| `0x5010` | `0x05` | Res_Type | VAR | UNSIGNED16 | rw | `0` | 否 | 0~1 |
| `0x5010` | `0x06` | Trigger_Conditions | VAR | UNSIGNED16 | rw | `16382` | 否 | 16381~16384 |
| `0x5010` | `0x07` | Safer_Off | VAR | UNSIGNED16 | rw | `1` | 否 | 0~1 |
| `0x5011` | - | Servo_Err_Iner24VLost | RECORD |  |  | `` |  |  |
| `0x5011` | `0x00` | Number of Entries | VAR | UNSIGNED8 | ro | `7` | 否 | 0~7 |
| `0x5011` | `0x01` | On_Off | VAR | UNSIGNED16 | rwr | `1` | 否 | 0~1 |
| `0x5011` | `0x02` | Operating_Mode | VAR | UNSIGNED16 | rw | `2` | 否 | 0~4 |
| `0x5011` | `0x03` | Ena_Delay | VAR | UNSIGNED16 | rw | `20` | 否 | 0~500 |
| `0x5011` | `0x04` | Res_Delay | VAR | UNSIGNED16 | rw | `0` | 否 | 0~500 |
| `0x5011` | `0x05` | Res_Type | VAR | UNSIGNED16 | rw | `1` | 否 | 0~1 |
| `0x5011` | `0x06` | Trigger_Conditions | VAR | UNSIGNED16 | rw | `16382` | 否 | 16381~16384 |
| `0x5011` | `0x07` | Safer_Off | VAR | UNSIGNED16 | rw | `1` | 否 | 0~1 |
| `0x5012` | - | Servo_Err_DITrigErr | RECORD |  |  | `` |  |  |
| `0x5012` | `0x00` | Number of Entries | VAR | UNSIGNED8 | ro | `7` | 否 | 0~7 |
| `0x5012` | `0x01` | On_Off | VAR | UNSIGNED16 | rwr | `0` | 否 | 0~1 |
| `0x5012` | `0x02` | Operating_Mode | VAR | UNSIGNED16 | rw | `2` | 否 | 0~4 |
| `0x5012` | `0x03` | Ena_Delay | VAR | UNSIGNED16 | rw | `1000` | 否 | 0~5000 |
| `0x5012` | `0x04` | Res_Delay | VAR | UNSIGNED16 | rw | `0` | 否 | 0~5000 |
| `0x5012` | `0x05` | Res_Type | VAR | UNSIGNED16 | rw | `0` | 否 | 0~1 |
| `0x5012` | `0x06` | Trigger_Conditions | VAR | UNSIGNED16 | rw | `16382` | 否 | 16381~16384 |
| `0x5012` | `0x07` | Safer_Off | VAR | UNSIGNED16 | rw | `0` | 否 | 0~1 |
| `0x5013` | - | Servo_Err_SaferErr | RECORD |  |  | `` |  |  |
| `0x5013` | `0x00` | Number of Entries | VAR | UNSIGNED8 | ro | `7` | 否 | 0~7 |
| `0x5013` | `0x01` | On_Off | VAR | UNSIGNED16 | rwr | `1` | 否 | 0~1 |
| `0x5013` | `0x02` | Operating_Mode | VAR | UNSIGNED16 | rw | `2` | 否 | 0~4 |
| `0x5013` | `0x03` | Ena_Delay | VAR | UNSIGNED16 | rw | `500` | 否 | 0~500 |
| `0x5013` | `0x04` | Res_Delay | VAR | UNSIGNED16 | rw | `0` | 否 | 0~500 |
| `0x5013` | `0x05` | Res_Type | VAR | UNSIGNED16 | rw | `0` | 否 | 0~1 |
| `0x5013` | `0x06` | Trigger_Conditions | VAR | UNSIGNED16 | rw | `16384` | 否 | 16381~16384 |
| `0x5013` | `0x07` | Safer_Off | VAR | UNSIGNED16 | rw | `0` | 否 | 0~1 |
| `0x5014` | - | Servo_Err_PositionOver | RECORD |  |  | `` |  |  |
| `0x5014` | `0x00` | Number of Entries | VAR | UNSIGNED8 | ro | `7` | 否 | 0~7 |
| `0x5014` | `0x01` | On_Off | VAR | UNSIGNED16 | rwr | `1` | 否 | 0~1 |
| `0x5014` | `0x02` | Operating_Mode | VAR | UNSIGNED16 | rw | `2` | 否 | 0~4 |
| `0x5014` | `0x03` | Ena_Delay | VAR | UNSIGNED16 | rw | `0` | 否 | 0~500 |
| `0x5014` | `0x04` | Res_Delay | VAR | UNSIGNED16 | rw | `0` | 否 | 0~500 |
| `0x5014` | `0x05` | Res_Type | VAR | UNSIGNED16 | rw | `0` | 否 | 0~1 |
| `0x5014` | `0x06` | Trigger_Conditions | VAR | UNSIGNED16 | rw | `100` | 否 | 0~360 |
| `0x5014` | `0x07` | Safer_Off | VAR | UNSIGNED16 | rw | `1` | 否 | 0~1 |
| `0x5015` | - | Servo_Err_PaddleOver | RECORD |  |  | `` |  |  |
| `0x5015` | `0x00` | Number of Entries | VAR | UNSIGNED8 | ro | `7` | 否 | 0~7 |
| `0x5015` | `0x01` | On_Off | VAR | UNSIGNED16 | rwr | `1` | 否 | 0~1 |
| `0x5015` | `0x02` | Operating_Mode | VAR | UNSIGNED16 | rw | `0` | 否 | 0~4 |
| `0x5015` | `0x03` | Ena_Delay | VAR | UNSIGNED16 | rw | `500` | 否 | 0~500 |
| `0x5015` | `0x04` | Res_Delay | VAR | UNSIGNED16 | rw | `0` | 否 | 0~500 |
| `0x5015` | `0x05` | Res_Type | VAR | UNSIGNED16 | rw | `0` | 否 | 0~1 |
| `0x5015` | `0x06` | Trigger_Conditions | VAR | UNSIGNED16 | rw | `3241` | 否 | 0~3300 |
| `0x5015` | `0x07` | Safer_Off | VAR | UNSIGNED16 | rw | `0` | 否 | 0~1 |
| `0x5016` | - | Servo_Err_IGBTLineOff | RECORD |  |  | `` |  |  |
| `0x5016` | `0x00` | Number of Entries | VAR | UNSIGNED8 | ro | `7` | 否 | 0~7 |
| `0x5016` | `0x01` | On_Off | VAR | UNSIGNED16 | rwr | `1` | 否 | 0~1 |
| `0x5016` | `0x02` | Operating_Mode | VAR | UNSIGNED16 | rw | `2` | 否 | 0~4 |
| `0x5016` | `0x03` | Ena_Delay | VAR | UNSIGNED16 | rw | `200` | 否 | 0~500 |
| `0x5016` | `0x04` | Res_Delay | VAR | UNSIGNED16 | rw | `0` | 否 | 0~500 |
| `0x5016` | `0x05` | Res_Type | VAR | UNSIGNED16 | rw | `0` | 否 | 0~1 |
| `0x5016` | `0x06` | Trigger_Conditions | VAR | UNSIGNED16 | rw | `350` | 否 | 0~350 |
| `0x5016` | `0x07` | Safer_Off | VAR | UNSIGNED16 | rw | `1` | 否 | 0~1 |
| `0x5017` | - | Servo_Err_MotoLineOff | RECORD |  |  | `` |  |  |
| `0x5017` | `0x00` | Number of Entries | VAR | UNSIGNED8 | ro | `7` | 否 | 0~7 |
| `0x5017` | `0x01` | On_Off | VAR | UNSIGNED16 | rwr | `1` | 否 | 0~1 |
| `0x5017` | `0x02` | Operating_Mode | VAR | UNSIGNED16 | rw | `2` | 否 | 0~4 |
| `0x5017` | `0x03` | Ena_Delay | VAR | UNSIGNED16 | rw | `200` | 否 | 0~500 |
| `0x5017` | `0x04` | Res_Delay | VAR | UNSIGNED16 | rw | `0` | 否 | 0~500 |
| `0x5017` | `0x05` | Res_Type | VAR | UNSIGNED16 | rw | `0` | 否 | 0~1 |
| `0x5017` | `0x06` | Trigger_Conditions | VAR | UNSIGNED16 | rw | `350` | 否 | 0~350 |
| `0x5017` | `0x07` | Safer_Off | VAR | UNSIGNED16 | rw | `1` | 否 | 0~1 |
| `0x5018` | - | Servo_Err_ChargerComErr | RECORD |  |  | `` |  |  |
| `0x5018` | `0x00` | Number of Entries | VAR | UNSIGNED8 | ro | `7` | 否 | 0~7 |
| `0x5018` | `0x01` | On_Off | VAR | UNSIGNED16 | rwr | `1` | 否 | 0~1 |
| `0x5018` | `0x02` | Operating_Mode | VAR | UNSIGNED16 | rw | `2` | 否 | 0~4 |
| `0x5018` | `0x03` | Ena_Delay | VAR | UNSIGNED16 | rw | `200` | 否 | 0~500 |
| `0x5018` | `0x04` | Res_Delay | VAR | UNSIGNED16 | rw | `0` | 否 | 0~500 |
| `0x5018` | `0x05` | Res_Type | VAR | UNSIGNED16 | rw | `0` | 否 | 0~1 |
| `0x5018` | `0x06` | Trigger_Conditions | VAR | UNSIGNED16 | rw | `0` | 否 | 0~0 |
| `0x5018` | `0x07` | Safer_Off | VAR | UNSIGNED16 | rw | `0` | 否 | 0~1 |
| `0x5019` | - | Servo_Err_NULL1 | RECORD |  |  | `` |  |  |
| `0x5019` | `0x00` | Number of Entries | VAR | UNSIGNED8 | ro | `7` | 否 | 0~7 |
| `0x5019` | `0x01` | On_Off | VAR | UNSIGNED16 | rwr | `1` | 否 | 0~1 |
| `0x5019` | `0x02` | Operating_Mode | VAR | UNSIGNED16 | rw | `0` | 否 | 0~4 |
| `0x5019` | `0x03` | Ena_Delay | VAR | UNSIGNED16 | rw | `0` | 否 |  |
| `0x5019` | `0x04` | Res_Delay | VAR | UNSIGNED16 | rw | `0` | 否 |  |
| `0x5019` | `0x05` | Res_Type | VAR | UNSIGNED16 | rw | `1` | 否 |  |
| `0x5019` | `0x06` | Trigger_Conditions | VAR | UNSIGNED16 | rw | `0` | 否 |  |
| `0x5019` | `0x07` | Safer_Off | VAR | UNSIGNED16 | rw | `0` | 否 |  |
| `0x501A` | - | Servo_Err_NULL2 | RECORD |  |  | `` |  |  |
| `0x501A` | `0x00` | Number of Entries | VAR | UNSIGNED8 | ro | `7` | 否 | ~7 |
| `0x501A` | `0x01` | On_Off | VAR | UNSIGNED16 | rwr | `1` | 否 |  |
| `0x501A` | `0x02` | Operating_Mode | VAR | UNSIGNED16 | rw | `0` | 否 |  |
| `0x501A` | `0x03` | Ena_Delay | VAR | UNSIGNED16 | rw | `0` | 否 |  |
| `0x501A` | `0x04` | Res_Delay | VAR | UNSIGNED16 | rw | `0` | 否 |  |
| `0x501A` | `0x05` | Res_Type | VAR | UNSIGNED16 | rw | `1` | 否 |  |
| `0x501A` | `0x06` | Trigger_Conditions | VAR | UNSIGNED16 | rw | `0` | 否 |  |
| `0x501A` | `0x07` | Safer_Off | VAR | UNSIGNED16 | rw | `0` | 否 |  |
| `0x501B` | - | Servo_Err_NULL3 | RECORD |  |  | `` |  |  |
| `0x501B` | `0x00` | Number of Entries | VAR | UNSIGNED8 | ro | `7` | 否 | ~7 |
| `0x501B` | `0x01` | On_Off | VAR | UNSIGNED16 | rwr | `1` | 否 |  |
| `0x501B` | `0x02` | Operating_Mode | VAR | UNSIGNED16 | rw | `0` | 否 |  |
| `0x501B` | `0x03` | Ena_Delay | VAR | UNSIGNED16 | rw | `0` | 否 |  |
| `0x501B` | `0x04` | Res_Delay | VAR | UNSIGNED16 | rw | `0` | 否 |  |
| `0x501B` | `0x05` | Res_Type | VAR | UNSIGNED16 | rw | `1` | 否 |  |
| `0x501B` | `0x06` | Trigger_Conditions | VAR | UNSIGNED16 | rw | `0` | 否 |  |
| `0x501B` | `0x07` | Safer_Off | VAR | UNSIGNED16 | rw | `0` | 否 |  |
| `0x501C` | - | Servo_Err_NULL4 | RECORD |  |  | `` |  |  |
| `0x501C` | `0x00` | Number of Entries | VAR | UNSIGNED8 | wo | `7` | 否 | ~7 |
| `0x501C` | `0x01` | On_Off | VAR | UNSIGNED16 | rwr | `1` | 否 |  |
| `0x501C` | `0x02` | Operating_Mode | VAR | UNSIGNED16 | rw | `0` | 否 |  |
| `0x501C` | `0x03` | Ena_Delay | VAR | UNSIGNED16 | rw | `0` | 否 |  |
| `0x501C` | `0x04` | Res_Delay | VAR | UNSIGNED16 | rw | `0` | 否 |  |
| `0x501C` | `0x05` | Res_Type | VAR | UNSIGNED16 | rw | `1` | 否 |  |
| `0x501C` | `0x06` | Trigger_Conditions | VAR | UNSIGNED16 | rw | `0` | 否 |  |
| `0x501C` | `0x07` | Safer_Off | VAR | UNSIGNED16 | rw | `0` | 否 |  |
| `0x501D` | - | Servo_Err_NULL5 | RECORD |  |  | `` |  |  |
| `0x501D` | `0x00` | Number of Entries | VAR | UNSIGNED8 | ro | `7` | 否 | ~7 |
| `0x501D` | `0x01` | On_Off | VAR | UNSIGNED16 | rwr | `1` | 否 |  |
| `0x501D` | `0x02` | Operating_Mode | VAR | UNSIGNED16 | rw | `0` | 否 |  |
| `0x501D` | `0x03` | Ena_Delay | VAR | UNSIGNED16 | rw | `0` | 否 |  |
| `0x501D` | `0x04` | Res_Delay | VAR | UNSIGNED16 | rw | `0` | 否 |  |
| `0x501D` | `0x05` | Res_Type | VAR | UNSIGNED16 | rw | `1` | 否 |  |
| `0x501D` | `0x06` | Trigger_Conditions | VAR | UNSIGNED16 | rw | `0` | 否 |  |
| `0x501D` | `0x07` | Safer_Off | VAR | UNSIGNED16 | rw | `0` | 否 |  |
| `0x501E` | - | Servo_Err_NULL6 | RECORD |  |  | `` |  |  |
| `0x501E` | `0x00` | Number of Entries | VAR | UNSIGNED8 | ro | `7` | 否 | ~7 |
| `0x501E` | `0x01` | On_Off | VAR | UNSIGNED16 | rwr | `1` | 否 |  |
| `0x501E` | `0x02` | Operating_Mode | VAR | UNSIGNED16 | rw | `0` | 否 |  |
| `0x501E` | `0x03` | Ena_Delay | VAR | UNSIGNED16 | rw | `0` | 否 |  |
| `0x501E` | `0x04` | Res_Delay | VAR | UNSIGNED16 | rw | `0` | 否 |  |
| `0x501E` | `0x05` | Res_Type | VAR | UNSIGNED16 | rw | `1` | 否 |  |
| `0x501E` | `0x06` | Trigger_Conditions | VAR | UNSIGNED16 | rw | `0` | 否 |  |
| `0x501E` | `0x07` | Safer_Off | VAR | UNSIGNED16 | rw | `0` | 否 |  |
| `0x501F` | - | Servo_Err_NULL7 | RECORD |  |  | `` |  |  |
| `0x501F` | `0x00` | Number of Entries | VAR | UNSIGNED8 | ro | `7` | 否 | ~7 |
| `0x501F` | `0x01` | On_Off | VAR | UNSIGNED16 | rwr | `1` | 否 |  |
| `0x501F` | `0x02` | Operating_Mode | VAR | UNSIGNED16 | rw | `0` | 否 |  |
| `0x501F` | `0x03` | Ena_Delay | VAR | UNSIGNED16 | rw | `0` | 否 |  |
| `0x501F` | `0x04` | Res_Delay | VAR | UNSIGNED16 | rw | `0` | 否 |  |
| `0x501F` | `0x05` | Res_Type | VAR | UNSIGNED16 | rw | `1` | 否 |  |
| `0x501F` | `0x06` | Trigger_Conditions | VAR | UNSIGNED16 | rw | `0` | 否 |  |
| `0x501F` | `0x07` | Safer_Off | VAR | UNSIGNED16 | rw | `0` | 否 |  |
| `0x5020` | - | Charger_Err_Total | RECORD |  |  | `` |  |  |
| `0x5020` | `0x00` | Number of Entries | VAR | UNSIGNED8 | ro | `7` | 否 | 0~7 |
| `0x5020` | `0x01` | On_Off | VAR | UNSIGNED16 | rwr | `1` | 否 | 0~1 |
| `0x5020` | `0x02` | Operating_Mode | VAR | UNSIGNED16 | rw | `3` | 否 | 0~4 |
| `0x5020` | `0x03` | Ena_Delay | VAR | UNSIGNED16 | rw | `1000` | 否 | 0~3000 |
| `0x5020` | `0x04` | Res_Delay | VAR | UNSIGNED16 | rw | `1000` | 否 | 0~3000 |
| `0x5020` | `0x05` | Res_Type | VAR | UNSIGNED16 | rw | `1` | 否 | 0~1 |
| `0x5020` | `0x06` | Trigger_Conditions | VAR | UNSIGNED16 | rw | `0` | 否 | 0~0 |
| `0x5020` | `0x07` | Safer_Off | VAR | UNSIGNED16 | rw | `0` | 否 | 0~1 |
| `0x5021` | - | Charger_Err_SoftOverVol | RECORD |  |  | `` |  |  |
| `0x5021` | `0x00` | Number of Entries | VAR | UNSIGNED8 | ro | `7` | 否 | 0~7 |
| `0x5021` | `0x01` | On_Off | VAR | UNSIGNED16 | rwr | `1` | 否 | 0~1 |
| `0x5021` | `0x02` | Operating_Mode | VAR | UNSIGNED16 | rw | `3` | 否 | 0~4 |
| `0x5021` | `0x03` | Ena_Delay | VAR | UNSIGNED16 | rw | `0` | 否 | 0~500 |
| `0x5021` | `0x04` | Res_Delay | VAR | UNSIGNED16 | rw | `0` | 否 | 0~500 |
| `0x5021` | `0x05` | Res_Type | VAR | UNSIGNED16 | rw | `1` | 否 | 0~1 |
| `0x5021` | `0x06` | Trigger_Conditions | VAR | UNSIGNED16 | rw | `460` | 否 | 400~500 |
| `0x5021` | `0x07` | Safer_Off | VAR | UNSIGNED16 | rw | `0` | 否 | 0~1 |
| `0x5022` | - | Charger_Err_SoftOverCurrent | RECORD |  |  | `` |  |  |
| `0x5022` | `0x00` | Number of Entries | VAR | UNSIGNED8 | ro | `7` | 否 | 0~7 |
| `0x5022` | `0x01` | On_Off | VAR | UNSIGNED16 | rwr | `1` | 否 | 0~1 |
| `0x5022` | `0x02` | Operating_Mode | VAR | UNSIGNED16 | rw | `3` | 否 | 0~4 |
| `0x5022` | `0x03` | Ena_Delay | VAR | UNSIGNED16 | rw | `100` | 否 | 0~500 |
| `0x5022` | `0x04` | Res_Delay | VAR | UNSIGNED16 | rw | `0` | 否 | 0~500 |
| `0x5022` | `0x05` | Res_Type | VAR | UNSIGNED16 | rw | `1` | 否 | 0~1 |
| `0x5022` | `0x06` | Trigger_Conditions | VAR | UNSIGNED16 | rw | `350` | 否 | 0~350 |
| `0x5022` | `0x07` | Safer_Off | VAR | UNSIGNED16 | rw | `0` | 否 | 0~1 |
| `0x5023` | - | Charger_Err_ShortCircuit | RECORD |  |  | `` |  |  |
| `0x5023` | `0x00` | Number of Entries | VAR | UNSIGNED8 | ro | `7` | 否 | 0~7 |
| `0x5023` | `0x01` | On_Off | VAR | UNSIGNED16 | rwr | `1` | 否 | 0~1 |
| `0x5023` | `0x02` | Operating_Mode | VAR | UNSIGNED16 | rw | `3` | 否 | 0~4 |
| `0x5023` | `0x03` | Ena_Delay | VAR | UNSIGNED16 | rw | `300` | 否 | 0~500 |
| `0x5023` | `0x04` | Res_Delay | VAR | UNSIGNED16 | rw | `0` | 否 | 0~500 |
| `0x5023` | `0x05` | Res_Type | VAR | UNSIGNED16 | rw | `1` | 否 | 0~1 |
| `0x5023` | `0x06` | Trigger_Conditions | VAR | UNSIGNED16 | rw | `50` | 否 | 0~0 |
| `0x5023` | `0x07` | Safer_Off | VAR | UNSIGNED16 | rw | `0` | 否 | 0~1 |
| `0x5024` | - | Charger_Err_BrokenCircuit | RECORD |  |  | `` |  |  |
| `0x5024` | `0x00` | Number of Entries | VAR | UNSIGNED8 | ro | `7` | 否 | 0~7 |
| `0x5024` | `0x01` | On_Off | VAR | UNSIGNED16 | rwr | `1` | 否 | 0~1 |
| `0x5024` | `0x02` | Operating_Mode | VAR | UNSIGNED16 | rw | `3` | 否 | 0~4 |
| `0x5024` | `0x03` | Ena_Delay | VAR | UNSIGNED16 | rw | `300` | 否 | 0~500 |
| `0x5024` | `0x04` | Res_Delay | VAR | UNSIGNED16 | rw | `0` | 否 | 0~500 |
| `0x5024` | `0x05` | Res_Type | VAR | UNSIGNED16 | rw | `1` | 否 | 0~1 |
| `0x5024` | `0x06` | Trigger_Conditions | VAR | UNSIGNED16 | rw | `20` | 否 | 0~100 |
| `0x5024` | `0x07` | Safer_Off | VAR | UNSIGNED16 | rw | `0` | 否 | 0~1 |
| `0x5025` | - | Charger_Err_DYErr | RECORD |  |  | `` |  |  |
| `0x5025` | `0x00` | Number of Entries | VAR | UNSIGNED8 | ro | `7` | 否 | 0~7 |
| `0x5025` | `0x01` | On_Off | VAR | UNSIGNED16 | rwr | `1` | 否 | 0~1 |
| `0x5025` | `0x02` | Operating_Mode | VAR | UNSIGNED16 | rw | `3` | 否 | 0~4 |
| `0x5025` | `0x03` | Ena_Delay | VAR | UNSIGNED16 | rw | `0` | 否 | 0~500 |
| `0x5025` | `0x04` | Res_Delay | VAR | UNSIGNED16 | rw | `0` | 否 | 0~500 |
| `0x5025` | `0x05` | Res_Type | VAR | UNSIGNED16 | rw | `1` | 否 | 0~1 |
| `0x5025` | `0x06` | Trigger_Conditions | VAR | UNSIGNED16 | rw | `16382` | 否 | 0~0 |
| `0x5025` | `0x07` | Safer_Off | VAR | UNSIGNED16 | rw | `0` | 否 | 0~1 |
| `0x5026` | - | Charger_Err_LowVol | RECORD |  |  | `` |  |  |
| `0x5026` | `0x00` | Number of Entries | VAR | UNSIGNED8 | ro | `7` | 否 | 0~7 |
| `0x5026` | `0x01` | On_Off | VAR | UNSIGNED16 | rwr | `1` | 否 | 0~1 |
| `0x5026` | `0x02` | Operating_Mode | VAR | UNSIGNED16 | rw | `3` | 否 | 0~4 |
| `0x5026` | `0x03` | Ena_Delay | VAR | UNSIGNED16 | rw | `200` | 否 | 0~500 |
| `0x5026` | `0x04` | Res_Delay | VAR | UNSIGNED16 | rw | `0` | 否 | 0~500 |
| `0x5026` | `0x05` | Res_Type | VAR | UNSIGNED16 | rw | `1` | 否 | 0~1 |
| `0x5026` | `0x06` | Trigger_Conditions | VAR | UNSIGNED16 | rw | `460` | 否 | 0~470 |
| `0x5026` | `0x07` | Safer_Off | VAR | UNSIGNED16 | rw | `0` | 否 | 0~1 |
| `0x5027` | - | Charger_Err_IGBTOverTemper | RECORD |  |  | `` |  |  |
| `0x5027` | `0x00` | Number of Entries | VAR | UNSIGNED8 | ro | `7` | 否 | 0~7 |
| `0x5027` | `0x01` | On_Off | VAR | UNSIGNED16 | rwr | `1` | 否 | 0~1 |
| `0x5027` | `0x02` | Operating_Mode | VAR | UNSIGNED16 | rw | `3` | 否 | 0~4 |
| `0x5027` | `0x03` | Ena_Delay | VAR | UNSIGNED16 | rw | `1` | 否 | 0~500 |
| `0x5027` | `0x04` | Res_Delay | VAR | UNSIGNED16 | rw | `0` | 否 | 0~500 |
| `0x5027` | `0x05` | Res_Type | VAR | UNSIGNED16 | rw | `0` | 否 | 0~1 |
| `0x5027` | `0x06` | Trigger_Conditions | VAR | UNSIGNED16 | rw | `90` | 否 | 0~100 |
| `0x5027` | `0x07` | Safer_Off | VAR | UNSIGNED16 | rw | `0` | 否 | 0~1 |
| `0x5028` | - | Charger_Err_HardOverVol | RECORD |  |  | `` |  |  |
| `0x5028` | `0x00` | Number of Entries | VAR | UNSIGNED8 | ro | `7` | 否 | 0~7 |
| `0x5028` | `0x01` | On_Off | VAR | UNSIGNED16 | rwr | `1` | 否 | 0~1 |
| `0x5028` | `0x02` | Operating_Mode | VAR | UNSIGNED16 | rw | `3` | 否 | 0~4 |
| `0x5028` | `0x03` | Ena_Delay | VAR | UNSIGNED16 | rw | `0` | 否 | 0~500 |
| `0x5028` | `0x04` | Res_Delay | VAR | UNSIGNED16 | rw | `0` | 否 | 0~500 |
| `0x5028` | `0x05` | Res_Type | VAR | UNSIGNED16 | rw | `1` | 否 | 0~1 |
| `0x5028` | `0x06` | Trigger_Conditions | VAR | UNSIGNED16 | rw | `470` | 否 | 0~500 |
| `0x5028` | `0x07` | Safer_Off | VAR | UNSIGNED16 | rw | `0` | 否 | 0~1 |
| `0x5029` | - | Charger_Err_HardOverCurrent | RECORD |  |  | `` |  |  |
| `0x5029` | `0x00` | Number of Entries | VAR | UNSIGNED8 | ro | `7` | 否 | 0~7 |
| `0x5029` | `0x01` | On_Off | VAR | UNSIGNED16 | rwr | `1` | 否 | 0~1 |
| `0x5029` | `0x02` | Operating_Mode | VAR | UNSIGNED16 | rw | `3` | 否 | 0~4 |
| `0x5029` | `0x03` | Ena_Delay | VAR | UNSIGNED16 | rw | `100` | 否 | 0~500 |
| `0x5029` | `0x04` | Res_Delay | VAR | UNSIGNED16 | rw | `0` | 否 | 0~500 |
| `0x5029` | `0x05` | Res_Type | VAR | UNSIGNED16 | rw | `1` | 否 | 0~1 |
| `0x5029` | `0x06` | Trigger_Conditions | VAR | UNSIGNED16 | rw | `5` | 否 | 0~10 |
| `0x5029` | `0x07` | Safer_Off | VAR | UNSIGNED16 | rw | `0` | 否 | 0~1 |
| `0x5030` | - | Charger_Err_HardOverCurrent1 | RECORD |  |  | `` |  |  |
| `0x5030` | `0x00` | Number of Entries | VAR | UNSIGNED8 | ro | `7` | 否 | 0~7 |
| `0x5030` | `0x01` | On_Off | VAR | UNSIGNED16 | rwr | `1` | 否 | 0~1 |
| `0x5030` | `0x02` | Operating_Mode | VAR | UNSIGNED16 | rw | `3` | 否 | 0~4 |
| `0x5030` | `0x03` | Ena_Delay | VAR | UNSIGNED16 | rw | `0` | 否 | 0~500 |
| `0x5030` | `0x04` | Res_Delay | VAR | UNSIGNED16 | rw | `0` | 否 | 0~500 |
| `0x5030` | `0x05` | Res_Type | VAR | UNSIGNED16 | rw | `0` | 否 | 0~1 |
| `0x5030` | `0x06` | Trigger_Conditions | VAR | UNSIGNED16 | rw | `10` | 否 | 0~0 |
| `0x5030` | `0x07` | Safer_Off | VAR | UNSIGNED16 | rw | `1` | 否 | 0~1 |
| `0x5031` | - | Charger_Err_OverVol | RECORD |  |  | `` |  |  |
| `0x5031` | `0x00` | Number of Entries | VAR | UNSIGNED8 | ro | `7` | 否 | 0~7 |
| `0x5031` | `0x01` | On_Off | VAR | UNSIGNED16 | rwr | `1` | 否 | 0~1 |
| `0x5031` | `0x02` | Operating_Mode | VAR | UNSIGNED16 | rw | `3` | 否 | 0~4 |
| `0x5031` | `0x03` | Ena_Delay | VAR | UNSIGNED16 | rw | `100` | 否 | 0~500 |
| `0x5031` | `0x04` | Res_Delay | VAR | UNSIGNED16 | rw | `0` | 否 | 0~500 |
| `0x5031` | `0x05` | Res_Type | VAR | UNSIGNED16 | rw | `0` | 否 | 0~1 |
| `0x5031` | `0x06` | Trigger_Conditions | VAR | UNSIGNED16 | rw | `780` | 否 | 0~1000 |
| `0x5031` | `0x07` | Safer_Off | VAR | UNSIGNED16 | rw | `0` | 否 | 0~1 |
