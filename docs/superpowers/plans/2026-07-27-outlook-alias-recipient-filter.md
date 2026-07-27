# Outlook Alias Recipient Filtering Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Accept tagged Outlook recipient addresses, authenticate through their untagged mailbox, and return the newest `limit` messages whose `To` header exactly matches the tagged address.

**Architecture:** Keep `Account.email` as the public target identity and derive `Account.login_email` for XOAUTH2. Narrow candidates with IMAP `SEARCH HEADER To`, then validate RFC addresses locally while scanning UID batches from newest to oldest until the post-filter limit is satisfied.

**Tech Stack:** Python 3.11 standard library (`dataclasses`, `email`, `imaplib`, `unittest`), Node.js built-in test runner, React 19, TypeScript 6, Vite 8.

---

## File Structure

- `mail_receiver/accounts.py`: normalize the target address and derive the private login identity.
- `mail_receiver/message_parsing.py`: parse and compare structured `To` addresses.
- `mail_receiver/imap_client.py`: authenticate with the base mailbox, search by target alias, and fill the filtered limit in bounded UID batches.
- `frontend/src/components/AccountInput.tsx`: validate `mailto:`-prefixed account input in the React UI.
- `mail_receiver/static/app.js`: keep the stdlib Web UI validator behavior aligned with React and the backend.
- `README.md`, `docs/api.md`, `CHANGELOG.md`: document the new first-field semantics and limit behavior.
- `tests/test_accounts.py`, `tests/test_message_parsing.py`, `tests/test_imap_client.py`, `tests/test_web.py`, `tests/frontend_account_validation_runtime.test.js`: protect parsing, authentication, filtering, API identity, and browser validation.

### Task 1: Separate Target And Login Email Identities

**Files:**
- Modify: `mail_receiver/accounts.py`
- Test: `tests/test_accounts.py`

- [ ] **Step 1: Write failing account normalization tests**

Add these methods to `AccountParsingTests`:

```python
def test_parse_mailto_tagged_address_preserves_target_and_derives_login(self) -> None:
    account = parse_accounts(
        [
            "MAILTO:PleasantPackey4209+b@outlook.com"
            "----secret----client-id----refresh-token"
        ]
    )[0]

    self.assertEqual(account.email, "PleasantPackey4209+b@outlook.com")
    self.assertEqual(account.login_email, "PleasantPackey4209@outlook.com")

def test_plain_address_uses_same_target_and_login_email(self) -> None:
    account = parse_accounts(
        ["user@outlook.com----secret----client-id----refresh-token"]
    )[0]

    self.assertEqual(account.email, "user@outlook.com")
    self.assertEqual(account.login_email, "user@outlook.com")

def test_filter_accepts_mailto_prefix_for_selected_target(self) -> None:
    account = Account(
        "PleasantPackey4209+b@outlook.com",
        "password",
        "client-id",
        "refresh-token",
        1,
    )

    self.assertEqual(
        filter_accounts_by_email(
            [account],
            "mailto:pleasantpackey4209+B@OUTLOOK.COM",
        ),
        [account],
    )
```

- [ ] **Step 2: Run the focused tests and verify RED**

Run:

```powershell
python -m unittest tests.test_accounts.AccountParsingTests.test_parse_mailto_tagged_address_preserves_target_and_derives_login tests.test_accounts.AccountParsingTests.test_plain_address_uses_same_target_and_login_email tests.test_accounts.AccountParsingTests.test_filter_accepts_mailto_prefix_for_selected_target
```

Expected: FAIL because `mailto:` is rejected, `Account.login_email` is absent, and selected account normalization is absent.

- [ ] **Step 3: Implement target normalization and the derived login property**

Add a focused helper and property in `mail_receiver/accounts.py`:

```python
MAILTO_PREFIX_RE = re.compile(r"^mailto:", re.IGNORECASE)


def normalize_account_email(value: str) -> str:
    return MAILTO_PREFIX_RE.sub("", value.strip(), count=1).strip()


@dataclass(frozen=True)
class Account:
    email: str
    password: str
    client_id: str
    refresh_token: str
    source_line: int

    @property
    def login_email(self) -> str:
        local_part, separator, domain = self.email.rpartition("@")
        if not separator:
            return self.email
        base_local_part = local_part.split("+", 1)[0]
        return f"{base_local_part}@{domain}"
```

In `parse_account_line`, normalize only the first field before validation:

```python
raw_email, password, client_id, refresh_token = [
    part.strip() for part in parts
]
email = normalize_account_email(raw_email)
```

In `filter_accounts_by_email`, normalize the selector while preserving case-insensitive comparison:

```python
normalized_email = normalize_account_email(selected_email).casefold()
return [
    account
    for account in accounts
    if account.email.casefold() == normalized_email
]
```

- [ ] **Step 4: Run account tests and verify GREEN**

Run:

```powershell
python -m unittest tests.test_accounts
```

Expected: all account parsing tests PASS.

- [ ] **Step 5: Commit the account identity change**

```powershell
git add mail_receiver/accounts.py tests/test_accounts.py
git commit -m "feat: separate Outlook target and login emails"
```

### Task 2: Add Exact RFC To-Recipient Matching

**Files:**
- Modify: `mail_receiver/message_parsing.py`
- Test: `tests/test_message_parsing.py`

- [ ] **Step 1: Write failing structured-address tests**

Import `message_has_to_recipient` and add:

```python
def test_to_recipient_matching_uses_exact_case_insensitive_addresses(self) -> None:
    raw = (
        b'To: Example User <other@example.com>, '
        b'Alias <PLEASANTPACKEY4209+B@OUTLOOK.COM>\r\n'
        b'Cc: PleasantPackey4209+c@outlook.com\r\n'
        b'\r\nBody'
    )
    message = BytesParser(policy=policy.default).parsebytes(raw)

    self.assertTrue(
        message_has_to_recipient(
            message,
            "pleasantpackey4209+b@outlook.com",
        )
    )
    self.assertFalse(
        message_has_to_recipient(
            message,
            "pleasantpackey4209+c@outlook.com",
        )
    )

def test_to_recipient_matching_rejects_substrings_and_cc_only_addresses(self) -> None:
    raw = (
        b'To: PleasantPackey4209+b-extra@outlook.com\r\n'
        b'Cc: PleasantPackey4209+b@outlook.com\r\n'
        b'Bcc: PleasantPackey4209+b@outlook.com\r\n'
        b'\r\nBody'
    )
    message = BytesParser(policy=policy.default).parsebytes(raw)

    self.assertFalse(
        message_has_to_recipient(
            message,
            "PleasantPackey4209+b@outlook.com",
        )
    )
```

- [ ] **Step 2: Run recipient tests and verify RED**

Run:

```powershell
python -m unittest tests.test_message_parsing.MessageParsingTests.test_to_recipient_matching_uses_exact_case_insensitive_addresses tests.test_message_parsing.MessageParsingTests.test_to_recipient_matching_rejects_substrings_and_cc_only_addresses
```

Expected: FAIL because `message_has_to_recipient` does not exist.

- [ ] **Step 3: Implement exact address comparison**

Add `getaddresses` to the existing `email.utils` import and implement:

```python
def message_has_to_recipient(message: Message, recipient: str) -> bool:
    target = recipient.strip().casefold()
    if not target:
        return False
    header_values = [str(value) for value in message.get_all("to", [])]
    return any(
        address.strip().casefold() == target
        for _display_name, address in getaddresses(header_values)
    )
```

Add `message_has_to_recipient` to `__all__`.

- [ ] **Step 4: Run message parsing tests and verify GREEN**

Run:

```powershell
python -m unittest tests.test_message_parsing
```

Expected: all message parsing tests PASS.

- [ ] **Step 5: Commit the recipient matcher**

```powershell
git add mail_receiver/message_parsing.py tests/test_message_parsing.py
git commit -m "feat: match exact Outlook To recipients"
```

### Task 3: Authenticate With The Base Mailbox And Fill The Filtered Limit

**Files:**
- Modify: `mail_receiver/imap_client.py`
- Test: `tests/test_imap_client.py`

- [ ] **Step 1: Add an alias-message fixture and failing authentication/search test**

Make the existing account fixture accept a target email and add a raw-message helper:

```python
def _account(email: str = "user@outlook.com") -> Account:
    return Account(
        email=email,
        password="password",
        client_id="client-id",
        refresh_token="refresh-token",
        source_line=1,
    )


def _raw_message_to(uid: str, recipient: str, *, cc: str = "") -> bytes:
    cc_header = f"Cc: {cc}\r\n" if cc else ""
    return (
        f"Message-ID: <{uid}@example.com>\r\n"
        "Date: Sat, 04 Jul 2026 12:00:00 +0000\r\n"
        "From: sender@example.com\r\n"
        f"To: {recipient}\r\n"
        f"{cc_header}"
        f"Subject: Message {uid}\r\n"
        "\r\n"
        f"Body {uid}"
    ).encode("utf-8")
```

Add this test:

```python
def test_alias_fetch_authenticates_base_mailbox_and_searches_target_to_header(self) -> None:
    target = "PleasantPackey4209+b@outlook.com"
    InstrumentedIMAP.reset(count=0)
    InstrumentedIMAP.messages = [("1", _raw_message_to("1", target))]

    with patch(
        "mail_receiver.imap_client.refresh_access_token",
        return_value=SimpleNamespace(access_token="access-token"),
    ), patch("mail_receiver.imap_client.imaplib.IMAP4_SSL", InstrumentedIMAP):
        records = fetch_messages(_account(target), limit=1)

    self.assertEqual([record.uid for record in records], ["1"])
    self.assertEqual(
        InstrumentedIMAP.instances[0].commands[0],
        (
            "AUTHENTICATE",
            "XOAUTH2",
            b"user=PleasantPackey4209@outlook.com\x01"
            b"auth=Bearer access-token\x01\x01",
        ),
    )
    self.assertIn(
        (
            "UID",
            "SEARCH",
            None,
            "HEADER",
            "TO",
            target,
        ),
        InstrumentedIMAP.instances[0].commands,
    )
```

- [ ] **Step 2: Add a failing post-filter limit test**

Add:

```python
def test_alias_fetch_scans_older_candidates_until_filtered_limit_is_full(self) -> None:
    target = "PleasantPackey4209+b@outlook.com"
    InstrumentedIMAP.reset(count=0)
    InstrumentedIMAP.messages = [
        ("1", _raw_message_to("1", target)),
        ("2", _raw_message_to("2", f"Alias <{target.upper()}>")),
    ] + [
        (
            str(uid),
            _raw_message_to(
                str(uid),
                "PleasantPackey4209+b-extra@outlook.com",
                cc=target,
            ),
        )
        for uid in range(3, 23)
    ]

    with patch(
        "mail_receiver.imap_client.refresh_access_token",
        return_value=SimpleNamespace(access_token="access-token"),
    ), patch("mail_receiver.imap_client.imaplib.IMAP4_SSL", InstrumentedIMAP):
        records = fetch_messages(_account(target), limit=2)

    client = InstrumentedIMAP.instances[0]
    self.assertEqual([record.uid for record in records], ["1", "2"])
    fetch_commands = [
        command
        for command in client.commands
        if command[:2] == ("UID", "FETCH")
    ]
    self.assertEqual(len(fetch_commands), 2)
    self.assertEqual(fetch_commands[0][2], "21,22")
    self.assertEqual(fetch_commands[1][2], ",".join(str(uid) for uid in range(1, 21)))
```

- [ ] **Step 3: Run the two focused tests and verify RED**

Run:

```powershell
python -m unittest tests.test_imap_client.FetchMessagesInstrumentedTests.test_alias_fetch_authenticates_base_mailbox_and_searches_target_to_header tests.test_imap_client.FetchMessagesInstrumentedTests.test_alias_fetch_scans_older_candidates_until_filtered_limit_is_full
```

Expected: FAIL because XOAUTH2 still uses the tagged address, search still uses `ALL`, and local exact filtering does not exist.

- [ ] **Step 4: Implement login identity and recipient-aware UID search**

Use the derived login identity in both `check_account` and `fetch_messages`:

```python
auth_string = build_xoauth2_string(account.login_email, token.access_token)
```

Change UID search to accept the target recipient:

```python
def _search_message_uids(
    client: imaplib.IMAP4_SSL,
    *,
    recipient: str,
) -> list[str]:
    status, data = _imap_operation(
        "search message UIDs",
        lambda: client.uid("SEARCH", None, "HEADER", "TO", recipient),
    )
    if status != "OK":
        raise ImapReceiveError(f"failed to search message UIDs: {status}")

    uid_values: set[int] = set()
    for item in data or []:
        item_bytes = _metadata_bytes(item)
        if item_bytes is None:
            continue
        for uid in item_bytes.split():
            if not uid.isdigit():
                raise ImapReceiveError(
                    "IMAP UID SEARCH response included an invalid UID"
                )
            uid_values.add(int(uid))
    return [str(uid) for uid in sorted(uid_values)]
```

Update all search-command assertions in `tests/test_imap_client.py` from `ALL` to `HEADER`, `TO`, and the fixture account email.

- [ ] **Step 5: Implement exact filtering with adaptive UID batches**

Import `BytesHeaderParser`, `policy`, and `message_has_to_recipient`. Add:

```python
MIN_RETRY_CANDIDATE_BATCH_SIZE = 20


def _records_from_matching_payloads(
    payloads: Iterable[tuple[str, bytes, bool]],
    *,
    target_recipient: str,
    account_email: str,
    mailbox: str,
    uidvalidity: str,
    message_parser: MessageParser,
) -> list[EmailRecord]:
    matching_payloads = []
    for uid, raw_message, raw_message_complete in payloads:
        headers = BytesHeaderParser(policy=policy.default).parsebytes(raw_message)
        if message_has_to_recipient(headers, target_recipient):
            matching_payloads.append(
                (uid, raw_message, raw_message_complete)
            )
    return _records_from_message_payloads(
        matching_payloads,
        account_email=account_email,
        mailbox=mailbox,
        uidvalidity=uidvalidity,
        message_parser=message_parser,
    )
```

Replace the single recent-payload read with a helper that first requests exactly `limit` candidates, then uses retry batches of at least 20 only when false-positive or expunged candidates leave the result short:

```python
def _fetch_recent_matching_records_by_uid(
    client: imaplib.IMAP4_SSL,
    *,
    account_email: str,
    mailbox: str,
    uidvalidity: str,
    limit: int,
    message_parts: str,
    message_parser: MessageParser,
    diagnostics: FetchDiagnostics | None,
) -> list[EmailRecord]:
    candidate_uids = _timed_stage(
        diagnostics,
        "fetch",
        lambda: _search_message_uids(client, recipient=account_email),
    )
    newest_matches: list[EmailRecord] = []
    batch_end = len(candidate_uids)
    first_batch = True

    while batch_end > 0 and len(newest_matches) < limit:
        batch_size = (
            limit
            if first_batch
            else max(limit, MIN_RETRY_CANDIDATE_BATCH_SIZE)
        )
        batch_start = max(0, batch_end - batch_size)
        uid_set = ",".join(candidate_uids[batch_start:batch_end])
        payloads = _timed_stage(
            diagnostics,
            "fetch",
            lambda uid_set=uid_set: _fetch_message_payloads_by_uid(
                client,
                uid_set=uid_set,
                message_parts=message_parts,
            ),
        )
        if diagnostics is not None:
            diagnostics.raw_bytes += sum(
                len(raw_message)
                for _uid, raw_message, _complete in payloads
            )
            diagnostics.message_count += len(payloads)
        batch_matches = _timed_stage(
            diagnostics,
            "parse",
            lambda: _records_from_matching_payloads(
                payloads,
                target_recipient=account_email,
                account_email=account_email,
                mailbox=mailbox,
                uidvalidity=uidvalidity,
                message_parser=message_parser,
            ),
        )
        for record in reversed(batch_matches):
            newest_matches.append(record)
            if len(newest_matches) == limit:
                break
        batch_end = batch_start
        first_batch = False

    if diagnostics is not None:
        diagnostics.timings.setdefault("fetch_ms", 0)
        diagnostics.timings.setdefault("parse_ms", 0)
    return list(reversed(newest_matches))
```

Change `_timed_stage` to accumulate repeated fetch and parse batches while keeping one-shot stage behavior unchanged:

```python
key = f"{stage}_ms"
diagnostics.timings[key] = (
    diagnostics.timings.get(key, 0) + _elapsed_ms_since(started_at)
)
```

Call `_fetch_recent_matching_records_by_uid` from `fetch_messages`. Keep the existing `limit <= 0` early return, and do not reset diagnostics after false-positive candidates have already been downloaded.

- [ ] **Step 6: Run the complete IMAP client tests and verify GREEN**

Run:

```powershell
python -m unittest tests.test_imap_client
```

Expected: all IMAP tests PASS. Update the expunged-after-search assertion to expect older matching UIDs to fill the post-filter limit.

- [ ] **Step 7: Commit the IMAP behavior**

```powershell
git add mail_receiver/imap_client.py tests/test_imap_client.py
git commit -m "feat: filter Outlook mail by target alias"
```

### Task 4: Align APIs, Frontends, Mock Behavior, And Documentation

**Files:**
- Modify: `frontend/src/components/AccountInput.tsx`
- Modify: `mail_receiver/static/app.js`
- Modify: `README.md`
- Modify: `docs/api.md`
- Modify: `CHANGELOG.md`
- Test: `tests/test_web.py`
- Test: `tests/frontend_account_validation_runtime.test.js`

- [ ] **Step 1: Write a failing API test and explicit frontend-normalization test**

Add a Web test that parses and mock-fetches a tagged `mailto:` record:

```python
def test_mailto_alias_is_normalized_and_preserved_as_mock_identity(self) -> None:
    target = "PleasantPackey4209+b@outlook.com"
    account_text = (
        f"mailto:{target}----secret----client----refresh-token"
    )

    parsed = inspect_input_accounts_data(
        {"account_text": account_text},
        WebConfig(),
    )
    fetched = fetch_data(
        {
            "account_text": account_text,
            "account": f"mailto:{target}",
            "limit": 1,
            "mock": True,
        },
        WebConfig(),
    )

    self.assertEqual(parsed["accounts"][0]["email"], target)
    self.assertEqual(fetched["rows"][0]["email"], target)
    self.assertEqual(fetched["messages"][0]["account_email"], target)
    self.assertEqual(fetched["messages"][0]["recipients"], target)
```

Expose the helper by inserting this property immediately after the existing `state,` property in the Node test bridge:

```javascript
normalizeAccountTargetEmail,
```

Then add:

```javascript
test('normalizes mailto-prefixed tagged account targets explicitly', () => {
  const harness = createRuntime();
  assert.equal(
    harness.runtime.normalizeAccountTargetEmail(
      '  MAILTO:PleasantPackey4209+b@outlook.com  ',
    ),
    'PleasantPackey4209+b@outlook.com',
  );
});
```

- [ ] **Step 2: Run the focused API and browser tests and verify RED**

Run:

```powershell
python -m unittest tests.test_web.WebServiceTests.test_mailto_alias_is_normalized_and_preserved_as_mock_identity
node --test tests/frontend_account_validation_runtime.test.js
```

Expected: the Python API test already passes through Task 1's backend normalization, while the Node test fails because `normalizeAccountTargetEmail` does not exist. Do not modify Python production code in this task.

- [ ] **Step 3: Align both frontend validators**

In `mail_receiver/static/app.js`, add a named helper and use it inside `inspectAccountText`:

```javascript
function normalizeAccountTargetEmail(value) {
  return String(value || "").replace(/^mailto:/i, "").trim();
}

const email = normalizeAccountTargetEmail(parts[0]);
const looksValid = parts.length === 4
  && /^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(email)
  && parts.slice(1).every(Boolean);
```

In `frontend/src/components/AccountInput.tsx`, add the same helper above the component and use it in the input-quality calculation:

```typescript
const normalizeAccountTargetEmail = (value: string): string =>
  value.replace(/^mailto:/i, '').trim();

const email = normalizeAccountTargetEmail(parts[0] || '');
const looksValid = parts.length === 4
  && /^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(email)
  && parts.slice(1).every(Boolean);
```

- [ ] **Step 4: Document the target/login split and filtered limit**

Update the account format sections in `README.md` and `docs/api.md` with this concrete example:

```text
mailto:PleasantPackey4209+b@outlook.com----password----client_id----refresh_token
```

Document these rules:

```text
The first field is the target recipient address. A leading mailto: prefix is optional.
For a +tag address, OAuth/IMAP logs in with the untagged base mailbox and filters To by the full target address.
limit counts exact recipient matches after filtering, not merely the newest messages scanned.
```

Add an `Unreleased` entry to `CHANGELOG.md`:

```markdown
## [Unreleased]

### Added

- Account input now accepts optional `mailto:` prefixes and tagged Outlook recipient addresses. Tagged records authenticate through the base mailbox and return only exact `To` matches; `limit` applies after filtering.
```

- [ ] **Step 5: Run API, browser, and frontend build checks**

Run:

```powershell
python -m unittest tests.test_web
node --test tests/frontend_account_validation_runtime.test.js
npm --prefix frontend run build
```

Expected: all Web and Node tests PASS, and Vite emits a successful production build.

- [ ] **Step 6: Commit the integration and documentation**

```powershell
git add frontend/src/components/AccountInput.tsx mail_receiver/static/app.js README.md docs/api.md CHANGELOG.md tests/test_web.py tests/frontend_account_validation_runtime.test.js
git commit -m "feat: align alias targets across interfaces"
```

### Task 5: Full Regression Verification

**Files:**
- Verify only; do not modify unrelated files.

- [ ] **Step 1: Run whitespace and patch validation**

Run:

```powershell
git diff --check HEAD~4..HEAD
```

Expected: no output and exit code 0.

- [ ] **Step 2: Run the complete Python and Node test suite**

Run:

```powershell
python -m unittest discover -s tests
```

Expected: all Python and delegated Node runtime tests PASS with no failures or errors.

- [ ] **Step 3: Run the React production build and lint**

Run:

```powershell
npm --prefix frontend run build
npm --prefix frontend run lint
```

Expected: TypeScript, Vite, and oxlint complete successfully.

- [ ] **Step 4: Inspect the final scope**

Run:

```powershell
git status --short
git log -5 --oneline --decorate
```

Expected: only the user's pre-existing untracked `fastapi_server.py` remains outside commits, and the alias upgrade is represented by focused commits with no credential material.
