# Recipient Filter Toggle Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add a default-enabled Advanced Settings toggle that can return the newest mailbox messages without filtering their `To` recipients.

**Architecture:** Carry one strict `filter_recipient` boolean from the maintained Web clients through the HTTP/WebSocket request adapters and shared `AccountFetchOptions` boundary into the IMAP client. The enabled branch preserves the current `HEADER TO` search plus exact local match; the disabled branch searches `ALL` and parses the newest records without recipient matching.

**Tech Stack:** Python 3.11 standard library, FastAPI WebSocket adapter, vanilla HTML/CSS/JavaScript, React 19, TypeScript, Zustand, unittest, Node.js runtime tests, Docker Compose.

---

## File Map

- `mail_receiver/application.py`: shared account-fetch option contract.
- `mail_receiver/mail_fetching.py`: adapter that forwards shared options to the IMAP client.
- `mail_receiver/imap_client.py`: filtered and unfiltered UID search and message-selection behavior.
- `mail_receiver/web.py`: strict HTTP request parsing and option construction.
- `mail_receiver/fastapi_server.py`: strict WebSocket request parsing and option construction.
- `mail_receiver/static/index.html`: deployed Advanced Settings control.
- `mail_receiver/static/app.js`: deployed UI element state and request payload.
- `mail_receiver/static/app.css`: generic advanced-toggle styling.
- `frontend/src/stores/appStore.ts`: React UI setting state and default.
- `frontend/src/types/index.ts`: typed request field.
- `frontend/src/components/OperationPanel.tsx`: React Advanced Settings toggle and WebSocket payload.
- `frontend/src/App.css`: React control styling.
- `tests/test_imap_client.py`: observable IMAP command and result behavior.
- `tests/test_web.py`: HTTP validation and option propagation.
- `tests/test_static_ui.py`: deployed and React source integration contracts.
- `tests/frontend_account_validation_runtime.test.js`: deployed UI request payload behavior.
- `docs/api.md`, `README.md`, `CHANGELOG.md`: public behavior documentation.

### Task 1: Core IMAP Filtering Option

**Files:**
- Modify: `tests/test_imap_client.py`
- Modify: `mail_receiver/application.py`
- Modify: `mail_receiver/mail_fetching.py`
- Modify: `mail_receiver/imap_client.py`

- [ ] **Step 1: Write the failing unfiltered IMAP test**

Add a test beside the existing alias fetch tests that prepares messages with
unrelated `To` values, calls `fetch_messages(..., filter_recipient=False)`, and
asserts both the records and wire command:

```python
def test_unfiltered_fetch_searches_all_and_returns_newest_messages(self) -> None:
    target = "PleasantPackey4209+b@outlook.com"
    InstrumentedIMAP.reset(count=0)
    InstrumentedIMAP.messages = [
        ("1", _raw_message_to("1", "first@example.com")),
        ("2", _raw_message_to("2", "second@example.com")),
        ("3", _raw_message_to("3", "third@example.com")),
    ]

    with patch(
        "mail_receiver.imap_client.refresh_access_token",
        return_value=SimpleNamespace(access_token="access-token"),
    ), patch("mail_receiver.imap_client.imaplib.IMAP4_SSL", InstrumentedIMAP):
        records = fetch_messages(_account(target), limit=2, filter_recipient=False)

    self.assertEqual([record.uid for record in records], ["2", "3"])
    self.assertIn(
        ("UID", "SEARCH", None, "ALL"),
        InstrumentedIMAP.instances[0].commands,
    )
    self.assertNotIn(
        ("UID", "SEARCH", None, "HEADER", "TO", target),
        InstrumentedIMAP.instances[0].commands,
    )
```

- [ ] **Step 2: Run the focused test and verify RED**

Run:

```powershell
python -m unittest discover -s tests -p "test_imap_client.py" -v
```

Expected: the new test errors because `fetch_messages` does not accept
`filter_recipient`, while existing tests remain green.

- [ ] **Step 3: Add the shared option and forwarding**

Append the defaulted option to `AccountFetchOptions`:

```python
filter_recipient: bool = True
```

Forward it from `OutlookAccountMailFetcher.fetch`:

```python
filter_recipient=options.filter_recipient,
```

Add the keyword argument to `fetch_messages` and to its internal `FetchOptions`:

```python
filter_recipient: bool = True,
```

- [ ] **Step 4: Generalize UID search and record parsing**

Change `_search_message_uids` to accept `recipient: str | None` and select one
wire command:

```python
search_args = (
    ("SEARCH", None, "HEADER", "TO", recipient)
    if recipient is not None
    else ("SEARCH", None, "ALL")
)
status, data = _imap_operation(
    "search message UIDs",
    lambda: client.uid(*search_args),
)
```

Rename `_fetch_recent_matching_records_by_uid` to
`_fetch_recent_records_by_uid`, pass `filter_recipient`, and choose the search
and parser without duplicating the batching loop:

```python
candidate_uids = _timed_stage(
    diagnostics,
    "fetch",
    lambda: _search_message_uids(
        client,
        recipient=account_email if filter_recipient else None,
    ),
)

if filter_recipient:
    batch_records = _records_from_matching_payloads(
        payloads,
        target_recipient=account_email,
        account_email=account_email,
        mailbox=mailbox,
        uidvalidity=uidvalidity,
        message_parser=message_parser,
    )
else:
    batch_records = _records_from_message_payloads(
        payloads,
        account_email=account_email,
        mailbox=mailbox,
        uidvalidity=uidvalidity,
        message_parser=message_parser,
    )
```

Keep numeric UID sorting, deduplication, diagnostics, ascending return order,
and the existing `limit <= 0` early return unchanged.

- [ ] **Step 5: Run core tests and verify GREEN**

Run:

```powershell
python -m unittest discover -s tests -p "test_imap_client.py" -v
python -m unittest discover -s tests -p "test_application.py" -v
```

Expected: all tests pass, including existing alias exact-match tests and the new
`SEARCH ALL` test.

- [ ] **Step 6: Commit the core behavior**

```powershell
git add -- tests/test_imap_client.py mail_receiver/application.py mail_receiver/mail_fetching.py mail_receiver/imap_client.py
git commit -m "feat: make recipient filtering optional"
```

### Task 2: HTTP and WebSocket Request Contract

**Files:**
- Modify: `tests/test_web.py`
- Modify: `tests/test_architecture.py`
- Modify: `mail_receiver/web.py`
- Modify: `mail_receiver/fastapi_server.py`

- [ ] **Step 1: Write failing HTTP contract tests**

Extend the strict boolean field table:

```python
for name in ("mock", "include_raw", "stop_on_error", "filter_recipient"):
```

Add a propagation test beside the IMAP timeout propagation test:

```python
def test_fetch_passes_disabled_recipient_filter_to_core_client(self) -> None:
    config = WebConfig()
    seen_kwargs = {}

    def fake_fetch(_account, **kwargs):
        seen_kwargs.update(kwargs)
        return []

    with patch("mail_receiver.web.fetch_messages", side_effect=fake_fetch):
        result = fetch_data(
            {
                "account_text": "user@outlook.com----secret----client----refresh-token",
                "limit": 1,
                "filter_recipient": False,
            },
            config,
        )

    self.assertEqual(result["failed"], 0)
    self.assertIs(seen_kwargs["filter_recipient"], False)
```

Add a second call without the field and assert the forwarded value is `True`.

- [ ] **Step 2: Write a failing FastAPI source contract test**

In `tests/test_architecture.py`, read `mail_receiver/fastapi_server.py` and
assert the WebSocket adapter uses the same strict parser and forwards the value:

```python
self.assertIn(
    'filter_recipient = payload_bool(data, "filter_recipient", True)',
    source,
)
self.assertIn("filter_recipient=filter_recipient", source)
```

- [ ] **Step 3: Run contract tests and verify RED**

```powershell
python -m unittest discover -s tests -p "test_web.py" -v
python -m unittest discover -s tests -p "test_architecture.py" -v
```

Expected: failures show that the request field is neither parsed nor forwarded.

- [ ] **Step 4: Implement strict request parsing**

In `fetch_data`, parse and forward the option:

```python
filter_recipient = payload_bool(payload, "filter_recipient", True)

options = AccountFetchOptions(
    # existing fields
    filter_recipient=filter_recipient,
)
```

In `websocket_fetch`, use the already imported `payload_bool` and pass the same
value into `AccountFetchOptions`:

```python
filter_recipient = payload_bool(data, "filter_recipient", True)

options = AccountFetchOptions(
    # existing fields
    filter_recipient=filter_recipient,
)
```

The existing outer WebSocket exception handler sends the resulting validation
message as a progress event with `status: "error"` before any fetcher runs.

- [ ] **Step 5: Run request tests and verify GREEN**

Run the two commands from Step 3. Expected: all pass.

- [ ] **Step 6: Commit request support**

```powershell
git add -- tests/test_web.py tests/test_architecture.py mail_receiver/web.py mail_receiver/fastapi_server.py
git commit -m "feat: expose recipient filter setting"
```

### Task 3: Deployed Static Advanced Setting

**Files:**
- Modify: `tests/test_static_ui.py`
- Modify: `tests/frontend_account_validation_runtime.test.js`
- Modify: `mail_receiver/static/index.html`
- Modify: `mail_receiver/static/app.js`
- Modify: `mail_receiver/static/app.css`

- [ ] **Step 1: Write failing markup and payload contracts**

Add a static UI test that asserts:

```python
self.assertIn('id="filterRecipientToggle"', html)
self.assertRegex(html, r'id="filterRecipientToggle"[^>]*\bchecked\b')
self.assertIn('<strong>按收件人过滤</strong>', html)
self.assertIn('filterRecipientToggle: document.getElementById("filterRecipientToggle")', js)
self.assertIn('filter_recipient: Boolean(el.filterRecipientToggle?.checked)', js)
```

Update the existing style assertions in `tests/test_static_ui.py` from
`.raw-fetch-toggle` to `.advanced-toggle`; retain every current geometry,
contrast, checked-state, focus, dark-theme, and mobile assertion.

Extend the runtime harness to create `filterRecipientToggle` with
`checked = true`. In the valid-fetch runtime test, assert the outgoing JSON has
`filter_recipient === true`, then set it to false, fetch again, and assert the
second request has `filter_recipient === false`.

- [ ] **Step 2: Run UI tests and verify RED**

```powershell
python -m unittest discover -s tests -p "test_static_ui.py" -v
node --test tests/frontend_account_validation_runtime.test.js
```

Expected: failures report the missing element and request property.

- [ ] **Step 3: Add the default-enabled Advanced Settings toggle**

Add this label before the complete-raw toggle and update the Advanced Settings
summary copy to include filtering:

```html
<label class="advanced-toggle" title="只返回 To 中精确匹配目标地址的邮件。">
  <input id="filterRecipientToggle" type="checkbox" checked />
  <span>
    <strong>按收件人过滤</strong>
    <small>精确匹配 To</small>
  </span>
</label>
```

Move the existing raw toggle onto the generic `advanced-toggle` class and
replace the CSS selectors that style `.raw-fetch-toggle` with
`.advanced-toggle`. Preserve the existing checked, hover, focus, dark-theme,
and responsive behavior.

- [ ] **Step 4: Send and stabilize the setting**

Add the element reference and include the explicit field in `actionPayload`:

```javascript
filterRecipientToggle: document.getElementById("filterRecipientToggle"),

const payload = {
  ...payloadBase(),
  mailbox: el.mailboxInput.value.trim() || "INBOX",
  limit: normalizeLimit(el.limitInput.value),
  filter_recipient: Boolean(el.filterRecipientToggle?.checked),
};
```

During `setBusy`, disable both advanced-setting checkbox inputs and restore them
when the operation finishes:

```javascript
for (const input of [el.filterRecipientToggle, el.rawFetchToggle].filter(Boolean)) {
  input.disabled = busy;
}
```

Because retries call `actionPayload`, they automatically use the current toggle
state and require no parallel payload implementation.

- [ ] **Step 5: Run deployed UI tests and verify GREEN**

Run the two commands from Step 2. Expected: all pass.

- [ ] **Step 6: Commit the deployed UI**

```powershell
git add -- tests/test_static_ui.py tests/frontend_account_validation_runtime.test.js mail_receiver/static/index.html mail_receiver/static/app.js mail_receiver/static/app.css
git commit -m "feat: add recipient filter toggle"
```

### Task 4: React Advanced Setting Parity

**Files:**
- Modify: `tests/test_static_ui.py`
- Modify: `frontend/src/types/index.ts`
- Modify: `frontend/src/stores/appStore.ts`
- Modify: `frontend/src/components/OperationPanel.tsx`
- Modify: `frontend/src/App.css`

- [ ] **Step 1: Write a failing React source contract**

Read the React files in `tests/test_static_ui.py` and assert:

```python
self.assertIn("filterRecipient: boolean", store_source)
self.assertIn("filterRecipient: true", store_source)
self.assertIn("filter_recipient?: boolean", types_source)
self.assertIn("filter_recipient: filterRecipient", operation_source)
self.assertIn("按收件人过滤", operation_source)
```

- [ ] **Step 2: Run the source contract and verify RED**

```powershell
python -m unittest discover -s tests -p "test_static_ui.py" -v
```

Expected: the React setting and payload assertions fail.

- [ ] **Step 3: Add typed state and request field**

Add to `FetchOptions`:

```typescript
filter_recipient?: boolean;
```

Add to `AppState`, its actions, initial state, and `resetAll`:

```typescript
filterRecipient: boolean;
setFilterRecipient: (enabled: boolean) => void;

filterRecipient: true,
setFilterRecipient: (filterRecipient) => set({ filterRecipient }),
```

- [ ] **Step 4: Render the React control and send the field**

Select the setting and setter in `OperationPanel`, add
`filter_recipient: filterRecipient` to `startFetch`, add `filterRecipient` to
the callback dependencies, and render:

```tsx
<details className="react-advanced-settings">
  <summary>高级设置</summary>
  <label className="react-advanced-toggle">
    <input
      type="checkbox"
      checked={filterRecipient}
      onChange={(event) => setFilterRecipient(event.target.checked)}
      disabled={busy}
    />
    <span>
      <strong>按收件人过滤</strong>
      <small>精确匹配 To</small>
    </span>
  </label>
</details>
```

Add restrained `react-advanced-settings` and `react-advanced-toggle` rules to
`frontend/src/App.css`, keeping the panel layout stable at mobile widths.

- [ ] **Step 5: Verify React parity**

```powershell
python -m unittest discover -s tests -p "test_static_ui.py" -v
npm run build
npm run lint
```

Run the npm commands from `frontend/`. Expected: build and lint exit 0; the two
pre-existing unused-variable warnings may remain.

- [ ] **Step 6: Commit React parity**

```powershell
git add -- tests/test_static_ui.py frontend/src/types/index.ts frontend/src/stores/appStore.ts frontend/src/components/OperationPanel.tsx frontend/src/App.css
git commit -m "feat: align React recipient filter setting"
```

### Task 5: Documentation and Full Verification

**Files:**
- Modify: `docs/api.md`
- Modify: `README.md`
- Modify: `CHANGELOG.md`

- [ ] **Step 1: Document the contract**

Add `filter_recipient` to the shared request table and `/api/fetch` example:

```json
"filter_recipient": true
```

Document that `true` performs exact `To` filtering and `false` returns the
newest selected-mailbox messages regardless of recipient. Update README Web
behavior and add one `[Unreleased]` changelog bullet.

- [ ] **Step 2: Run complete verification**

```powershell
python -m unittest discover -s tests
npm run build
npm run lint
git diff --check
```

Run npm commands from `frontend/`. Expected: 0 test failures, build exit 0, lint
exit 0 with at most the two known warnings, and no whitespace errors.

- [ ] **Step 3: Build and run the local Docker smoke image**

Try the repository build first:

```powershell
docker compose -f docker-compose.yml -f docker-compose.build.yml up -d --build
```

If the previously observed Docker Hub DNS failure recurs, use the already
published `v0.2.1` runtime image as a local-only base and overlay the current
`mail_receiver` directory, then start the compose service with `--no-build`.
Verify:

```powershell
docker compose ps
Invoke-RestMethod http://127.0.0.1:8765/api/config
Invoke-WebRequest http://127.0.0.1:8765/
```

Expected: container is healthy, `/api/config` returns HTTP 200, and the root
returns HTML containing `filterRecipientToggle`.

- [ ] **Step 4: Commit documentation**

```powershell
git add -- docs/api.md README.md CHANGELOG.md
git commit -m "docs: describe recipient filter setting"
```

- [ ] **Step 5: Final repository check**

```powershell
git status --short --branch
git log -6 --oneline
```

Expected: clean worktree with the feature commits ahead of `origin/main`. Do not
push, tag, or bump the release version unless the user requests a release.
