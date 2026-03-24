# engram

**语言：** [English](README.md) | 简体中文

**纯文本**对话 Agent，采用 **Planner → Manager → Executor**（LangGraph）架构，可选 **Neo4j + Graphiti** 记忆图谱，**React + Vite** 前端。敏感配置放在 **`.env`**，不写进代码。

**Engram**（神经科学术语）：大脑中存储记忆的神经痕迹，与「对话 Agent + 持久记忆图谱」的定位一致。

## 截图

| 对话（流式 + 会话） | 记忆图谱（Neo4j / vis-network） |
|---------------------|--------------------------------|
| ![对话界面](docs/static/screenshots/Chat.png) | ![记忆图谱](docs/static/screenshots/Graph.png) |

---

## 功能概览

- **Agent 工作流**：Planner 使用 **JSON Mode** 输出结构化 `tasks` 计划；Manager 调度步骤；各 Executor 调用 LLM（回复支持 **SSE 流式**）。
- **对话前端**：流式展示、会话列表、**刷新后从服务端恢复**历史消息。
- **记忆图谱**：可选 Graphiti 写入 + Neo4j；`kg_graph.html`（vis-network）可嵌入 iframe。
- **持久化**：配置 `DATABASE_URL` 或使用默认 SQLite（`backend/data/engram.db`）。
- **扩展角色**：`executors_config.yaml` 声明角色，也可挂载自定义 Python Executor 类。

## 环境要求

- **后端**：建议 Python 3.11+，[uv](https://docs.astral.sh/uv/)
- **前端**：Node 18+ / npm
- **可选**：Neo4j；兼容 OpenAI 协议的 LLM 服务

## 目录结构

```
engram/
├── docs/static/screenshots/ # 界面截图（README 引用）
├── backend/                 # FastAPI，uv 管理
│   ├── main.py              # 入口，默认端口 5000
│   ├── config.py            # 读取 .env
│   ├── executors_config.yaml
│   ├── core/                # planner、manager、base_executor、state
│   ├── executors/           # 注册表与自定义执行器
│   ├── tools/               # @tool 定义，汇总为 ALL_TOOLS
│   ├── tools_lib/           # TOOL_REGISTRY、get_tools_by_names
│   ├── graph/               # LangGraph 工作流
│   ├── services/            # Agent SSE、Graphiti、会话存储
│   ├── routes/              # /api/chat、/api/kg/*、sessions
│   ├── models/              # SQLAlchemy（会话与消息）
│   └── templates/           # kg_graph.html（vis-network）
└── frontend/                # React（Vite），端口 3000
    └── src/pages/           # 对话页、记忆图谱页
```

## 快速启动

### 后端

```bash
cd engram/backend
cp .env.example .env
# 编辑 .env：LLM_API_KEY、LLM_BASE_URL、LLM_MODEL 等

uv sync
# 默认生产行为：修改代码不自动重启
uv run python main.py
# 开发热重载：
#   UVICORN_RELOAD=1 uv run python main.py
#   # 或：uv run uvicorn main:app --reload --port 5000
```

- 服务地址：`http://localhost:5000`
- API 文档：`http://localhost:5000/docs`

### 前端

```bash
cd engram/frontend
npm install
npm run dev
```

- 访问：`http://localhost:3000`（开发时 Vite 将 `/api` 代理到 `localhost:5000`）

## 会话与历史 API

| 方法 | 路径 | 说明 |
|------|------|------|
| GET | `/api/sessions` | 返回 `sessions`（id 列表）与 `conversations`（含 `session_id`、`title`、`updated_at`） |
| GET | `/api/sessions/{session_id}/messages` | 该会话全部消息，供刷新页面后还原界面 |
| DELETE | `/api/sessions/{session_id}` | 删除服务端该会话及消息 |

未配置 `DATABASE_URL` 时使用本地 SQLite（`backend/data/engram.db`），历史仍会写入。

## 配置说明（`backend/.env`）

| 变量 | 说明 | 必填 |
|------|------|------|
| `LLM_API_KEY` | LLM API Key | 必填 |
| `LLM_BASE_URL` | 兼容 OpenAI 的 Base URL | 必填 |
| `LLM_MODEL` | 主对话模型名 | 必填 |
| `GRAPHITI_LLM_MODEL` | Graphiti 实体抽取模型（默认 `gpt-4o`） | 可选 |
| `GRAPHITI_EMBEDDING_MODEL` | Embedding 模型名 | 可选 |
| `NEO4J_URI` | 如 `bolt://localhost:7687`（留空则禁用图谱写入） | 可选 |
| `NEO4J_USER` | 默认 `neo4j` | 可选 |
| `NEO4J_PASSWORD` | 密码 | 可选 |
| `USER_ID` | Graphiti `group_id`（默认 `1`） | 可选 |
| `DATABASE_URL` | SQLAlchemy 连接串；留空则用 `./data/engram.db` | 可选 |
| `HOST` / `PORT` | 监听地址（默认 `0.0.0.0:5000`） | 可选 |
| `UVICORN_RELOAD` | 设为 `1` / `true` 时，`python main.py` 启用文件热重载 | 可选 |

### 数据库 `DATABASE_URL` 示例

| 数据库 | `DATABASE_URL` | 额外依赖 |
|--------|------------------|----------|
| SQLite（默认） | *留空* | 无 |
| PostgreSQL | `postgresql+psycopg2://user:pass@host:5432/db` | `uv add psycopg2-binary` |
| MySQL | `mysql+pymysql://user:pass@host:3306/db` | `uv add pymysql` |

## 添加自定义 Executor

### 工具函数（与 agent_platform 相同：**代码里规定工具集**）

1. 在 `backend/tools/` 下用 `@tool` 声明，并在 `tools/__init__.py` 的 `_TOOL_MODULES` 中注册。
2. 在 **`tools_lib/__init__.py`** 用 `get_tools_by_names([...])` 定义 `GENERAL_TOOLS`、`ANALYST_TOOLS` 等，并加入 `TOOL_PRESETS`（与 agent_platform 的 `GENERAL_TOOLS` / `RESEARCHER_TOOLS` 一致）。
3. **Python 执行器**：在 `get_tools()` 里写 `from tools_lib import GENERAL_TOOLS; return GENERAL_TOOLS`（参考 `executors/example_executor.py`）。
4. **仅 YAML 的执行器**：写 `tool_preset: general`（或 `empty`、`analyst` 等），不必逐条列工具名。

仍可在 YAML 里写 `tools: [名称, …]` 作为特例覆盖（优先级高于 `tool_preset` / 类的 `get_tools()`）。

`tools_lib.list_tool_presets()` / `list_registered_tool_names()` 可用来排查配置。

### 方式一：只改 YAML（无代码）

编辑 `backend/executors_config.yaml`（按需加 `tools`）。重启后端即可。

### 方式二：Python 类

1. 在 `backend/executors/` 下实现 `BaseExecutor`，或在 YAML 里用 `tools` 注入共享工具而无需在类里写 `get_tools`。
2. YAML 注册示例：

```yaml
- role_key: researcher
  name: 研究员
  desc: 需要检索、整理信息的任务
  python_class: executors.researcher.ResearcherExecutor
```

重启后端。

## HTTP API 摘要

### `POST /api/chat`

SSE 流式对话，请求体：

```json
{ "query": "你好", "session_id": "uuid-xxx" }
```

事件类型：`user_message`、`todo_list`、`summary`、`tool_call`、`tool_result`、`answer_delta`、`answer`、`error`、`end`。

### `GET /api/kg/page`

返回记忆图谱 HTML 页面（适合 iframe），默认使用 `.env` 中的 `USER_ID` 作为 `group_id`。

### `GET /api/kg/graph`

返回图谱 JSON 数据。

---

**语言：** [English](README.md) | 简体中文
