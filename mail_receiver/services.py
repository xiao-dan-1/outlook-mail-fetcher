"""Application services shared by HTTP and WebSocket adapters.

Transport modules should translate requests and responses only.  The service
layer owns account resolution, option validation, batch execution, and the
stable JSON representation used by the web clients.
"""

from __future__ import annotations

from dataclasses import asdict
from collections.abc import Callable, Sequence
from functools import partial
from dataclasses import dataclass
from threading import Event
from time import perf_counter
from typing import Any

from .accounts import (
    Account,
    filter_accounts_by_email,
    parse_accounts,
)
from .application import (
    MAX_ACCOUNT_FETCH_WORKERS,
    AccountFetchOptions,
    BatchFetchResult,
    BatchFetchService,
    FetchAccountResult,
)
from .imap_client import (
    DEFAULT_IMAP_HOST,
    DEFAULT_IMAP_PORT,
    fetch_messages,
    mock_messages,
)
from .message_parsing import EmailRecord, extract_verification_code
from .oauth import DEFAULT_SCOPE, TOKEN_ENDPOINT


WEB_PREVIEW_MAX_BYTES = 16 * 1024
WEB_MAX_FETCH_LIMIT = 100
WEB_MAX_ACCOUNT_COUNT = 256
WEB_DEFAULT_IMAP_TIMEOUT = 8
WEB_DEFAULT_TOKEN_TIMEOUT = 8
WEB_DEFAULT_FETCH_LIMIT = 20
WEB_DEFAULT_OTP_LIMIT = 50


def _fetch_mail(account, options, diagnostics, fetch_function):
    return fetch_function(
        account,
        mailbox=options.mailbox,
        limit=options.limit,
        max_bytes=options.max_bytes,
        host=options.host,
        port=options.port,
        imap_timeout=options.imap_timeout,
        token_endpoint=options.token_endpoint,
        scope=options.scope,
        token_timeout=options.token_timeout,
        debug=options.debug,
        filter_recipient=options.filter_recipient,
        diagnostics=diagnostics,
    )


def _fetch_mock_mail(account, options, diagnostics, fetch_function):
    started_at = perf_counter()
    records = fetch_function(account, mailbox=options.mailbox, limit=options.limit)
    diagnostics.timings["fetch_ms"] = max(0, round((perf_counter() - started_at) * 1000))
    diagnostics.timings["parse_ms"] = 0
    diagnostics.raw_bytes = sum(len(record.raw_message) for record in records)
    diagnostics.message_count = len(records)
    return records


class AccountNotFoundError(ValueError):
    """Raised when a requested account is not present in the parsed input."""


@dataclass(frozen=True)
class ServiceConfig:
    """Process-level settings that are independent of one request."""

    preview_max_bytes: int = WEB_PREVIEW_MAX_BYTES
    max_fetch_limit: int = WEB_MAX_FETCH_LIMIT
    max_account_count: int = WEB_MAX_ACCOUNT_COUNT
    default_imap_timeout: int = WEB_DEFAULT_IMAP_TIMEOUT
    default_token_timeout: int = WEB_DEFAULT_TOKEN_TIMEOUT


@dataclass(frozen=True)
class PreparedFetch:
    accounts: tuple[Account, ...]
    options: AccountFetchOptions
    stop_on_error: bool
    max_workers: int | None
    use_mock: bool


FetchFunction = Callable[..., list[EmailRecord]]
FetchResultCallback = Callable[[FetchAccountResult], None]


class MailService:
    """Coordinate domain services without depending on a transport framework."""

    def __init__(
        self,
        *,
        fetch_function: FetchFunction = fetch_messages,
        mock_fetch_function: FetchFunction = mock_messages,
    ) -> None:
        self._fetch_function = fetch_function
        self._mock_fetch_function = mock_fetch_function

    def inspect_accounts(
        self,
        payload: dict[str, Any],
        config: ServiceConfig,
    ) -> dict[str, Any]:
        accounts = resolve_accounts(payload, config)
        return {
            "count": len(accounts),
            "accounts": [account_to_dict(account) for account in accounts],
        }

    def prepare_fetch(
        self,
        payload: dict[str, Any],
        config: ServiceConfig,
    ) -> PreparedFetch:
        mailbox = str(payload.get("mailbox") or "INBOX")
        limit = payload_int(payload, "limit", WEB_DEFAULT_FETCH_LIMIT)
        if not 0 <= limit <= config.max_fetch_limit:
            raise ValueError(
                f"limit must be between 0 and {config.max_fetch_limit}"
            )

        selected_account = str(payload.get("account") or "").strip()
        use_mock = payload_bool(payload, "mock", False)
        stop_on_error = payload_bool(payload, "stop_on_error", False)
        filter_recipient = payload_bool(payload, "filter_recipient", True)
        imap_port = DEFAULT_IMAP_PORT
        imap_timeout = config.default_imap_timeout
        token_timeout = config.default_token_timeout

        max_workers: int | None = None
        if payload.get("max_workers") not in (None, ""):
            max_workers = payload_int(payload, "max_workers", 1)
            if not 1 <= max_workers <= MAX_ACCOUNT_FETCH_WORKERS:
                raise ValueError(
                    "max_workers must be between 1 and "
                    f"{MAX_ACCOUNT_FETCH_WORKERS}"
                )

        accounts = resolve_accounts(payload, config)
        if selected_account:
            accounts = filter_accounts(accounts, selected_account)

        options = AccountFetchOptions(
            mailbox=mailbox,
            limit=limit,
            max_bytes=config.preview_max_bytes,
            host=DEFAULT_IMAP_HOST,
            port=imap_port,
            imap_timeout=imap_timeout,
            token_endpoint=TOKEN_ENDPOINT,
            scope=DEFAULT_SCOPE,
            token_timeout=token_timeout,
            debug=False,
            filter_recipient=filter_recipient,
        )
        return PreparedFetch(
            accounts=tuple(accounts),
            options=options,
            stop_on_error=stop_on_error,
            max_workers=max_workers,
            use_mock=use_mock,
        )

    def fetch_prepared(
        self,
        request: PreparedFetch,
        *,
        on_result: FetchResultCallback | None = None,
        cancel_event: Event | None = None,
    ) -> BatchFetchResult:
        if request.use_mock:
            fetcher = partial(_fetch_mock_mail, fetch_function=self._mock_fetch_function)
        else:
            fetcher = partial(_fetch_mail, fetch_function=self._fetch_function)
        return BatchFetchService(
            fetcher,
            max_workers=request.max_workers,
        ).fetch_accounts(
            request.accounts,
            request.options,
            stop_on_error=request.stop_on_error,
            on_result=on_result,
            cancel_event=cancel_event,
        )

    def fetch(
        self,
        payload: dict[str, Any],
        config: ServiceConfig,
        *,
        on_result: FetchResultCallback | None = None,
        cancel_event: Event | None = None,
    ) -> dict[str, Any]:
        request = self.prepare_fetch(payload, config)
        batch = self.fetch_prepared(
            request,
            on_result=on_result,
            cancel_event=cancel_event,
        )
        return serialize_batch_fetch(
            batch,
            account_count=len(request.accounts),
        )

    def otp(
        self,
        payload: dict[str, Any],
        config: ServiceConfig,
    ) -> dict[str, Any]:
        request_payload = dict(payload)
        request_payload.setdefault("filter_recipient", False)
        request_payload.setdefault("limit", WEB_DEFAULT_OTP_LIMIT)
        result = self.fetch(request_payload, config)
        return {
            "rows": [
                {
                    "email": row.get("email"),
                    "ok": row.get("ok"),
                    "stage": row.get("stage"),
                    "error": row.get("error"),
                }
                for row in result["rows"]
            ],
            "messages": [
                {
                    "subject": message.get("subject"),
                    "body_preview": message.get("body_preview"),
                    "sent_at": message.get("sent_at"),
                    "code": message.get("verification", {}).get("code", ""),
                    "source": message.get("verification", {}).get("source", ""),
                    "confidence": message.get("verification", {}).get("confidence", "none"),
                    "provider": message.get("verification", {}).get("provider"),
                    "provider_label": message.get("verification", {}).get("provider_label"),
                }
                for message in result["messages"]
            ],
        }


def resolve_accounts(
    payload: dict[str, Any],
    config: ServiceConfig,
) -> list[Account]:
    account_text = str(payload.get("account_text") or "").strip()
    if account_text:
        accounts = parse_accounts(account_text.splitlines())
    else:
        raise ValueError("account_text is required")
    if len(accounts) > config.max_account_count:
        raise ValueError(
            f"account count must be between 0 and {config.max_account_count}"
        )
    return accounts


def filter_accounts(
    accounts: Sequence[Account],
    selected_account: str,
) -> list[Account]:
    selected = filter_accounts_by_email(accounts, selected_account)
    if not selected:
        raise AccountNotFoundError(f"account not found: {selected_account}")
    return selected


def payload_int(payload: dict[str, Any], name: str, default: int) -> int:
    value = payload.get(name, default)
    if value in (None, ""):
        return default
    if type(value) is not int:
        raise ValueError(f"{name} must be an integer")
    return value


def payload_bool(payload: dict[str, Any], name: str, default: bool) -> bool:
    if name not in payload:
        return default
    value = payload[name]
    if type(value) is not bool:
        raise ValueError(f"{name} must be a boolean")
    return value


def account_to_dict(account: Account) -> dict[str, Any]:
    return {
        "line": account.source_line,
        "email": account.email,
    }


def fetch_diagnostics_to_dict(diagnostics: Any) -> dict[str, Any]:
    return {
        "timings": dict(diagnostics.timings),
        "raw_bytes": diagnostics.raw_bytes,
        "downloaded_bytes": diagnostics.raw_bytes,
        "message_count": diagnostics.message_count,
    }


def email_record_to_dict(
    record: EmailRecord,
    *,
    next_id: int,
) -> dict[str, Any]:
    data: dict[str, Any] = {
        "id": next_id,
        "account_email": record.account_email,
        "mailbox": record.mailbox,
        "uid": record.uid,
        "uidvalidity": record.uidvalidity,
        "message_id": record.message_id,
        "subject": record.subject,
        "sender": record.sender,
        "recipients": record.recipients,
        "sent_at": record.sent_at,
        "body_preview": record.body_preview,
        "verification": asdict(extract_verification_code(record)),
    }
    return data


def serialize_fetch_result(
    result: FetchAccountResult,
    *,
    next_id: int,
) -> tuple[dict[str, Any], list[dict[str, Any]], int]:
    messages: list[dict[str, Any]] = []
    current_id = next_id
    if result.is_success:
        for record in result.messages:
            messages.append(
                email_record_to_dict(
                    record,
                    next_id=current_id,
                )
            )
            current_id += 1
        row: dict[str, Any] = {
            "email": result.account_email,
            "ok": True,
            "fetched": len(result.messages),
            "elapsed_ms": result.elapsed_ms,
            "error": None,
            **fetch_diagnostics_to_dict(result.diagnostics),
        }
    else:
        row = {
            "email": result.account_email,
            "ok": False,
            "stage": result.stage,
            "fetched": 0,
            "elapsed_ms": result.elapsed_ms,
            "error": result.error,
            **fetch_diagnostics_to_dict(result.diagnostics),
        }
    return row, messages, current_id


def serialize_batch_fetch(
    batch: BatchFetchResult,
    *,
    account_count: int | None = None,
) -> dict[str, Any]:
    rows: list[dict[str, Any]] = []
    messages: list[dict[str, Any]] = []
    next_id = 1
    for result in batch.account_results:
        row, result_messages, next_id = serialize_fetch_result(
            result,
            next_id=next_id,
        )
        rows.append(row)
        messages.extend(result_messages)
    return {
        "accounts": (
            len(batch.account_results)
            if account_count is None
            else account_count
        ),
        "fetched": batch.total_fetched,
        "failed": batch.failed_count,
        "rows": rows,
        "messages": messages,
    }


__all__ = [
    "AccountNotFoundError",
    "MailService",
    "PreparedFetch",
    "ServiceConfig",
    "account_to_dict",
    "email_record_to_dict",
    "filter_accounts",
    "fetch_diagnostics_to_dict",
    "payload_bool",
    "payload_int",
    "WEB_DEFAULT_FETCH_LIMIT",
    "WEB_DEFAULT_OTP_LIMIT",
    "resolve_accounts",
    "serialize_batch_fetch",
    "serialize_fetch_result",
    "WEB_DEFAULT_IMAP_TIMEOUT",
    "WEB_DEFAULT_TOKEN_TIMEOUT",
    "WEB_MAX_ACCOUNT_COUNT",
    "WEB_MAX_FETCH_LIMIT",
    "WEB_PREVIEW_MAX_BYTES",
]
