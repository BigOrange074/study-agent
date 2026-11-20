# Learning Planning Assistant

原生 HTML/CSS/JavaScript 前端，FastAPI 后端，SQLite 本地数据库。

架构设计见 [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md)。

## 目录

- `frontend/`：页面、样式、JavaScript 与静态资源。
- `backend/app/api/`：HTTP 路由。
- `backend/app/services/`：业务流程和编排。
- `backend/app/agents/`：Agent 定义及提示词。
- `backend/app/schemas/`：输入输出结构。
- `backend/app/models/`：后续业务数据模型。
- `backend/tests/`：数据库与 API 测试。
- `docs/`：项目文档。

## 安装和启动

需要 Python 3.12+ 和 uv。在仓库根目录执行：

```powershell
uv sync --project backend
uv run --project backend python -m uvicorn app.main:app --app-dir backend --reload --host 127.0.0.1 --port 8000
```

访问 http://127.0.0.1:8000；API 文档位于 http://127.0.0.1:8000/docs。
健康检查：`GET /api/health`。

## 数据库

首次启动自动建立 `backend/data/app.db`，使用 Python 内置 sqlite3。
当前不预设业务表；数据库连接按次创建，正常提交、异常回滚，使用后关闭。
数据库路径不受启动工作目录影响。本地数据库和虚拟环境不会提交 Git。

可通过环境变量 `DATABASE_PATH` 覆盖路径，相对路径以 `backend/` 为基准。
`.env.example` 仅为配置示例，应用不会自动加载 `.env`：

```powershell
$env:DATABASE_PATH = 'data/app.db'
```

## 测试

在仓库根目录执行，测试使用临时数据库：

```powershell
uv run --directory backend python -m unittest discover -s tests -v
```

## 前端原型

首页来自原 ai-study-workbench.html，现位于 frontend/index.html，保留内嵌样式和脚本。
对话、学习进度等目前为前端模拟数据，尚未接入真实模型或数据库业务接口。
frontend/js/ 中的文件保留供后续接口接入使用，当前首页不引用这些文件。
