# API Reference

0.3.0 是单一自托管 Web/API 产品。默认监听 `127.0.0.1:8765`，无内置鉴权，不应直接暴露公网。

## GET /healthz

始终返回 HTTP 200：`{"status":"ok","version":"0.3.0","frontend":true}`。根路径在前端未构建时仍返回 503。

## 账号输入

所有业务请求必须提供 `account_text`，每行严格为 `email----password----client_id----refresh_token`。password 仅为输入兼容字段，解析后立即丢弃，不用于认证，也不持久化凭据或邮件。请求不能覆盖 Microsoft OAuth/IMAP 目标、端口、scope 或 timeout。

## POST /api/accounts

请求：`{"account_text":"user@outlook.com----password----client-id----refresh-token"}`。

响应只返回：`{"count":1,"accounts":[{"line":1,"email":"user@outlook.com"}]}`。

## POST /api/fetch

可选 `mailbox` 默认 `INBOX`、`limit` 默认 20（`0..100`）、`account`、`mock`、`stop_on_error`、`filter_recipient` 默认 true、`max_workers`（`1..16`，省略时最多 4）。请求体最大 1 MiB，读取超时 5 秒。

响应包含 `accounts`、`fetched`、`failed`、`rows`、`messages`。message 含服务端统一提取的验证码：

```json
{"subject":"安全验证码 123456","body_preview":"验证码是 123456","verification":{"code":"123456","source":"关键词附近","confidence":"high","provider":"generic","provider_label":"通用"}}
```

错误阶段为 `oauth`、`connect`、`auth`、`select`、`fetch` 或 `unknown`。

## POST /api/otp

默认 `limit=50`、`filter_recipient=false`。每封邮件保留 `subject`、`body_preview`、`sent_at`，并返回 `code`、`source`、`confidence`、`provider`、`provider_label`。

```json
{"rows":[{"email":"user@outlook.com","ok":true,"stage":null,"error":null}],"messages":[{"subject":"安全验证码 123456","body_preview":"验证码是 123456","sent_at":"2026-08-30T00:00:00+00:00","code":"123456","source":"关键词附近","confidence":"high","provider":"generic","provider_label":"通用"}]}
```

## WebSocket /ws/fetch

连接后发送与 `/api/fetch` 相同的 JSON。服务发送 `started`、每账号 `progress`/`account_failed`，最后发送 `completed`；协议错误使用 `error` 字段。浏览器 Origin 必须与 Host 同源或在服务端白名单中。
