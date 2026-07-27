# Outlook Alias Recipient Filtering Design

## Goal

Support account records whose first field is a tagged Outlook alias, optionally prefixed with `mailto:`. The application must authenticate with the untagged mailbox and return the newest messages whose `To` header contains the exact tagged alias.

Example input:

```text
mailto:PleasantPackey4209+b@outlook.com----password----client_id----refresh_token
```

For this record:

- Target email: `PleasantPackey4209+b@outlook.com`
- Login email: `PleasantPackey4209@outlook.com`
- Recipient filter: exact, case-insensitive match for `PleasantPackey4209+b@outlook.com` in the `To` header

## Account Model

`Account.email` remains the normalized target email used by the UI, API, CLI selection, result grouping, storage, and mock messages. Normalization removes a leading case-insensitive `mailto:` prefix and surrounding whitespace.

`Account.login_email` is a derived property. It removes the first `+tag` suffix from the local part of `Account.email` while preserving the domain. An address without a tag is unchanged. This keeps existing account construction and ordinary Outlook account records backward compatible.

The password, client ID, refresh token, field separator, and four-field record format are unchanged.

## Authentication And Fetching

OAuth token refresh continues to use the client ID and refresh token. XOAUTH2 authentication uses `Account.login_email` rather than `Account.email`.

The IMAP fetch flow is:

1. Authenticate and select the requested mailbox.
2. Search for candidate UIDs whose `To` header contains `Account.email`.
3. Examine candidate messages from newest to oldest in bounded batches.
4. Parse each candidate's RFC message addresses and retain it only when one address in the `To` header equals `Account.email`, ignoring case.
5. Stop after collecting `limit` exact matches or exhausting all candidates.
6. Return matches in the same oldest-to-newest order currently used for a recent result window.

The `limit` value applies after recipient filtering. Nonmatching messages do not consume the limit. Server-side search narrows the candidates, while local RFC address parsing provides exact-match correctness when an IMAP server performs substring matching.

Only the `To` header participates in filtering. `Cc` and `Bcc` do not count as matches. The displayed `recipients` field can continue to include all currently supported recipient headers.

## Identity And Compatibility

API rows, progress events, fetch results, saved `account_email` values, and account selectors continue to expose the normalized target email. The untagged login email is an internal authentication detail and is not added to public responses.

Normal account records such as `user@outlook.com` continue to authenticate and fetch as before because their target and login emails are identical. CLI account selection compares normalized target emails and accepts the same optional `mailto:` prefix.

Mock messages use the normalized target email in both their account identity and `To` header so local testing exercises the alias behavior without network access.

## Input Validation And Documentation

Backend parsing and both maintained frontend validators accept either a plain email or a case-insensitive `mailto:` prefix in the first field. After removing the prefix, the value must still be a syntactically valid email address. Empty or malformed values remain errors.

User-facing format guidance will describe the first field as a target recipient email and document that a tagged alias logs in through its untagged base mailbox.

## Errors And Diagnostics

Existing OAuth, connection, authentication, mailbox selection, fetch, and parse error handling remains in place. A successful search with no exact matches returns an empty message list rather than an error.

Fetch diagnostics report the bytes and message count actually downloaded and parsed while finding exact matches. Public errors and logs continue to avoid passwords, client IDs, refresh tokens, and access tokens.

## Testing

Automated tests will cover:

- parsing plain, tagged, and `mailto:`-prefixed target emails;
- deriving the correct untagged login email;
- preserving ordinary account behavior;
- using the login email in XOAUTH2 payloads;
- searching with the tagged target email;
- exact, case-insensitive `To` matching with display names and multiple recipients;
- excluding substring matches, different tags, `Cc`-only matches, and `Bcc`-only matches;
- scanning older candidates until the post-filter `limit` is satisfied;
- preserving the current result order;
- frontend acceptance of `mailto:` input;
- mock-message and API identity behavior.

Focused tests will run first during development, followed by the complete Python and frontend test suites before completion.
