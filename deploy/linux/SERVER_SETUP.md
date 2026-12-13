# 服务器接入 Git（首次执行一次）

当前服务器的 `/opt/SPOT` 是压缩包解压的，没有 `.git`。执行下面步骤后，
以后更新只需 `git pull` + 重启服务。

## 1. 关联到 Git 仓库

```bash
cd /opt/SPOT

# 初始化并抓取远程
git init
git remote add origin https://github.com/chdliulong-svg/SEW-Pitch-Buffer-Tool.git
git fetch origin main

# 分支改名为 main（git init 默认建 master）
git branch -M main

# 让代码文件对齐新仓库；只检出明确列出的路径，不碰本地配置和数据
git checkout origin/main -- .gitattributes .gitignore README.md \
    deploy resources/mappings/X3.default.json requirements-web.txt

# 设置跟踪关系，之后才能直接 git pull
git branch --set-upstream-to=origin/main main
```

> 注意：第一次 `git fetch` 若因网络超时失败，重跑一次即可，后面的命令依赖它成功。

## 2. 确认本地配置未被纳入版本控制

```bash
git status --short
```

正常应**完全为空**。至少**不能出现**以下文件（它们必须被 `.gitignore` 忽略）：

- `deploy/linux/.env`
- `resources/mappings/X3.json`（你在 `/config` 改过的配置）
- `output/`（上传的文件）
- `.venv/`、`resources/bit_tables.json`、`resources/vendor_faults.json`

如果 `git status` 里出现了这些文件，说明 `.gitignore` 没生效，先别继续，检查原因。

## 3. 以后更新

```bash
cd /opt/SPOT
git pull
sudo systemctl restart spot
curl http://127.0.0.1:8080/api/health
```

就这么两步：拉代码 + 重启。你的密码、配置、上传数据都不会被动。

## 4. 版本回退（万一更新出问题）

```bash
cd /opt/SPOT
git log --oneline -5          # 找到上一个好的提交号
git checkout <提交号> -- .    # 回退文件到那个版本
sudo systemctl restart spot
```

想回到最新：`git checkout main -- . && sudo systemctl restart spot`。
