# React/FastAPI 集成修复设计

## 背景

项目同时保留了两条 Web 链路：Docker 实际启动标准库 `mail_receiver.web` 和旧静态页面，而 0.2.x 版本新增的 React/Vite 前端与 FastAPI/WebSocket 后端没有进入部署、运行和端到端测试链路。结果是旧链路测试全部通过，但新版存在静态资源 404、账号状态断裂、WebSocket 不传邮件、选中账号范围失效和错误响应字段不一致等问题。

## 目标

1. 将 React + FastAPI 设为 Docker 的唯一生产 Web 入口，同时保留标准库 Web 入口作为兼容调试入口。
2. 让 FastAPI 从任意当前工作目录启动，并正确提供 Vite 的根路径资源、PWA 文件、API 与 WebSocket。
3. 统一 React 与 FastAPI 的拉取协议，保证账号文本、选中账号、进度、错误和邮件记录完整传递。
4. 避免同步 OAuth/IMAP 调用阻塞 FastAPI 事件循环。
5. 让全新检出环境可以直接 `npm ci`，并由 CI 覆盖 Python、React、FastAPI、构建和 lint。

## 架构选择

采用单一生产入口方案：Docker 多阶段构建 React，最终镜像安装 FastAPI/Uvicorn，将 `frontend/dist` 复制到 `/app/frontend/dist`，并执行 `python -m mail_receiver.fastapi_server`。FastAPI 的 API 和 WebSocket 路由先注册，最后在 `/` 挂载 Vite 构建目录，使 `/assets/*`、`/manifest.webmanifest`、`/registerSW.js` 和 SPA 根页面使用同一目录。

静态目录使用基于 `__file__` 的绝对路径，不依赖进程当前目录。标准库 `mail_receiver.web` 继续存在，便于不安装第三方依赖时进行兼容调试，但不再是容器入口。

## 后端协议

WebSocket 客户端发送：

- `account_text`：完整账号文本。
- `account`：当范围为“选中账号”时发送目标邮箱；全部账号时省略。
- `mailbox`、`limit`、`filter_recipient`：沿用 HTTP API 语义。

服务端统一发送 `type: "progress"`，并使用下列状态：

- `started`：包含 `total`、`completed`、`failed`。
- `progress`：包含 `account`、`fetched`、序列化后的 `messages`、累计计数。
- `account_failed`：包含 `account`、`error`、累计计数。
- `completed`：包含最终累计计数。
- `error`：统一使用 `error` 字段。

邮件序列化复用标准 Web API 的 `email_record_to_dict`，避免 HTTP 与 WebSocket 返回结构漂移。单账号同步拉取通过 `asyncio.to_thread` 执行，使事件循环仍可服务其他请求。

## 前端状态

账号输入改为 Zustand 单一数据源；文本编辑立即更新 `accountText`，防止解析结果与拉取请求使用不同文本。解析成功后默认选择第一个账号，并提供显式账号选择控件。

“选中账号”模式发送 `account`；“全部账号”模式不发送。WebSocket 成功事件将邮件写入 `messagesByAccount`，失败事件写入账号状态和日志。WebSocket URL 根据页面协议选择 `ws:` 或 `wss:`。

## 依赖与 PWA

当前依赖组合 React 19 + react-window 1、Vite 8 + vite-plugin-pwa 0.21 存在明确 peer dependency 冲突。项目不使用 React 19 专属能力，因此统一到 React 18.3、Vite 6.3、兼容的 React Vite 插件与现有 PWA 插件。移除未配置处理器的 Tailwind 指令和依赖，保证构建无相关警告。PWA 清单引用实际存在的图标资源。

## 错误处理

FastAPI 将账号格式及请求值错误转换为 `400` JSON：`{"error": "..."}`。前端 API 客户端先按响应类型安全解析；即使服务端返回非 JSON，也保留 HTTP 状态与可读错误文本。

## 测试策略

1. Python FastAPI 集成测试覆盖静态资源、任意工作目录导入、400 JSON、选中账号、WebSocket 邮件和错误字段。
2. React/Vitest 测试覆盖账号文本同步、默认选择、选中/全部账号请求构建、WebSocket 协议解析。
3. Docker 元数据测试覆盖多阶段前端构建、依赖安装和 FastAPI 入口。
4. CI 执行 `pip install -r requirements.txt`、Python 全量测试、`npm ci`、React 测试、lint 和生产构建。
5. 每个修复阶段先运行新增测试确认失败，再做最小实现并提交。全量验证出现严重回归时回退到最近一次全绿提交。

## 完成标准

- 全新安装不需要 `--legacy-peer-deps`。
- FastAPI 根页面引用的所有本地资源返回 200。
- 无效账号请求返回 400 JSON。
- 选中账号只拉取一个账号，全部账号拉取全部账号。
- WebSocket 拉取后邮件列表获得真实邮件记录。
- Python、React 测试、lint、生产构建全部通过，构建日志不再出现 Tailwind/PWA 兼容警告。
