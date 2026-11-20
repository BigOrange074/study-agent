# 连接服务器 & 让 Claude Code 直接操作服务器

## 第 0 步：配置 SSH 免密登录（所有方式的前提）

本机已经生成了 SSH 密钥 `~/.ssh/id_ed25519`。把公钥放到服务器上：

```bash
ssh-copy-id -i ~/.ssh/id_ed25519.pub 用户名@服务器IP
```

然后在 `~/.ssh/config` 里给服务器起一个别名（下面以 `agent-server` 为例）：

```
Host agent-server
  HostName 服务器IP或域名
  User 用户名
  Port 22
  IdentityFile ~/.ssh/id_ed25519
  ServerAliveInterval 60
```

验证：`ssh agent-server` 能不输密码直接登录就成功了。

> 不要把服务器密码或私钥发给 Claude，只用密钥认证。

## 方式 A（推荐）：在 Claude 桌面应用里新建 SSH 会话

Claude 桌面应用（Code 标签页）支持把整个会话直接跑在远程机器上：

1. 新建会话时，在位置选择器里添加一个 SSH 连接，主机填 `agent-server`（或 IP、用户名、密钥）。
2. 选择服务器上的项目目录（例如 `~/agent-project`）。
3. 在这个会话里，Claude 读文件、改文件、跑命令都**直接在服务器上**执行，和本地使用体验一样。

## 方式 B：在服务器上安装 Claude Code CLI

```bash
ssh agent-server
# 在服务器上按官方文档安装 Claude Code (https://code.claude.com/docs)，然后：
cd ~/agent-project && claude
```

适合长时间任务；配合 `tmux` 使用，断开 SSH 后会话不丢失。

## 方式 C：在本地会话里通过 ssh 执行命令

配好第 0 步后，在本地的 Claude 会话里直接说“在 agent-server 上运行 xxx”，
Claude 会通过 `ssh agent-server '命令'` 执行，`scp`/`rsync` 同步文件。适合偶尔操作几下。

另外，VS Code 的 Remote-SSH 插件 + Claude Code 插件也可以达到类似 A 的效果。

## 服务器上部署本项目

```bash
ssh agent-server
# 服务器访问 GitHub：在服务器上 ssh-keygen，把公钥加到 GitHub（个人 SSH key 或仓库 Deploy key）
git clone git@github.com:msk10032/agent-project.git && cd agent-project
curl -LsSf https://astral.sh/uv/install.sh | sh        # 安装 uv（或 pip install --user uv）
uv sync --project backend                              # uv 会自动准备 Python 3.12
cp backend/.env.example backend/.env && chmod 600 backend/.env
vim backend/.env                                       # 填 LLM_PROVIDER=deepseek 和 DEEPSEEK_API_KEY
uv run --project backend python -m uvicorn app.main:app --app-dir backend --host 0.0.0.0 --port 8000
```

密钥传到服务器的安全方式（任选其一，**不要通过 git**）：
- 在服务器上直接编辑 `backend/.env`；
- `scp backend/.env agent-server:~/agent-project/backend/.env` 后 `chmod 600`；
- 写进 systemd 服务的 `EnvironmentFile=`，或进程环境变量 `export DEEPSEEK_API_KEY=...`。

对公网开放端口时，要配置防火墙或反向代理加认证：`/api/planning/run` 每次调用都会消耗模型额度。
服务器上同样遵守 [CONTRIBUTING.md](../CONTRIBUTING.md) 的分支流程，不要在服务器上直接改 `main`。
