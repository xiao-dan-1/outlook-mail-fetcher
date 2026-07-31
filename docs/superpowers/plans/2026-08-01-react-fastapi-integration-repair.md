# React/FastAPI Integration Repair Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Make the React/FastAPI path deployable, contract-correct, non-blocking, and covered by automated tests.

**Architecture:** FastAPI becomes the Docker Web entrypoint and serves a Vite build from a path derived from `__file__`. HTTP and WebSocket paths share validation and message serialization; React uses Zustand as the account-text source and applies a typed WebSocket protocol to the store.

**Tech Stack:** Python 3.11+, FastAPI, Uvicorn, React 18, TypeScript, Vite 6, Vitest, Docker multi-stage builds, GitHub Actions.

---

### Task 1: FastAPI runtime and protocol

**Files:**
- Create: `tests/test_fastapi_server.py`
- Modify: `mail_receiver/fastapi_server.py`
- Modify: `requirements.txt`

- [ ] **Step 1: Write failing FastAPI tests**

Add tests that assert:

```python
def test_invalid_account_text_returns_json_400():
    response = client.post("/api/accounts", json={"account_text": "bad"})
    assert response.status_code == 400
    assert "error" in response.json()

def test_vite_assets_are_served_from_root():
    html = client.get("/").text
    asset_path = re.search(r'src="([^"]+/assets/[^"]+\.js)"', html).group(1)
    assert client.get(asset_path).status_code == 200

def test_websocket_selected_account_sends_serialized_messages():
    # Patch the fetch boundary, send two accounts plus account="a@example.com",
    # then assert one fetch call and a progress event containing message objects.
```

- [ ] **Step 2: Run tests and verify RED**

Run:

```powershell
python -m unittest tests.test_fastapi_server -v
```

Expected: failures for 500 validation, `/assets` 404, incorrect WebSocket message schema, and event-loop blocking implementation.

- [ ] **Step 3: Implement the minimal backend repair**

Implement:

```python
FRONTEND_DIST_DIR = Path(__file__).resolve().parents[1] / "frontend" / "dist"

@app.exception_handler(ValueError)
async def value_error_handler(_request: Request, exc: ValueError):
    return JSONResponse(status_code=400, content={"error": str(exc)})

result = await asyncio.to_thread(fetcher.fetch, account, options, FetchDiagnostics())
messages = [email_record_to_dict(record, next_id=index) ...]
await manager.send_progress(websocket, {"status": "progress", "fetched": len(messages), "messages": messages, ...})

app.mount("/", StaticFiles(directory=FRONTEND_DIST_DIR, html=True), name="frontend")
```

Add `main()` using Uvicorn and pin FastAPI/Uvicorn in `requirements.txt`.

- [ ] **Step 4: Run targeted and full Python tests**

```powershell
python -m unittest tests.test_fastapi_server -v
python -m unittest discover -s tests
```

Expected: all tests pass.

- [ ] **Step 5: Commit**

```powershell
git add requirements.txt mail_receiver/fastapi_server.py tests/test_fastapi_server.py
git commit -m "fix: repair FastAPI runtime and WebSocket protocol"
```

### Task 2: React state and WebSocket integration

**Files:**
- Create: `frontend/src/api/fetchProtocol.ts`
- Create: `frontend/src/api/fetchProtocol.test.ts`
- Create: `frontend/src/stores/appStore.test.ts`
- Modify: `frontend/src/components/AccountInput.tsx`
- Modify: `frontend/src/components/OperationPanel.tsx`
- Modify: `frontend/src/hooks/useWebSocket.ts`
- Modify: `frontend/src/stores/appStore.ts`
- Modify: `frontend/src/types/index.ts`
- Modify: `frontend/package.json`
- Modify: `frontend/package-lock.json`

- [ ] **Step 1: Add Vitest and failing protocol/store tests**

Tests must assert:

```typescript
expect(buildFetchPayload({ scope: 'selected', selectedAccountEmail: 'a@example.com', ... }))
  .toMatchObject({ account: 'a@example.com' });
expect(buildFetchPayload({ scope: 'all', ... })).not.toHaveProperty('account');

useAppStore.getState().setAccounts(accounts, rawText);
expect(useAppStore.getState().accountText).toBe(rawText);
expect(useAppStore.getState().selectedAccountEmail).toBe(accounts[0].email);
```

- [ ] **Step 2: Run tests and verify RED**

```powershell
cd frontend
npm run test
```

Expected: missing protocol module and incorrect store behavior.

- [ ] **Step 3: Implement typed protocol and single account-text source**

Implement `buildFetchPayload`, use the Zustand `accountText` in `AccountInput`, default selection in `setAccounts`, and add an account `<select>` to `OperationPanel`. Apply progress events by calling `addMessages` and use `fetched` for counts. Build WebSocket URLs with `wss:` on HTTPS.

- [ ] **Step 4: Verify frontend tests, typecheck and lint**

```powershell
npm run test
npm run build
npm run lint
```

Expected: all commands exit zero without unused-variable warnings.

- [ ] **Step 5: Commit**

```powershell
git add frontend
git commit -m "fix: connect React account state and WebSocket results"
```

### Task 3: Compatible frontend dependency and PWA build

**Files:**
- Modify: `frontend/package.json`
- Modify: `frontend/package-lock.json`
- Modify: `frontend/vite.config.ts`
- Modify: `frontend/src/index.css`
- Modify: `frontend/src/App.css`
- Modify: `frontend/public/favicon.svg`

- [ ] **Step 1: Record the failing clean-install/build checks**

```powershell
Remove-Item -Recurse -Force node_modules
npm ci
npm run build
```

Expected before repair: peer dependency conflict or PWA/Rolldown and unresolved Tailwind warnings.

- [ ] **Step 2: Align compatible versions**

Set React/ReactDOM to 18.3.1, Vite to 6.3.5 and `@vitejs/plugin-react` to 4.4.1. Remove Tailwind dependency and unused `@tailwind` directives. Configure the PWA manifest to reference existing icon files and use same-origin runtime API patterns.

- [ ] **Step 3: Verify clean install and warning-free build**

```powershell
npm ci
npm run test
npm run lint
npm run build
```

Expected: all exit zero and no peer, Tailwind, or Rolldown compatibility warnings.

- [ ] **Step 4: Commit**

```powershell
git add frontend
git commit -m "fix: align frontend build and PWA dependencies"
```

### Task 4: Docker and CI production path

**Files:**
- Modify: `Dockerfile`
- Modify: `.github/workflows/docker-image.yml`
- Modify: `tests/test_docker_deployment.py`
- Modify: `README.md`
- Modify: `CHANGELOG.md`

- [ ] **Step 1: Add failing deployment metadata tests**

Assert the Dockerfile contains a Node builder, `npm ci`, `npm run build`, requirements installation, copied frontend dist, and `mail_receiver.fastapi_server`. Assert CI installs Python requirements and runs frontend install/test/lint/build.

- [ ] **Step 2: Run deployment tests and verify RED**

```powershell
python -m unittest tests.test_docker_deployment -v
```

Expected: failures against the legacy Docker and incomplete CI workflow.

- [ ] **Step 3: Implement Docker and CI changes**

Use a Node 22 builder stage and Python 3.11 runtime. Install `requirements.txt`, copy Python sources and built React assets, retain the health check, and launch FastAPI. Update CI and user documentation to match the actual production path.

- [ ] **Step 4: Verify deployment tests**

```powershell
python -m unittest tests.test_docker_deployment -v
```

Expected: all pass.

- [ ] **Step 5: Commit**

```powershell
git add Dockerfile .github/workflows/docker-image.yml tests/test_docker_deployment.py README.md CHANGELOG.md
git commit -m "build: ship React frontend with FastAPI"
```

### Task 5: Full repair loop and release-quality verification

**Files:**
- Modify only files required by discovered regressions.

- [ ] **Step 1: Run the complete verification loop**

```powershell
python -m unittest discover -s tests
cd frontend
npm ci
npm run test
npm run lint
npm run build
```

- [ ] **Step 2: Run runtime probes**

Use FastAPI `TestClient` to verify root assets, manifest, 400 JSON, selected-account WebSocket behavior, message payloads, and error fields.

- [ ] **Step 3: Handle regressions**

For each failure, add or tighten a regression test, verify it fails, make one minimal fix, and rerun the smallest relevant suite. If a change creates a severe cross-system regression, run `git reset --hard <last-green-commit>` in this isolated branch and re-implement with a smaller change.

- [ ] **Step 4: Final commit if verification required fixes**

```powershell
git add <verified-files>
git commit -m "fix: resolve integration verification regressions"
```

- [ ] **Step 5: Confirm clean branch**

```powershell
git status --short --branch
git log --oneline --decorate -8
```

Expected: clean worktree with all repair commits on `codex/fix-react-fastapi-integration`.
