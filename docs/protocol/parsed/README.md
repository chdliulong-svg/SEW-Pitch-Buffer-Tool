# 通讯协议大模型可读知识库 (`parsed`)

本目录存放对 `通讯协议/` 下原始协议文件解析后的结构化产物，同时提供 **JSON**（供程序/工具检索与精确字段查询）与 **Markdown**（供大模型直接阅读上下文）两种格式。

## 文件清单

| 产物文件 | 对应源文件 | 格式说明 | 主要内容 |
|---|---|---|---|
| [FDJL-JS-056-V2_spec.md](FDJL-JS-056-V2_spec.md) | `FDJL-JS-056-V2_通讯规范模版 - DFD0427251_全平台_通用_风力发电机组变桨与主控通讯规范_CANopen_20251226.docx` | Markdown | 变桨与主控 CANopen 通讯规范全文（34 个章节、326 个段落、27 张表格） |
| [FDJL-JS-056-V2_spec.json](FDJL-JS-056-V2_spec.json) | 同上 | JSON | 按章节组织的结构化文档树（`sections`、`blocks`、`headers`、`rows`） |
| [SEPE_DriverG2_eds.md](SEPE_DriverG2_eds.md) | `SEPE_DriverG2_2026-0509 Add Rsv1-3.eds` | Markdown | 驱动器 EDS 对象字典摘要、默认 RPDO/TPDO 映射表与 222 个对象详情 |
| [SEPE_DriverG2_eds.json](SEPE_DriverG2_eds.json) | 同上 | JSON | 完整对象字典（含 `0x1000`~`0x6000`+、`sub_objects`、已解码的 `pdo_mapping_summary` 及数据类型名称） |

## 推荐给大模型的读取方式

- **直接上下文理解 / 问答**：优先读取 `.md` 文件（`FDJL-JS-056-V2_spec.md` 与 `SEPE_DriverG2_eds.md`）。
- **精确索引 / 位长 / 寄存器校验**：使用 `.json` 文件按对象索引（如 `"0x6040"`）或 `pdo_mapping_summary` 检索。
