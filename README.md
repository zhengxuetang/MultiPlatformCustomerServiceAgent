# 多平台自动客服 Agent

本项目在 [XianyuAutoAgent](https://github.com/shaxiu/XianyuAutoAgent) 的闲鱼客服引擎上增加了平台适配层、统一消息处理和 Web 控制台。闲鱼、淘宝、拼多多和抖店共用一套会话管理逻辑，客服可以在同一页面查看聊天记录、切换人工接管并回复消息。

## 一条消息如何处理

1. **统一消息格式**。控制台通过 `POST /api/simulate` 提交买家消息。平台适配器把平台、会话编号、买家、商品和正文整理成 `IncomingMessage`。
2. **隔离平台数据**。`MultiPlatformEngine` 用平台标识和原始编号组成会话键和商品键。例如，淘宝和闲鱼都出现会话 `123` 时，两边各自保存聊天记录。SQLite 同时保存会话的人工接管状态。
3. **决定谁来回复**。引擎先记录买家消息，再检查接管状态。人工接管期间继续收录来信，等待客服回复。自动模式下复用原有的分类、议价、技术咨询和通用回复逻辑。未配置模型密钥时，可用本地规则体验完整的控制台流程。
4. **交给平台适配器**。引擎调用对应适配器的 `send_reply`。当前控制台通过日志和返回值演示发送结果。

## 平台接入进度

| 平台 | 当前实现 |
| --- | --- |
| 闲鱼 | 保留原有的 `main.py` WebSocket 实时值守入口。控制台可以加载闲鱼配置和模拟消息，两套入口独立运行。 |
| 淘宝 / 千牛、拼多多、抖店 | 已实现适配器骨架，可在控制台联调消息、查询状态和测试人工接管。真实店铺的消息订阅和发送接口仍待接入。 |

## 本地运行

使用 Python 3.10 或更高版本。在 Windows PowerShell 中执行：

```powershell
git clone https://github.com/zhengxuetang/MultiPlatformCustomerServiceAgent.git
cd MultiPlatformCustomerServiceAgent
py -m venv .venv
.\.venv\Scripts\python -m pip install -r requirements.txt fastapi uvicorn
.\.venv\Scripts\python -m uvicorn web_console:app --host 127.0.0.1 --port 8000
```

打开 <http://127.0.0.1:8000>。首次体验可直接使用模拟消息，无需填写店铺凭证。例如，先在闲鱼和淘宝各创建一条编号相同的模拟会话，再对其中一条开启人工接管。继续向两边发送消息，即可观察聊天记录和自动回复状态如何分别变化。

## 代码入口

| 文件 | 职责 |
| --- | --- |
| `platforms/base.py` | 定义平台适配器接口、统一消息和平台状态。 |
| `platforms/manager.py` | 调度平台适配器，管理会话、自动回复及人工接管。 |
| `context_manager.py`、`XianyuAgent.py` | 保存聊天上下文和商品资料，生成分类场景下的回复。 |
| `web_console.py`、`web_console.html` | 提供 FastAPI 接口与浏览器控制台。 |
| `tests/test_multi_platform.py` | 覆盖四个平台的状态展示、同编号会话隔离和人工接管。 |

在项目根目录运行控制台测试：

```powershell
.\.venv\Scripts\python -m pip install pytest httpx
.\.venv\Scripts\python -m pytest tests/test_multi_platform.py
```

## 来源与许可

闲鱼客服引擎来自 [Shaxiu 的 XianyuAutoAgent](https://github.com/shaxiu/XianyuAutoAgent)，原项目鸣谢 [CVcat 的 XianYuApis](https://github.com/cv-cat/XianYuApis)。许可证见 [LICENSE](LICENSE)。
