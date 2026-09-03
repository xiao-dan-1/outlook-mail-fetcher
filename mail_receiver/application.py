from __future__ import annotations

from concurrent.futures import FIRST_COMPLETED, Future, ThreadPoolExecutor, wait
from dataclasses import dataclass, field
import logging
from threading import Event
from time import perf_counter
from typing import Callable, Sequence

from .accounts import Account
from .message_parsing import EmailRecord


MAX_ACCOUNT_FETCH_WORKERS = 16
LOGGER = logging.getLogger(__name__)


@dataclass(frozen=True)
class AccountFetchOptions:
    mailbox: str = "INBOX"
    limit: int = 20
    max_bytes: int | None = None
    host: str = "outlook.office365.com"
    port: int = 993
    token_endpoint: str = "https://login.microsoftonline.com/consumers/oauth2/v2.0/token"
    scope: str = "https://outlook.office.com/IMAP.AccessAsUser.All offline_access"
    token_timeout: int = 30
    imap_timeout: int | float | None = 30
    debug: bool = False
    filter_recipient: bool = True


@dataclass
class FetchDiagnostics:
    timings: dict[str, int] = field(default_factory=dict)
    raw_bytes: int = 0
    message_count: int = 0


FetchFunction = Callable[[Account, AccountFetchOptions, FetchDiagnostics], list[EmailRecord]]


@dataclass
class FetchAccountResult:
    account_email: str
    source_line: int
    messages: list[EmailRecord]
    elapsed_ms: int
    diagnostics: FetchDiagnostics
    is_success: bool
    error: str | None = None
    stage: str | None = None


FetchResultCallback = Callable[[FetchAccountResult], None]


@dataclass(frozen=True)
class BatchFetchResult:
    account_results: list[FetchAccountResult]

    @property
    def total_fetched(self) -> int:
        return sum(len(result.messages) for result in self.account_results)

    @property
    def failed_count(self) -> int:
        return sum(not result.is_success for result in self.account_results)


class BatchFetchService:
    def __init__(
        self,
        fetcher: FetchFunction,
        *,
        max_workers: int | None = None,
    ) -> None:
        if max_workers is not None and not 1 <= max_workers <= MAX_ACCOUNT_FETCH_WORKERS:
            raise ValueError(
                f"max_workers must be between 1 and {MAX_ACCOUNT_FETCH_WORKERS}"
            )
        self._fetcher = fetcher
        self._max_workers = max_workers

    def fetch_accounts(
        self,
        accounts: Sequence[Account],
        options: AccountFetchOptions,
        *,
        stop_on_error: bool = False,
        on_result: FetchResultCallback | None = None,
        cancel_event: Event | None = None,
    ) -> BatchFetchResult:
        account_list = list(accounts)
        if not account_list:
            return BatchFetchResult([])

        worker_count = self._resolve_worker_count(len(account_list))
        if worker_count == 1:
            account_results = self._fetch_sequentially(
                account_list,
                options,
                stop_on_error=stop_on_error,
                on_result=on_result,
                cancel_event=cancel_event,
            )
        else:
            account_results = self._fetch_concurrently(
                account_list,
                options,
                worker_count=worker_count,
                stop_on_error=stop_on_error,
                on_result=on_result,
                cancel_event=cancel_event,
            )

        return BatchFetchResult(account_results)

    def _resolve_worker_count(self, account_count: int) -> int:
        requested = self._max_workers
        if requested is not None:
            return min(requested, account_count)
        return min(4, account_count)

    def _fetch_sequentially(
        self,
        accounts: Sequence[Account],
        options: AccountFetchOptions,
        *,
        stop_on_error: bool,
        on_result: FetchResultCallback | None,
        cancel_event: Event | None,
    ) -> list[FetchAccountResult]:
        account_results: list[FetchAccountResult] = []
        for account in accounts:
            if cancel_event is not None and cancel_event.is_set():
                break
            result = self._fetch_account(account, options)
            account_results.append(result)
            self._notify_result(on_result, result)
            if stop_on_error and not result.is_success:
                break
        return account_results

    def _fetch_concurrently(
        self,
        accounts: Sequence[Account],
        options: AccountFetchOptions,
        *,
        worker_count: int,
        stop_on_error: bool,
        on_result: FetchResultCallback | None,
        cancel_event: Event | None,
    ) -> list[FetchAccountResult]:
        indexed_accounts = iter(enumerate(accounts))
        completed: dict[int, FetchAccountResult] = {}
        should_stop = False

        with ThreadPoolExecutor(
            max_workers=worker_count,
            thread_name_prefix="mail-account",
        ) as executor:
            futures: dict[Future[FetchAccountResult], int] = {}

            def submit_next() -> bool:
                if cancel_event is not None and cancel_event.is_set():
                    return False
                try:
                    index, account = next(indexed_accounts)
                except StopIteration:
                    return False
                futures[executor.submit(self._fetch_account, account, options)] = index
                return True

            for _worker in range(worker_count):
                if not submit_next():
                    break

            while futures:
                done, _pending = wait(tuple(futures), return_when=FIRST_COMPLETED)
                finished_count = 0
                for future in done:
                    index = futures.pop(future)
                    if future.cancelled():
                        continue
                    result = future.result()
                    completed[index] = result
                    self._notify_result(on_result, result)
                    finished_count += 1
                    if stop_on_error and not result.is_success:
                        should_stop = True

                if should_stop:
                    for future in futures:
                        future.cancel()
                    continue

                for _finished in range(finished_count):
                    if not submit_next():
                        break

        return [completed[index] for index in sorted(completed)]

    @staticmethod
    def _notify_result(
        callback: FetchResultCallback | None,
        result: FetchAccountResult,
    ) -> None:
        if callback is None:
            return
        try:
            callback(result)
        except Exception:
            # Progress reporting must never turn a successful mail fetch into
            # a failed one. The transport owns its callback lifecycle.
            LOGGER.exception("fetch progress callback failed")

    def _fetch_account(
        self,
        account: Account,
        options: AccountFetchOptions,
    ) -> FetchAccountResult:
        diagnostics = FetchDiagnostics()
        started_at = perf_counter()
        try:
            messages = self._fetcher(account, options, diagnostics)
        except Exception as exc:
            error = str(exc)
            return FetchAccountResult(
                account_email=account.email,
                source_line=account.source_line,
                messages=[],
                elapsed_ms=_elapsed_ms(started_at),
                diagnostics=diagnostics,
                is_success=False,
                error=error,
                stage=_exception_stage(exc),
            )
        return FetchAccountResult(
            account_email=account.email,
            source_line=account.source_line,
            messages=messages,
            elapsed_ms=_elapsed_ms(started_at),
            diagnostics=diagnostics,
            is_success=True,
        )

def _exception_stage(exc: Exception) -> str:
    stage = getattr(exc, "stage", "unknown")
    return stage if stage in {"oauth", "connect", "auth", "select", "fetch"} else "unknown"


def _elapsed_ms(started_at: float) -> int:
    return max(0, round((perf_counter() - started_at) * 1000))


__all__ = [
    "AccountFetchOptions",
    "FetchFunction",
    "BatchFetchResult",
    "BatchFetchService",
    "FetchAccountResult",
    "FetchResultCallback",
    "FetchDiagnostics",
    "MAX_ACCOUNT_FETCH_WORKERS",
]
