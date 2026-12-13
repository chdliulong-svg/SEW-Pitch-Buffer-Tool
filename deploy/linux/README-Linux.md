# SPOT Web 版 Linux 部署指南

本目录提供把 SPOT 作为 **Web 服务器**部署到 Linux 所需的全部文件。
前端、后端、解码内核、前端依赖（Plotly）都在项目里，**不依赖 CDN、不依赖 Windows 组件**。

---

## 一、部署前须知（重要）

| 项 | 说明 |
|---|---|
| Python 版本 | **≥ 3.10**（源码用了 `str | None` 等新语法） |
| 运行模式 | **单进程单 worker**。会话状态存在进程内存里，开多个 worker / 多个实例会导致上传后会话丢失 |
| 默认端口 | `8080`，直接对外监听 `0.0.0.0`（浏览器访问 `http://服务器IP:8080/`） |
| 默认密码 | `1234`（在 `deploy/linux/.env` 里改，对外开放时建议换成强密码） |
| 上传上限 | 单文件 200 MB（`web_app.py` 的 `MAX_UPLOAD_MB`）；若走 nginx 反代需放宽到 ≥ 210m |
| nginx | **可选**，默认不用。需要域名 / HTTPS 时再按第 5 步配置 |
| 可写目录 | `output/`、`resources/`、登录凭证目录（默认 `~/.local/share/SPOT`） |
| 不要设置 | `PITCH_DESKTOP_MODE=1` —— 该变量会**关闭登录鉴权**，仅限 Windows 桌面版 sidecar 使用 |

部署目录建议固定为 `/opt/spot`（下面的 systemd unit 与脚本默认按这个路径写，安装脚本会自动替换成你的实际路径）。

---

## 二、快速部署（systemd，8080 直接对外）

### 1. 上传源码到服务器

把项目源码（含 `src/`、`web/`、`resources/`、`samples/`、`deploy/`）放到 `/opt/spot`，
不需要带上 `.venv/`、`build/`、`dist/`、`electron/node_modules/` 这些本机产物。

```bash
# 例如从本机打包上传（在 Windows 上执行）
# 用 7z / tar 打包后 scp 到服务器并解压到 /opt/spot
```

### 2. 安装系统依赖

```bash
# Ubuntu / Debian
sudo apt update
sudo apt install -y python3 python3-venv python3-pip curl

# CentOS / Rocky / Alma
sudo dnf install -y python3 python3-pip curl
```

**本地开发用的是 Python 3.12.9**，服务器建议装同一版本，避免行为差异。
Ubuntu 20.04 自带 3.8，需先装新版。推荐用官方源码 + 国内镜像编译，
不依赖 PPA（很多内网访问不了 `ppa.launchpad.net`）：

```bash
# 1) 编译依赖
sudo apt install -y build-essential wget libssl-dev zlib1g-dev libncurses5-dev \
    libbz2-dev libreadline-dev libsqlite3-dev libffi-dev liblzma-dev

# 2) 下载源码（华为云镜像，国内可达）
cd /tmp
wget https://mirrors.huaweicloud.com/python/3.12.9/Python-3.12.9.tgz
tar -xzf Python-3.12.9.tgz
cd Python-3.12.9

# 3) 编译安装到 /opt/python312（altinstall 不覆盖系统 python3）
./configure --prefix=/opt/python312 --enable-optimizations
make -j$(nproc)
sudo make altinstall

# 4) 验证
/opt/python312/bin/python3.12 --version
```

备选：若能访问 PPA，也可用 deadsnakes：

```bash
sudo apt install -y software-properties-common
sudo add-apt-repository -y ppa:deadsnakes/ppa
sudo apt update
sudo apt install -y python3.12 python3.12-venv python3.12-distutils
python3.12 --version
```

### 3. 一键安装

```bash
cd /opt/spot
sudo bash deploy/linux/install.sh
```

系统 `python3` 版本低于 3.10 但已装好 3.12 时，用环境变量指定解释器：

```bash
# 源码编译装法的路径
sudo PYTHON=/opt/python312/bin/python3.12 bash deploy/linux/install.sh

# 若用 deadsnakes / 系统已可直接调用 python3.12
sudo PYTHON=python3.12 bash deploy/linux/install.sh
```

脚本会用这个解释器创建 `.venv`，后续 systemd / `start.sh` 都走 `.venv/bin/python`，不受系统默认版本影响。

**Python 依赖全部走阿里云镜像**：安装脚本用 `-i https://mirrors.aliyun.com/pypi/simple/` 下载
`requirements-web.txt` 里的包，并在 `.venv/pip.conf` 里写死该源，之后在虚拟环境中手动
`pip install` 也会自动走阿里云，不访问 pypi.org。需要换源时改 `.venv/pip.conf` 即可。

脚本会依次完成：

1. 检查 Python ≥ 3.10
2. 建 `spot` 系统用户（home 为 `/var/lib/spot`）
3. 建 `.venv` 并安装 `requirements-web.txt` 里的 5 个依赖
4. 建 `output/`、`resources/mappings/`、`/var/lib/spot/auth/` 并授权
5. 从 `.env.example` 生成 `.env`，登录密码默认 `1234`
6. 生成 systemd unit（自动把示例路径 `/opt/spot` 替换为实际路径）

如需修改密码（默认 1234，对外开放时建议改强密码）：

```bash
sudo vi /opt/spot/deploy/linux/.env
# PITCH_AUTH_PASSWORD=你的强密码
sudo systemctl restart spot
```

### 4. 启动并验证

```bash
sudo systemctl enable --now spot
sudo systemctl status spot

# 确认后端正常（commit 字段显示当前 Git 提交号）
curl http://127.0.0.1:8080/api/health
# 期望：{"ok":true,"name":"SPOT","version":"v2.5.0","commit":"ac24720",...}

# 若启用了 ufw，放行 8080
sudo ufw allow 8080/tcp
```

**云服务器还需在控制台安全组放行 8080 端口。**

浏览器访问 `http://服务器IP:8080/`，用默认密码 `1234` 登录。

### 5.（可选）配置 nginx 反向代理

只有当需要用 **80/443 端口 + 域名/HTTPS** 访问时才做这一步。默认 8080 直接对外，
无需 nginx。若配置 nginx，请把 `spot.service` 的监听改回 `127.0.0.1` 并重启：

```bash
sudo sed -i 's|--host 0.0.0.0 --port 8080|--host 127.0.0.1 --port 8080|' /etc/systemd/system/spot.service
sudo systemctl daemon-reload && sudo systemctl restart spot

sudo apt install -y nginx
sudo cp /opt/spot/deploy/linux/nginx-spot.conf /etc/nginx/conf.d/spot.conf
sudo rm -f /etc/nginx/sites-enabled/default    # 关键：删掉默认站点，否则访问到的是 nginx 欢迎页
sudo nginx -t && sudo systemctl enable --now nginx

# 验证：应返回 302（跳转 /login）或含 SPOT 的页面，而不是 nginx 欢迎页
curl -sI http://127.0.0.1/ | head -5
```

配置里 `listen 80 default_server; server_name _;` 匹配任意域名/IP；有域名时把
`server_name` 改成你的域名即可，后端 `127.0.0.1:8080` 与 `spot.service` 保持一致。

---

## 三、手动启动（不走 systemd，用于调试）

```bash
cd /opt/spot
cp deploy/linux/.env.example deploy/linux/.env   # 第一次需要
vi deploy/linux/.env                              # 改密码

# 前台运行（Ctrl+C 停止）
./deploy/linux/start.sh
```

`start.sh` 会读取 `.env`，并把 `SPOT_HOST` / `SPOT_PORT` 传给后端。

---

## 四、目录与文件说明

| 文件 | 用途 |
|---|---|
| `requirements-web.txt` | 纯 Web 服务端依赖（5 个包，不含 PySide6 / pyqtgraph / webview） |
| `.env.example` | 环境变量样例，含全部可选项与说明 |
| `.env` | 实际生效配置（安装脚本生成，**含明文密码，勿提交 git**） |
| `start.sh` | 前台启动脚本，读取 `.env` |
| `install.sh` | 一键安装脚本 |
| `spot.service` | systemd unit 模板，安装脚本会自动替换路径 |
| `nginx-spot.conf` | nginx 反代示例，含 210m 上传上限与流式响应设置 |

代码中已内置前端 Plotly：`web/static/vendor/plotly.min.js`，无需外网。

---

## 五、升级

```bash
sudo systemctl stop spot
# 覆盖 src/ web/ resources/ samples/ 下的文件（保留 output/ 与 resources/mappings/ 中用户改过的配置）
sudo systemctl start spot
curl http://127.0.0.1:8080/api/health
```

注意：`resources/mappings/*.json`、`resources/bit_tables.json`、`resources/vendor_faults.json`
是**用户可改配置**，升级时不要直接覆盖；升级前先备份。

---

## 六、备份

需要备份的内容：

```bash
# 用户配置 + 上传的临时文件（后者可按需跳过）
tar czf spot-data-$(date +%F).tar.gz \
    -C /opt/spot resources/mappings resources/bit_tables.json resources/vendor_faults.json output \
    /var/lib/spot/auth
```

源代码重新部署即可，不必备份 `.venv/`。

---

## 七、常见问题

**1. 浏览器打不开 `http://服务器IP:8080/`**
按顺序排查：
```bash
sudo systemctl status spot                    # 服务是否 running
sudo ss -tlnp | grep 8080                     # 是否有 0.0.0.0:8080 监听
curl http://127.0.0.1:8080/api/health         # 本机能否访问
sudo ufw status                               # 防火墙是否放行 8080
```
云服务器还要检查控制台安全组是否放行 8080。
前端 CSS/JS 都在 `/static/` 下，由 FastAPI 的 StaticFiles 提供。

**1b.（走 nginx 时）访问到 nginx 欢迎页**
说明默认站点还在：`sudo rm -f /etc/nginx/sites-enabled/default && sudo systemctl reload nginx`。

**2. 上传提示 413 Request Entity Too Large**
nginx 的 `client_max_body_size` 没改，改成 `210m` 并 reload。

**3. 上传后页面看不到信号 / 会话丢失**
多半是起了多个 worker 或多个实例。SPOT 会话在进程内存，必须单实例；
确认 `spot.service` 的 ExecStart 没有 `--workers`。

**4. 不需要密码就能进**
检查环境变量里是否误设了 `PITCH_DESKTOP_MODE=1`，有的话删掉并重启。

**5. 版本徽标后没有 Git 提交号**
部署包若不含 `.git`，自动解析会失败。在 `.env` 里指定 `SPOT_COMMIT=xxxxxxx` 后重启即可。
提交号同时出现在 `/api/health` 的 `commit` 字段。

**6. systemd 报权限错误（Permission denied）**
确认 `output/`、`resources/`、`/var/lib/spot/` 属主是 `spot`，
且 `spot.service` 的 `ReadWritePaths` 覆盖了实际部署路径（安装脚本已自动替换）。

---

## 八、安全建议

- 默认密码是 `1234`，若服务对外网开放，请务必改 `PITCH_AUTH_PASSWORD` 为强密码，
  或限制来源 IP（防火墙 / VPN）。
- 需要 HTTPS 时，按第 5 步用 nginx + Let's Encrypt，配置见 `nginx-spot.conf` 底部注释。
- `.env` 含明文密码，权限保持 `640`，属主 `spot:spot`，且不要提交到 git。
