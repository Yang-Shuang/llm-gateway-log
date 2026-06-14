# LLM Gateway Log — 设计文档

> 一个查看、记录大模型请求数据日志的网关路由工具。不做任何数据协议处理，只做记录和转发。

## 1. 概述

### 1.1 目标

搭建一个轻量级 HTTP 网关代理，监听本地端口，全量转发请求到目标大模型 API，同时记录请求/响应日志，并提供浏览器端日志查看页面。

### 1.2 核心原则

**任何数据分析、显示、记录等操作绝对不能影响数据的转发。** 所有日志相关操作都在独立线程中通过消息队列顺序执行。

### 1.3 技术栈

- Python 3（纯标准库，零第三方依赖）
- HTML + CSS + JS（纯静态页面）

---

## 2. 架构

### 2.1 线程模型

```
┌─────────────────────────────────────────────────┐
│                    Main Thread                   │
│  ┌──────────┐     ┌──────────────┐              │
│  │ Gateway  │     │ Static File  │              │
│  │ Server   │     │ Server       │              │
│  │ (port)   │     │ (htmlPort)   │              │
│  └────┬─────┘     │ http.server  │              │
│       │           └──────────────┘              │
│  ┌────▼─────┐                                   │
│  │ Forward  │                                   │
│  │ Handler  │                                   │
│  └────┬─────┘                                   │
│       │ put(msg)                                │
│  ┌────▼──────────────────────────┐              │
│  │        Log Queue (queue.Queue) │              │
│  └────┬──────────────────────────┘              │
│       │ get(msg)                                │
│  ┌────▼─────┐                                   │
│  │  Log     │  独立线程，顺序处理消息              │
│  │  Worker  │  写文件 + 控制台输出 + 协议解析      │
│  └──────────┘                                   │
└─────────────────────────────────────────────────┘
```

- **Gateway Server**：`socketserver.ThreadingTCPServer`，监听 `port`，每个连接一个处理线程。收到请求后立即 `put` 消息到队列，同步转发到目标 host，返回响应后再 `put` 一条消息。
- **Static File Server**：基于 Python 内置 `http.server` 模块，监听 `htmlPort`，以项目根目录为根路径提供静态文件服务。自定义 Handler 将根路径 `/` 映射到 `/static/index.html`，用户直接访问 `http://localhost:<htmlPort>` 即可打开日志查看页面。
- **Log Worker**：独立线程，从 `queue.Queue` 取消息，按入队顺序处理：写日志文件 → 控制台输出 → 协议解析。

### 2.2 目录结构

```
llm-gateway-log/
├── config.json              # 配置文件
├── gateway.py               # 入口脚本
├── src/
│   ├── __init__.py
│   ├── config.py            # 配置加载
│   ├── gateway_server.py    # 网关服务器（监听端口、转发请求）
│   ├── log_worker.py        # 日志工作线程（写文件、控制台、协议解析）
│   ├── protocol_parser.py   # OpenAI / Anthropic 流式协议解析
│   └── logger.py            # 日志工具（级别、颜色、格式化）
├── logs/                    # 日志文件目录（运行时创建）
│   └── 2026-06-14-15-30-00.log
├── static/
│   └── index.html           # 日志查看页面
└── .gitignore
```

### 2.3 组件职责

| 组件 | 职责 | 依赖 |
|------|------|------|
| `gateway.py` | 入口，加载配置，启动 Gateway + Static File Server + LogWorker 三个线程 | config, gateway_server, log_worker |
| `config.py` | 加载 `config.json`，根据 name 匹配 host 配置 | 无 |
| `gateway_server.py` | 监听 `port`，接收 HTTP 请求，全量转发到目标 host，响应返回给客户端。收到请求和响应时各 put 一条消息到 Queue | log_worker（仅通过 Queue 通信） |
| `log_worker.py` | 独立线程，从 Queue 取消息，顺序执行：写日志文件 → 控制台输出 → 协议解析 | protocol_parser, logger |
| `protocol_parser.py` | 解析 OpenAI SSE 和 Anthropic SSE 流式数据，提取思考内容、输出内容、工具调用 | 无 |
| `logger.py` | 日志级别枚举、ANSI 颜色代码、格式化函数 | 无 |

---

## 3. 配置

### 3.1 config.json

```json
{
    "port": "6868",
    "htmlPort": "6767",
    "log_stream": false,
    "hosts": [
        {
            "name": "gpt",
            "host": "http://api.openai.com"
        },
        {
            "name": "claude",
            "host": "http://api.anthropic.com"
        }
    ]
}
```

| 字段 | 类型 | 说明 |
|------|------|------|
| `port` | string | 网关监听端口 |
| `htmlPort` | string | 日志查看 HTTP API 端口 |
| `log_stream` | bool | 是否记录每个 SSE chunk 原始文本（默认 false） |
| `hosts` | array | 转发目标列表 |
| `hosts[].name` | string | 目标名称，启动时通过命令行参数匹配 |
| `hosts[].host` | string | 目标完整 URL（含协议、域名、端口、路径前缀） |

### 3.2 启动方式

```bash
python gateway.py <name>
```

根据 `<name>` 在 `hosts` 数组中匹配对应配置。

---

## 4. 数据流

### 4.1 消息队列

消息队列使用 `queue.Queue`，三种消息类型：

```python
# 请求消息 — 收到客户端请求时立即发送
{
    "type": "request",
    "timestamp": "2026-06-14-15-30-00.123",
    "request_id": "uuid",
    "method": "POST",
    "path": "/v1/chat/completions",
    "headers": {...},
    "body": "...",
}

# 响应消息 — 转发完成、响应返回客户端后发送
{
    "type": "response",
    "timestamp": "2026-06-14-15-30-05.456",
    "request_id": "uuid",
    "status_code": 200,
    "headers": {...},
    "body": "...",
    "duration_ms": 5333,
}

# 流式 chunk 消息 — 仅当 log_stream=true 时发送
{
    "type": "stream_chunk",
    "timestamp": "2026-06-14-15-30-01.789",
    "request_id": "uuid",
    "chunk": "data: {\"choices\":[{\"delta\":{\"content\":\"你好\"}}]}\n\n",
}
```

### 4.2 时序

```
Client          Gateway         Target          Queue          LogWorker
  │                │               │               │               │
  │──POST /chat───▶│               │               │               │
  │                │──put(request)────────────────▶│               │
  │                │               │               │──get()───────▶│
  │                │──POST /chat──▶│               │               │ 写日志 [I] 收到请求
  │                │               │               │               │
  │                │◀─SSE stream───│               │               │
  │◀─SSE stream───│               │               │               │
  │    ...         │  (若log_stream│               │               │
  │    ...         │   则每个chunk │               │               │
  │    ...         │   put到queue) │               │               │
  │                │               │               │               │
  │◀───[完成]─────│               │               │               │
  │                │──put(response)───────────────▶│               │
  │                │               │               │──get()───────▶│
  │                │               │               │               │ 写日志 [I] 收到响应
  │                │               │               │               │ 解析协议（思考/输出/工具调用）
  │                │               │               │               │ 写日志 [V] 详细内容
```

### 4.3 转发规则

- 全量转发：method、path、headers、body 全部原样转发
- 响应全量返回：status code、headers、body 全部原样返回
- 流式响应：逐 chunk 转发，不缓冲完整响应后再发送
- 转发过程同步阻塞，不做任何数据修改

---

## 5. 日志系统

### 5.1 日志级别

| 级别 | 标签 | 控制台颜色 | ANSI 代码 | 用途 |
|------|------|-----------|-----------|------|
| VERBOSE | `[V]` | 默认 | 无 | 流式 chunk 原始数据、协议解析详情 |
| DEBUG | `[D]` | 绿色 | `\033[32m` | 请求/响应 headers、body 摘要 |
| INFO | `[I]` | 蓝色 | `\033[34m` | 请求到达、响应完成、耗时 |
| ERROR | `[E]` | 红色 | `\033[31m` | 转发失败、连接错误、解析异常 |

### 5.2 日志文件

- 目录：`logs/`（启动时自动创建）
- 文件名：`yyyy-MM-dd-hh-mm-ss.log`（启动时间）
- 格式：`yyyy-MM-dd-hh-mm-ss.sss [级别] 消息内容`
- 纯文本，不含 ANSI 颜色代码

### 5.3 日志示例

```
2026-06-14-15-30-00.123 [I] POST /v1/chat/completions - 请求到达
2026-06-14-15-30-00.456 [D] Request Headers: {"content-type":"application/json","authorization":"Bearer sk-***"}
2026-06-14-15-30-01.789 [V] stream chunk: data: {"choices":[{"delta":{"content":"你好"}}]}
2026-06-14-15-30-05.456 [I] 响应完成 - status=200, 耗时=5333ms
2026-06-14-15-30-05.500 [V] 思考内容: 用户问的是...
2026-06-14-15-30-05.501 [V] 输出内容: 你好！有什么可以帮你的？
2026-06-14-15-30-05.502 [V] 工具调用: {"name":"get_weather","arguments":{"city":"北京"}}
```

### 5.4 控制台输出

控制台输出与日志文件内容一致，但添加 ANSI 颜色代码。颜色代码仅用于终端显示，不写入日志文件。

---

## 6. 协议解析

### 6.1 解析时机

在 LogWorker 处理 `response` 消息时，对完整 body 按行解析 SSE 数据，聚合后写入日志。

### 6.2 OpenAI 协议

SSE 事件格式：
```
data: {"choices":[{"delta":{"content":"你好"}}]}
data: {"choices":[{"delta":{"reasoning_content":"让我想想..."}}]}
data: {"choices":[{"delta":{"tool_calls":[{"function":{"name":"get_weather","arguments":"{\"city\":\"北京\"}"}}]}}]}
data: [DONE]
```

解析映射：

| SSE 字段路径 | 归类 | 日志格式 |
|-------------|------|---------|
| `choices[].delta.reasoning_content` | 思考内容 | `思考内容: {文本}` |
| `choices[].delta.content` | 输出内容 | `输出内容: {文本}` |
| `choices[].delta.tool_calls` | 工具调用 | `工具调用: {完整 JSON}` |

### 6.3 Anthropic 协议

SSE 事件格式：
```
event: content_block_delta
data: {"type":"content_block_delta","delta":{"type":"thinking","thinking":"..."}}

event: content_block_delta
data: {"type":"content_block_delta","delta":{"type":"text_delta","text":"你好"}}

event: content_block_delta
data: {"type":"content_block_delta","delta":{"type":"tool_use","name":"get_weather","input":{...}}}
```

解析映射：

| SSE 字段路径 | 归类 | 日志格式 |
|-------------|------|---------|
| `delta.thinking`（type=thinking） | 思考内容 | `思考内容: {文本}` |
| `delta.text`（type=text_delta） | 输出内容 | `输出内容: {文本}` |
| type=tool_use | 工具调用 | `工具调用: {完整 JSON}` |

### 6.4 工具调用展示

工具调用以完整 JSON 格式展示，包含 name、arguments/input 等所有字段。

---

## 7. HTML 日志查看页面

### 7.1 页面布局

```
┌──────────┬──────────────────────────────────────┐
│          │                                      │
│  日志     │         日志内容区域                   │
│  文件     │                                      │
│  列表     │  2026-06-14-15-30-00.123 [I] POST... │
│          │  2026-06-14-15-30-00.456 [D] Req...  │
│  ● file1 │  2026-06-14-15-30-01.789 [V] str...  │
│    file2 │  2026-06-14-15-30-05.456 [I] 响应...  │
│    file3 │  2026-06-14-15-30-05.500 [V] 思考...  │
│          │  2026-06-14-15-30-05.501 [V] 输出...  │
│          │                                      │
│ ─────────│  ─── 自动滚动到底部 ───                │
│ 自动换行  │                                      │
│ [ON/OFF] │                                      │
└──────────┴──────────────────────────────────────┘
```

### 7.2 功能

- **左侧侧边栏**：
  - 列出 `logs/` 目录下所有 `.log` 文件，按文件名倒序排列（最新的在上面）
  - 当前选中的文件高亮显示
  - 底部有自动换行开关（默认开启）
- **右侧内容区**：
  - 显示选中日志文件的全部内容
  - 按级别标签着色：`[V]` 默认色、`[D]` 绿色、`[I]` 蓝色、`[E]` 红色
  - 使用等宽字体
- **实时刷新**：每 1 秒通过 HTTP API 轮询文件内容，有新内容时自动追加并滚动到底部
- **文件切换**：点击文件时加载完整内容并滚动到底部

### 7.3 数据获取

- 用户直接访问 `http://localhost:<htmlPort>` 打开日志查看页面
- JS 通过 fetch `http://localhost:<htmlPort>/logs/` 获取目录列表 HTML，解析 `<a>` 标签提取 `.log` 文件名
- JS 通过 fetch `http://localhost:<htmlPort>/logs/<filename>` 获取日志文件内容
- HTML 完全独立，不依赖任何自定义 Python API，可与任意 `http.server` 配合使用

### 7.4 部署方式

- Python 脚本启动时在 `htmlPort` 上启动内置 `http.server` 静态文件服务，根目录为项目根目录，根路径 `/` 映射到 `/static/index.html`
- 用户通过浏览器访问 `http://localhost:<htmlPort>`
- HTML 也可脱离 Python 脚本独立使用：手动执行 `python -m http.server <port> -d <项目根目录>`，然后访问 `http://localhost:<port>/static/index.html`

---

## 8. 错误处理

| 场景 | 处理方式 |
|------|---------|
| 目标 host 不可达 | 返回 502 给客户端，记录 `[E]` 日志 |
| 转发超时 | 返回 504 给客户端，记录 `[E]` 日志 |
| 协议解析失败 | 记录 `[E]` 日志，不影响响应返回 |
| 日志文件写入失败 | 记录错误到控制台，不影响转发 |
| config.json 不存在或格式错误 | 启动失败，打印错误信息并退出 |
| name 未匹配到 host | 启动失败，打印可用 name 列表并退出 |
| 端口被占用 | 启动失败，打印错误信息并退出 |

---

## 9. 非功能需求

- 零第三方依赖，仅使用 Python 标准库
- 日志文件不包含 ANSI 颜色代码
- Gateway 转发过程不做任何数据修改
- 日志操作在任何情况下都不能阻塞或影响转发
