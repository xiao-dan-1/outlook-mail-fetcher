# Recipient Filter Toggle Design

## Goal

Add an advanced setting that controls whether fetched messages are filtered by
the target account's `To` recipient. Filtering is enabled by default. Disabling
it returns the newest messages in the base mailbox without inspecting `To`,
while preserving the existing per-account `limit`.

## User Experience

The maintained Web interfaces expose a checkbox-style toggle named
`按收件人过滤` inside Advanced Settings. It is checked on every fresh page load
and is not persisted in browser storage. Its secondary label states that the
enabled mode performs an exact `To` match.

The existing complete-raw-message control and the new recipient-filter control
share a generic advanced-setting toggle style. Controls are disabled while a
fetch operation is active so one operation uses one stable setting value.

## Request Contract

`POST /api/fetch` and `/ws/fetch` accept:

```json
{
  "filter_recipient": true
}
```

The field is optional and defaults to `true` in the backend. This preserves the
current behavior for the CLI, existing clients, and requests created before the
setting exists. When present, the field must be a JSON boolean; strings and
numbers are rejected instead of being coerced. Response shapes do not change.

The static Web UI and React UI both send the field explicitly so the selected
state is visible at the request boundary. The CLI keeps its existing filtered
behavior and does not gain another command-line option.

## Backend Flow

`AccountFetchOptions` carries `filter_recipient: bool = True` through
`OutlookAccountMailFetcher` into `fetch_messages`. Authentication always uses
`Account.login_email`, so a tagged target continues to log in through its base
mailbox in either mode.

When filtering is enabled, the current behavior remains unchanged:

1. Run `UID SEARCH HEADER TO <target address>`.
2. Fetch candidate messages from newest to oldest.
3. Parse and retain only messages whose RFC address list contains an exact,
   case-insensitive `To` match.
4. Continue through older candidates until `limit` matches are collected or no
   candidates remain.

When filtering is disabled:

1. Run `UID SEARCH ALL` in the selected mailbox.
2. Select the newest `limit` UIDs after numeric sorting and deduplication.
3. Fetch and parse those messages without checking `To`.
4. Keep each returned record's `account_email` equal to the user-entered target
   address for stable UI grouping, while `recipients` continues to show the
   message's actual header value.

`limit <= 0` retains the existing early return and does not contact OAuth or
IMAP. Mailbox selection, raw-message limits, diagnostics, ordering, and error
classification are unchanged.

## Error Handling

The stdlib HTTP endpoint uses the existing strict boolean parser and returns a
`400` error for invalid values. The FastAPI WebSocket path reports an error
progress event for the same invalid input without starting account work.
Network, authentication, mailbox, and fetch failures keep their existing stages
and response format.

## Testing

Focused tests will cover:

- the backend and request default remaining `true` when the field is absent;
- strict rejection of non-boolean HTTP and WebSocket values;
- enabled mode retaining `HEADER TO` search and exact local matching;
- disabled mode issuing `UID SEARCH ALL`, skipping recipient matching, and
  returning the newest messages regardless of their `To` value;
- disabled mode honoring numeric UID ordering, deduplication, and `limit`;
- the option passing through application and Outlook fetcher boundaries;
- the static Advanced Settings toggle being checked by default and included in
  fetch and retry payloads;
- the React toggle state and WebSocket request field;
- existing clients that omit the field retaining filtered behavior.

After focused tests, run the complete Python suite, frontend build, frontend
lint, and a local Docker smoke test that confirms the served UI and
`/api/config` remain healthy.

## Out of Scope

- Persisting the setting between page loads.
- Changing account parsing or base-mailbox login derivation.
- Adding a CLI flag.
- Filtering `Cc`, `Bcc`, sender, subject, or body content.
- Changing mock-message content or response schemas.
