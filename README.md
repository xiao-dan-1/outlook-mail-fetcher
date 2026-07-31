# Outlook Mail Fetcher

轻量级 Outlook 邮件拉取工具，支持 Web 控制台和 CLI。它通过 OAuth2 获取 access token，并使用 Outlook IMAP 拉取邮件，适合账号检查、邮件预览和本地调试。

## Features

- Web 控制台：粘贴账号、拉取邮件、即时预览；高级设置可关闭“按收件人过滤”。
- CLI：支持账号检查、模拟拉取、真实拉取、搜索和查看本地邮件。
- OAuth2 + IMAP：通过 XOAUTH2 登录 Outlook IMAP。
- 隐私友好：Web 结果只保存在当前浏览器会话内。
- Docker 部署：默认使用 GHCR 预构建镜像。

## Account Format

每行一个账号，格式为 `email----password----client_id----refresh_token`。

第一字段是目标收件地址，也可以带可选的 `mailto:` 前缀，例如 `mailto:PleasantPackey4209+b@outlook.com----password----client_id----refresh_token`。带 `+tag` 的地址会使用去掉标签后的基础邮箱（例如 `PleasantPackey4209@outlook.com`）完成 OAuth2/IMAP 登录。Web 高级设置中的“按收件人过滤”默认开启，此时按完整目标地址精确匹配邮件的 `To` 收件人，`limit` 在过滤后计数；关闭后则直接返回基础邮箱中所选邮箱目录的最新 `limit` 封邮件。

| 字段 | 说明 |
| --- | --- |
| `email` | 目标收件地址；支持可选 `mailto:` 前缀和 Outlook `+tag`。 |
| `password` | 订单附带密码；IMAP 登录不直接使用。 |
| `client_id` | Microsoft OAuth 应用 ID。 |
| `refresh_token` | 用于换取 IMAP OAuth2 access token。 |

## Quick Start
### 容器启动
```powershell
docker compose up -d
```
打开 `http://127.0.0.1:8765/`。
### 本地启动
```powershell
python -m pip install -r requirements.txt
Push-Location frontend
npm ci
npm run build
Pop-Location
python -m mail_receiver.fastapi_server --host 127.0.0.1 --port 8765
```
生产页面由 FastAPI 提供 React 构建产物，并通过 WebSocket 推送账号级拉取进度。开发前端时可分别启动后端和 Vite：
```powershell
python -m mail_receiver.fastapi_server --host 127.0.0.1 --port 8765
Push-Location frontend
npm run dev
```
开发页面地址为 `http://127.0.0.1:5173/`，Vite 会把 `/api` 和 `/ws` 代理到 `8765`。原标准库调试页面仍可通过 `python -m mail_receiver.web` 启动。

## Docker
默认 GHCR 镜像：`ghcr.io/xiao-dan-1/outlook-mail-fetcher:latest`。
修改端口只改左侧宿主机端口：
```yaml
ports:
  - "9876:8765"
```
访问 `http://127.0.0.1:9876/`。
常用命令：
```powershell
docker compose up -d
docker compose logs -f outlook-mail-fetcher
docker compose down
```

### Update

```powershell
docker compose pull && docker compose up -d
git pull
docker compose -f docker-compose.yml -f docker-compose.build.yml up -d --build
```

第一行用于更新 GHCR 预构建镜像；后两行用于更新本地源码构建。本地构建使用 Node.js 22 生成 React 资源，并使用 `python:3.11-slim` 运行 FastAPI；如需替换基础镜像，修改 `docker-compose.build.yml` 中的 `NODE_IMAGE` 或 `PYTHON_IMAGE`。

`mail_store.sqlite3` 是 CLI 默认用于持久化邮件的本地 SQLite 数据库；Docker Web 部署不读取也不写入它。

## CLI

检查账号格式：

```powershell
python -m mail_receiver.cli inspect-accounts accounts.txt
```

使用模拟邮件跑通流程：

```powershell
python -m mail_receiver.cli fetch accounts.txt --mock --limit 3
python -m mail_receiver.cli search --query welcome
python -m mail_receiver.cli show 1
```

真实拉取邮件并写入 SQLite：

```powershell
python -m mail_receiver.cli fetch accounts.txt --limit 10 --debug
```

只处理一个账号：

```powershell
python -m mail_receiver.cli fetch accounts.txt --account user@outlook.com --limit 1 --debug
```

常用参数如下，`--db` 和 `--debug` 可放在子命令前或后。`show <id> --raw`（即 `show --raw` 模式）直接输出原始字节，重定向无损且不追加换行。

| 参数 | 说明 |
| --- | --- |
| `--mailbox INBOX` | 邮箱目录，默认 `INBOX`。 |
| `--limit 20` | 每个账号最多拉取的邮件数。 |
| `--account user@outlook.com` | 只处理指定目标收件地址；可带 `mailto:` 前缀。 |
| `--mock` | 使用本地模拟邮件。 |
| `--max-workers 4` | 多账号并发数，范围 `1..16`，默认最多并发 4 个账号。 |
| `--db path\to\mail.sqlite3` | SQLite 数据库路径。 |
| `--debug` | 输出详细日志。 |

## Data and Privacy

- Web 控制台不写入 SQLite、`localStorage` 或 `sessionStorage`。
- Web 结果只保存在前端内存中；刷新页面会清空。
- CLI `fetch` 会把邮件摘要、正文预览和原始 RFC822 保存到 SQLite。
- 日志和界面只展示脱敏后的账号信息。

## Development
当前版本：`0.2.3`。更新记录写在 [CHANGELOG.md](CHANGELOG.md)。发布前先将待发布提交合并到 `main`；测试通过后依次执行 `git push origin main`、`git tag -a v0.2.3 -m "Release v0.2.3"`、`git push origin v0.2.3`，GitHub Actions 会发布同名 GHCR 镜像。CLI 和兼容调试服务器仍只使用 Python 标准库；生产 Web 入口依赖 `requirements.txt` 中的 FastAPI 与 Uvicorn。CI 使用 Python 3.11 和 Node.js 22，并依次执行 React 测试、lint、生产构建、Python 测试和旧静态前端回归测试，测试通过后才构建或发布 Docker 镜像。

```powershell
python -m pip install -r requirements-dev.txt
python -m unittest discover -s tests
Push-Location frontend
npm ci
npm run test
npm run lint
npm run build
Pop-Location
```

## License

MIT License. See [MIT License](LICENSE).
