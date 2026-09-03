# Outlook Mail Fetcher frontend

普通 React/Vite SPA，通过同源 FastAPI 调用 `/api/accounts`、`/api/fetch`、`/api/otp`、`/ws/fetch`，并从 `/healthz` 显示版本。

```powershell
npm ci
npm run dev
```

生产构建：`npm run build`。前端不保存账号凭据或邮件；服务默认仅监听 loopback，公网部署请自行配置认证、TLS 和网络访问控制。
