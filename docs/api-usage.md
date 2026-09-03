# API 使用示例

服务默认 `http://127.0.0.1:8765`，仅 loopback、无内置鉴权，不应直接暴露公网。

## 启动与健康检查

```powershell
python -m pip install -r requirements.txt
Push-Location frontend; npm ci; npm run build; Pop-Location
python -m mail_receiver.fastapi_server --host 127.0.0.1 --port 8765
Invoke-RestMethod http://127.0.0.1:8765/healthz
```

## Fetch

```powershell
$body = @{ account_text = "demo@example.com----password----client-id----refresh-token"; limit = 5; filter_recipient = $true } | ConvertTo-Json
Invoke-RestMethod -Uri http://127.0.0.1:8765/api/fetch -Method Post -ContentType application/json -Body $body
```

请求体最大 1 MiB，账号最多 256 个，`max_workers` 范围 `1..16`。Microsoft OAuth/IMAP 目标由服务固定，请求不能覆盖。

## OTP

```powershell
$body = @{ account_text = "demo@example.com----password----client-id----refresh-token" } | ConvertTo-Json
Invoke-RestMethod -Uri http://127.0.0.1:8765/api/otp -Method Post -ContentType application/json -Body $body
```

默认 `limit=50`、`filter_recipient=false`。每封邮件返回 `subject`、`body_preview`、`sent_at` 及服务端统一提取的 `code`、`source`、`confidence`、`provider`、`provider_label`。

```json
{"subject":"安全验证码 123456","body_preview":"验证码是 123456","sent_at":"2026-08-30T00:00:00+00:00","code":"123456","source":"关键词附近","confidence":"high","provider":"generic","provider_label":"通用"}
```

## Docker 与开发

`docker compose up -d` 启动服务，健康检查使用 `/healthz`。源码开发可同时运行 FastAPI 与 `npm run dev`，Vite 代理 `/api` 和 `/ws`；更新镜像使用 `docker compose pull && docker compose up -d`。
