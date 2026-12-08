# XianyuAutoAgent（多平台电商智能客服 Agent）

基于大语言模型（OpenAI 兼容接口）构建的**多平台电商智能客服 Agent 系统**。系统在闲鱼实时 WebSocket 自动值守的基础上，扩展了**多平台统一适配器架构**、**Function Calling 工具调用引擎**、**代码级风控护栏**、**HITL（Human-in-the-Loop）人工审批流**以及 **Web 运营控制台**，支持闲鱼、淘宝/千牛、拼多多、抖店/飞鸽四平台统一接入与模拟联调。

---

## 核心特性

### 1. 多平台统一引擎与会话隔离
- 通过 `BasePlatformAdapter` 统一抽象各电商平台接入层，由 `MultiPlatformEngine` 集中调度。
- 内置 4 个平台适配器：
  - **闲鱼（Goofish）**：复用 `XianyuApis` 与 WebSocket 协议，支持配置 Cookie 后实时值守，未配置时自动以模拟模式运行。
  - **淘宝 / 千牛**、**拼多多**、**抖店 / 飞鸽**：提供标准适配器骨架，预留开放平台 API / Playwright 接入点，开箱支持在控制台联调。
- 所有会话、商品上下文与工具审计日志均按 `{platform}:{chat_id}` 命名空间强隔离，持久化存储于 SQLite。

### 2. 多专家 Agent 意图路由
- `XianyuReplyBot` 内置三级意图路由（`IntentRouter`：技术类关键词/正则优先 -> 价格类关键词/正则 -> `ClassifyAgent` 大模型兜底），自动分发至对应专家 Agent：
  - **TechAgent（技术咨询）**：面向参数、规格、对比类问题，支持开启联网搜索（`enable_search`）。
  - **PriceAgent（智能议价）**：结合上下文追踪议价轮次，采用动态温度策略逐步调整话术。
  - **DefaultAgent（通用客服）**：处理常规售前售后咨询；支持识别无需回复的消息（`no_reply`）。
- 内置安全词过滤，自动拦截引导站外交易（如微信、QQ、支付宝、银行卡、线下等）的回复内容。

### 3. Function Calling 工具调用与降级容错
- `ToolCallingExecutor` 为订单、物流、改价等业务场景提供标准 OpenAI Function Calling 编排，并设置最大调用轮次上限（`MAX_TOOL_ROUNDS = 3`）防止死循环。
- 已注册核心工具：
  - `query_order_logistics`：查询当前买家订单状态与快递物流轨迹。
  - `check_price_policy`：查询商品标价、自动改价区间与议价政策（严禁向买家泄露底价）。
  - `request_price_adjustment`：为待付款订单发起改价请求。
- 当未配置在线 LLM 或接口调用失败时，自动降级为确定性本地规则 Planner，复用同一套 `ToolRegistry` 与风控护栏，保证核心链路可用。

### 4. 代码级风控护栏与 HITL 人工审批
- **防越权校验**：工具执行依赖服务端注入的只读 `TrustedToolContext`（`platform` / `chat_id` / `buyer_id`），模型参数无法篡改身份，跨买家或跨平台查单/改价一律拦截。
- **改价三重防线**（`agent_tools/guardrails.py`）：
  | 判定条件 | 执行动作 | 说明 |
  | --- | --- | --- |
  | 非本人订单 / 非 `UNPAID` 状态 / 目标价低于底价红线（`floor_price`） | `REJECTED` | 代码级直接拦截，不执行改价 |
  | 不低于底价，且降幅 ≤ 自动授权上限（默认 `10%`） | `AUTO_EXECUTED` | 自动更新订单价格并记录审计单 |
  | 不低于底价，但降幅超过自动授权上限 | `PENDING_APPROVAL` | 自动创建待审批单，转人工在控制台批准/驳回 |
- **幂等审批**：人工审批采用数据库 CAS（Compare-And-Swap）状态机（仅 `PENDING -> APPROVED / REJECTED` 生效），防止重复审批；审批完成后自动更新订单并向买家推送结果通知。

### 5. Web 运营控制台与全链路审计
- 基于 FastAPI 提供可视化控制台（`web_console.py` + `web_console.html`）：
  - 查看四平台在线状态与运行模式（`live` / `skeleton` / `mock`）。
  - 按平台筛选会话、查看完整聊天记录与工具调用审计 Trace（入参、决策结果、耗时）。
  - 一键切换 **人工接管 / AI 自动回复**，支持在控制台直接人工回复。
  - 模拟任意平台买家来信，实时测试意图路由、查物流与改价风控。
  - 管理订单与价格政策，集中处理 `PENDING` 改价审批单。

### 6. 闲鱼实时值守能力（`main.py`）
- WebSocket 长连接保活（定时心跳检测、断线自动重连、Token 定时刷新）。
- 支持发送关键词（默认 `。`）在闲鱼客户端内快捷切换人工接管模式，超时自动恢复 AI。
- 支持配置模拟人工打字延迟（`SIMULATE_HUMAN_TYPING`）与消息过期过滤。

---

## 系统架构

```mermaid
flowchart LR
    P["多平台接入层<br/>闲鱼 / 淘宝 / 拼多多 / 抖店"] --> M["MultiPlatformEngine<br/>会话隔离 & 人工接管"]
    W["Web 控制台<br/>FastAPI + HTML"] --> M
    M --> T["ToolCallingExecutor<br/>Function Calling / 本地降级"]
    M --> B["XianyuReplyBot<br/>IntentRouter + 专家 Agent"]
    T --> R["ToolRegistry + Guardrails<br/>越权校验 & 改价风控"]
    R --> O["OrderAndAuditService<br/>订单 / 价格政策 / HITL 审批 / Trace"]
    M --> C["ChatContextManager<br/>SQLite 对话与商品记忆"]
```

---

## 目录结构

```text
XianyuAutoAgent/
├── main.py                     # 闲鱼 WebSocket 实时值守入口
├── web_console.py              # 多平台 FastAPI 控制台与 REST API
├── web_console.html            # 控制台前端页面
├── XianyuAgent.py              # 多专家 Agent 与意图路由器
├── XianyuApis.py               # 闲鱼接口封装（Token、商品信息等）
├── context_manager.py          # SQLite 对话历史、商品缓存与议价次数管理
├── platforms/                  # 多平台适配器与统一调度引擎
│   ├── base.py                 # 平台枚举、标准消息模型与适配器基类
│   ├── manager.py              # MultiPlatformEngine 核心引擎
│   ├── xianyu.py               # 闲鱼适配器
│   ├── taobao.py               # 淘宝 / 千牛适配器骨架
│   ├── pinduoduo.py            # 拼多多适配器骨架
│   └── doudian.py              # 抖店 / 飞鸽适配器骨架
├── agent_tools/                # Function Calling 工具与风控模块
│   ├── registry.py             # OpenAI Tool Schema 与工具分发器
│   ├── executor.py             # LLM 工具调用循环与离线规则 Planner
│   ├── guardrails.py           # 身份归属校验与改价风控决策
│   └── order_service.py        # 订单、物流、价格政策、审批单与 Trace 持久化
├── prompts/                    # 各专家 Agent 提示词模板（*_example.txt）
├── utils/                      # 闲鱼签名、加解密与 Cookie 工具
├── tests/                      # 自动化测试
│   ├── test_multi_platform.py  # 多平台路由、隔离与人工接管测试
│   └── test_agent_tools.py     # 工具调用、越权拦截、改价风控与 HITL 测试
├── requirements.txt            # 基础运行依赖
├── .env.example                # 环境变量配置示例
├── Dockerfile                  # 闲鱼实时值守容器构建文件
└── docker-compose.yml          # Docker Compose 部署配置
```

---

## 快速开始

### 1. 环境准备

- Python **3.10+**

安装基础依赖：

```bash
pip install -r requirements.txt
```

如需运行 **Web 控制台** 或 **自动化测试**，请额外安装 FastAPI 相关依赖：

```bash
pip install fastapi uvicorn pytest httpx
```

### 2. 配置环境变量

复制 `.env.example` 为 `.env` 并按需修改：

```bash
cp .env.example .env
```

#### 核心与常用配置

| 变量名 | 必填 | 默认值 | 说明 |
| --- | --- | --- | --- |
| `API_KEY` | 闲鱼值守必填 | - | OpenAI 兼容接口密钥（默认适配通义千问百炼平台）；控制台未配置时自动降级为离线模式 |
| `MODEL_BASE_URL` | 否 | `https://dashscope.aliyuncs.com/compatible-mode/v1` | 大模型 API Base URL |
| `MODEL_NAME` | 否 | `qwen-max` | 使用的模型名称 |
| `COOKIES_STR` | 闲鱼值守必填 | - | 闲鱼网页端 Cookie（需包含 `unb=` 字段） |
| `TOGGLE_KEYWORDS` | 否 | `。` | 闲鱼客户端内切换人工接管模式的触发关键词 |
| `SIMULATE_HUMAN_TYPING` | 否 | `False` | 是否开启模拟人工打字延迟（`True` / `False`） |
| `MULTI_PLATFORM_DB` | 否 | `data/chat_history.db` | 多平台引擎与订单/审批 SQLite 数据库路径 |
| `LOG_LEVEL` | 否 | `DEBUG` | 日志输出级别 |

#### 闲鱼连接调优与多平台扩展配置（可选）

- 闲鱼连接参数：`HEARTBEAT_INTERVAL`（默认 `15` 秒）、`HEARTBEAT_TIMEOUT`（默认 `5` 秒）、`TOKEN_REFRESH_INTERVAL`（默认 `3600` 秒）、`TOKEN_RETRY_INTERVAL`（默认 `300` 秒）、`MANUAL_MODE_TIMEOUT`（默认 `3600` 秒）、`MESSAGE_EXPIRE_TIME`（默认 `300000` 毫秒）。
- 多平台适配器凭证占位：`TAOBAO_APP_KEY`、`TAOBAO_SESSION`、`PDD_CLIENT_ID`、`PDD_ACCESS_TOKEN`、`DOUDIAN_APP_KEY`、`DOUDIAN_ACCESS_TOKEN`。

### 3. 自定义提示词（可选）

系统启动时会优先读取 `prompts/` 目录下的正式文件，若不存在则自动回退到同名的 `*_example.txt`：

- `prompts/classify_prompt.txt`（意图分类）
- `prompts/price_prompt.txt`（议价专家）
- `prompts/tech_prompt.txt`（技术咨询专家）
- `prompts/default_prompt.txt`（通用客服）

### 4. 启动方式

#### 方式一：启动多平台 Web 控制台（推荐体验）

```bash
uvicorn web_console:app --host 0.0.0.0 --port 8000 --reload
```

启动后在浏览器访问：http://127.0.0.1:8000

> 首次启动且订单表为空时，系统会自动初始化 4 条跨平台演示订单（如 `ORD-XY-1001`、`ORD-XY-1002`、`ORD-TB-2001`、`ORD-DD-3001`）及对应价格底线策略，可直接用于测试查物流、自动改价、超幅人工审批与越权拦截。

#### 方式二：启动闲鱼实时值守进程

```bash
python main.py
```

若 `.env` 中未填写 `API_KEY` 或 `COOKIES_STR`，启动时会通过终端交互提示补全并写入 `.env`。

#### 方式三：Docker Compose 部署（闲鱼值守）

```bash
docker compose up -d
```

> 说明：当前 `Dockerfile` 默认打包运行 `main.py`（闲鱼实时值守进程），并将 `./data`、`./prompts`、`.env` 挂载至容器内。

---

## Web 控制台 API 概览

| 方法与路径 | 功能说明 |
| --- | --- |
| `GET /` | 返回多平台智能客服 Web 控制台页面 |
| `GET /api/status` | 获取四个平台的连接状态与运行模式 |
| `GET /api/conversations?platform=` | 查询会话列表（支持按平台筛选） |
| `GET /api/conversations/{platform}/{chat_id}` | 获取会话消息历史、接管状态及工具审计 Trace |
| `GET /api/conversations/{platform}/{chat_id}/traces` | 获取指定会话的工具调用审计记录 |
| `POST /api/conversations/{platform}/{chat_id}/toggle` | 切换会话的人工接管 / AI 自动回复状态 |
| `POST /api/conversations/{platform}/{chat_id}/reply` | 人工向指定会话发送回复 |
| `POST /api/simulate` | 模拟指定平台买家发消息并触发完整 Agent 流程 |
| `GET /api/orders?platform=` | 查询订单及物流列表 |
| `POST /api/orders` | 新增或更新订单与商品价格政策 |
| `GET /api/approvals?status=PENDING` | 查询改价审批单列表 |
| `POST /api/approvals/{approval_id}/approve` | 批准改价申请（执行改价并通知买家） |
| `POST /api/approvals/{approval_id}/reject` | 驳回改价申请（记录原因并通知买家） |

---

## 运行测试

项目内置完整的多平台与工具风控自动化测试（使用独立临时 SQLite 数据库与 Mock LLM，无需真实 Cookie 或外部 API 密钥）：

```bash
pytest -v
```

测试覆盖范围：
- `tests/test_multi_platform.py`：四平台状态与控制台加载、同 `chat_id` 跨平台上下文隔离、人工接管拦截 AI 与人工回复。
- `tests/test_agent_tools.py`：物流查询与 Trace 记录、跨买家越权查单拦截、安全范围内自动改价、低于底价红线拦截、超幅降价转 HITL 人工审批与 CAS 防重复审批、Function Calling 轮次上限保护。

---

## 开源协议

本项目基于 [MIT License](LICENSE) 开源。
