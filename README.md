# SPOT — SEW Pitch-buffer Observation Tool（Web 版）

CANopen 变桨系统 buffer 解密与信号分析工具。本仓库只保留 **Web 版部署所需文件**，
面向 Linux 服务器部署。

## 部署

完整步骤见 [`deploy/linux/README-Linux.md`](deploy/linux/README-Linux.md)。

简述：

```bash
# 首次部署
sudo bash deploy/linux/install.sh
sudo systemctl enable --now spot

# 日常更新（在服务器项目目录）
git pull
sudo systemctl restart spot
```

默认信息：

- 访问地址：`http://服务器IP:8080/`
- 登录密码：`1234`（在 `deploy/linux/.env` 修改；对外开放建议改强密码）
- Python：本地开发用 3.12.9，最低要求 3.10

## 更新机制

- 仓库只跟踪代码与默认模板；服务器本地生成的文件（`.env`、`output/`、
  `resources/mappings/*.json`、`resources/bit_tables.json`、
  `resources/vendor_faults.json`）全部被 `.gitignore` 忽略。
- 因此 `git pull` 只更新代码，**不会覆盖**你在 `/config` 页面改过的配置或已上传的数据。
- 首次部署时，`install.sh` 会把 `resources/mappings/X3.default.json` 复制为
  `X3.json`（若不存在）。

## 目录结构

```
src/                    Web 后端与解码内核
web/                    前端页面与静态资源（含本地 Plotly）
resources/decode.txt    解密映射表
resources/icons/        图标
resources/mappings/     X3.default.json（默认映射模板）
samples/                样本 .sec（样本通道校验用）
deploy/linux/           Linux 部署脚本与说明
```

## 常用命令

```bash
curl http://127.0.0.1:8080/api/health        # 健康检查
sudo systemctl status spot                    # 服务状态
sudo journalctl -u spot -f                    # 实时日志
```
