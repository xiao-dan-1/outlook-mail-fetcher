# Outlook Mail Fetcher

当前版本：`0.3.0`。这是默认绑定 loopback 的自托管 React/Vite + FastAPI Outlook fetch 与 OTP 应用。

## 功能与安全边界

- 端点：`POST /api/accounts`、`POST /api/fetch`、`POST /api/otp`、`WS /ws/fetch`、`GET /healthz`。
- 每个业务请求必须提供 `email----password----client_id----refresh_token`。password 仅为输入兼容字段，解析后立即丢弃，不认证、不持久化账号或邮件。
- Microsoft OAuth/IMAP 目标、端口和超时由服务固定，请求不能覆盖。默认无内置鉴权且只监听本机；对外部署必须自行提供认证、TLS 和网络访问控制，不应直接暴露公网。

## 快速开始

```powershell
python -m pip install -r requirements.txt
Push-Location frontend; npm ci; npm run build; Pop-Location
python -m mail_receiver.fastapi_server --host 127.0.0.1 --port 8765
```

开发时运行 `npm run dev`，Vite 代理 `/api` 与 `/ws`。`/api/fetch` 默认每账号 20 封、范围 `0..100`；`/api/otp` 默认 50 封且关闭收件人过滤；账号最多 256 个，`max_workers` 为 `1..16`（省略时最多 4），JSON 请求体最大 1 MiB，读取超时 5 秒。错误阶段为 `oauth`、`connect`、`auth`、`select`、`fetch` 或 `unknown`。

## Docker

```powershell
docker compose up -d
docker compose pull && docker compose up -d
```

容器健康检查使用 `/healthz`。完整 API 见 [docs/api.md](docs/api.md) 和 [docs/api-usage.md](docs/api-usage.md)。更新记录见 [CHANGELOG.md](CHANGELOG.md)。许可为 [MIT](LICENSE)（[MIT License](LICENSE)）。
