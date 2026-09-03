"""Production HTTP/WebSocket adapter for Outlook Mail Fetcher."""

from __future__ import annotations

import argparse
import asyncio
from contextlib import asynccontextmanager
from dataclasses import dataclass
import json
import logging
import os
from pathlib import Path
from queue import Empty, Queue
from threading import Event
from typing import Any
from urllib.parse import urlsplit
from uuid import uuid4

from fastapi import FastAPI, Request, WebSocket, WebSocketDisconnect
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict, ValidationError

from . import __version__
from .accounts import AccountFormatError
from .imap_client import fetch_messages, mock_messages
from .services import (
    AccountNotFoundError,
    MailService,
    PreparedFetch,
    ServiceConfig,
    serialize_fetch_result,
    WEB_DEFAULT_FETCH_LIMIT,
    WEB_DEFAULT_OTP_LIMIT,
)


LOGGER = logging.getLogger(__name__)
PACKAGE_ROOT = Path(__file__).resolve().parents[1]
MAX_JSON_BODY_BYTES = 1024 * 1024
REQUEST_BODY_TIMEOUT_SECONDS = 5.0


class RequestBodyTooLargeError(RuntimeError):
    pass


class RequestBodyTimeoutError(RuntimeError):
    pass


@dataclass(frozen=True)
class ServerSettings:
    """Runtime settings that belong to the process, not a request."""

    frontend_dist: Path = PACKAGE_ROOT / "frontend" / "dist"
    cors_origins: tuple[str, ...] = ()

    @classmethod
    def from_environment(cls) -> "ServerSettings":
        raw_frontend = os.environ.get("MAIL_RECEIVER_FRONTEND_DIR", "").strip()
        raw_origins = os.environ.get("MAIL_RECEIVER_CORS_ORIGINS", "")
        origins = tuple(
            origin.strip()
            for origin in raw_origins.split(",")
            if origin.strip()
        )
        frontend_dist = (
            Path(raw_frontend)
            if raw_frontend
            else cls.frontend_dist
        )
        if not frontend_dist.is_absolute():
            frontend_dist = (PACKAGE_ROOT / frontend_dist).resolve()
        return cls(
            frontend_dist=frontend_dist,
            cors_origins=origins,
        )

    def service_config(self) -> ServiceConfig:
        return ServiceConfig()


SETTINGS = ServerSettings.from_environment()
FRONTEND_DIST_DIR = SETTINGS.frontend_dist
ACTIVE_WORKERS: set[asyncio.Task[Any]] = set()


class AccountRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    account_text: str = ""


class FetchRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    account_text: str = ""
    mailbox: str = "INBOX"
    limit: int = WEB_DEFAULT_FETCH_LIMIT
    account: str = ""
    mock: bool = False
    stop_on_error: bool = False
    filter_recipient: bool = True
    max_workers: int | None = None


class OtpRequest(FetchRequest):
    limit: int = WEB_DEFAULT_OTP_LIMIT
    filter_recipient: bool = False


def is_allowed_origin(
    origin: str | None,
    host: str | None,
    cors_origins: tuple[str, ...] = (),
    scheme: str = "http",
) -> bool:
    if not origin:
        return True
    if origin in cors_origins:
        return True
    try:
        parsed = urlsplit(origin)
        if (
            not host
            or scheme not in {"ws", "wss"}
            or parsed.scheme not in {"http", "https"}
            or parsed.path
            or parsed.query
            or parsed.fragment
            or parsed.username is not None
            or parsed.password is not None
            or not parsed.hostname
        ):
            return False
        expected_scheme = "https" if scheme == "wss" else "http"
        return parsed.scheme == expected_scheme and parsed.netloc.lower() == host.lower()
    except (TypeError, ValueError):
        return False


def _new_service() -> MailService:
    """Build a service per request so adapters remain easy to test and patch."""
    return MailService(
        fetch_function=fetch_messages,
        mock_fetch_function=mock_messages,
    )


def _error_payload(message: str, *, code: str = "bad_request") -> dict[str, str]:
    return {"error": message, "code": code}


@asynccontextmanager
async def lifespan(_app: FastAPI):
    LOGGER.info("Outlook Mail Fetcher %s starting", __version__)
    yield
    for worker in list(ACTIVE_WORKERS):
        worker.cancel()
    LOGGER.info("Outlook Mail Fetcher shutting down")


app = FastAPI(
    title="Outlook Mail Fetcher",
    version=__version__,
    lifespan=lifespan,
)


class RequestSizeLimitMiddleware:
    """Apply a bounded, deadline-aware receive wrapper to JSON API calls."""

    def __init__(self, app: Any) -> None:
        self.app = app

    async def __call__(self, scope: dict[str, Any], receive: Any, send: Any) -> None:
        should_check_body = (
            scope.get("type") == "http"
            and str(scope.get("path") or "").startswith("/api/")
            and scope.get("method") in {"POST", "PUT", "PATCH"}
        )
        if not should_check_body:
            await self.app(scope, receive, send)
            return

        header_map = dict(scope.get("headers") or [])
        raw_length = header_map.get(b"content-length")
        if raw_length:
            try:
                length_text = raw_length.decode("ascii")
            except UnicodeDecodeError:
                await self._send_error(send, "invalid Content-Length header")
                return
            if not length_text.isdigit():
                await self._send_error(send, "invalid Content-Length header")
                return
            if int(length_text) > MAX_JSON_BODY_BYTES:
                await self._send_error(
                    send,
                    f"JSON request body exceeds {MAX_JSON_BODY_BYTES} bytes",
                    status_code=413,
                    code="request_too_large",
                )
                return

        received_bytes = 0
        deadline = asyncio.get_running_loop().time() + REQUEST_BODY_TIMEOUT_SECONDS

        async def limited_receive() -> dict[str, Any]:
            nonlocal received_bytes
            remaining = deadline - asyncio.get_running_loop().time()
            if remaining <= 0:
                raise RequestBodyTimeoutError("JSON request body read timed out")
            try:
                message = await asyncio.wait_for(receive(), timeout=remaining)
            except TimeoutError as exc:
                raise RequestBodyTimeoutError(
                    "JSON request body read timed out"
                ) from exc
            if message.get("type") == "http.request":
                received_bytes += len(message.get("body") or b"")
                if received_bytes > MAX_JSON_BODY_BYTES:
                    raise RequestBodyTooLargeError(
                        f"JSON request body exceeds {MAX_JSON_BODY_BYTES} bytes"
                    )
            return message

        try:
            await self.app(scope, limited_receive, send)
        except RequestBodyTooLargeError as exc:
            await self._send_error(
                send,
                str(exc),
                status_code=413,
                code="request_too_large",
            )
        except RequestBodyTimeoutError as exc:
            await self._send_error(
                send,
                str(exc),
                status_code=408,
                code="request_timeout",
            )

    @staticmethod
    async def _send_error(
        send: Any,
        message: str,
        *,
        status_code: int = 400,
        code: str = "bad_request",
    ) -> None:
        body = json.dumps(
            _error_payload(message, code=code),
            ensure_ascii=False,
        ).encode("utf-8")
        await send(
            {
                "type": "http.response.start",
                "status": status_code,
                "headers": [
                    (b"content-type", b"application/json"),
                    (b"content-length", str(len(body)).encode("ascii")),
                ],
            }
        )
        await send({"type": "http.response.body", "body": body})


app.add_middleware(RequestSizeLimitMiddleware)

if SETTINGS.cors_origins:
    app.add_middleware(
        CORSMiddleware,
        allow_origins=list(SETTINGS.cors_origins),
        allow_credentials=False,
        allow_methods=["GET", "POST"],
        allow_headers=["Content-Type"],
    )


@app.exception_handler(ValueError)
async def value_error_handler(_request: Request, exc: ValueError) -> JSONResponse:
    return JSONResponse(status_code=400, content=_error_payload(str(exc)))


@app.exception_handler(AccountNotFoundError)
async def account_not_found_handler(
    _request: Request,
    exc: AccountNotFoundError,
) -> JSONResponse:
    return JSONResponse(
        status_code=404,
        content=_error_payload(str(exc), code="account_not_found"),
    )


@app.exception_handler(RequestValidationError)
async def request_validation_error_handler(
    _request: Request,
    _exc: RequestValidationError,
) -> JSONResponse:
    return JSONResponse(
        status_code=400,
        content=_error_payload("invalid request payload", code="invalid_request"),
    )


@app.exception_handler(Exception)
async def unhandled_error_handler(_request: Request, exc: Exception) -> JSONResponse:
    LOGGER.exception("Unhandled HTTP request error: %s", type(exc).__name__)
    return JSONResponse(
        status_code=500,
        content=_error_payload("internal server error", code="internal_error"),
    )


@app.get("/healthz", include_in_schema=False, response_model=None)
async def healthz() -> JSONResponse | dict[str, Any]:
    payload = {
        "status": "ok",
        "version": __version__,
        "frontend": SETTINGS.frontend_dist.is_dir(),
    }
    return payload


def _require_account_text(payload: dict[str, Any]) -> None:
    if not str(payload.get("account_text") or "").strip():
        raise ValueError("account_text is required")


@app.post("/api/accounts")
async def inspect_accounts(payload: AccountRequest) -> dict[str, Any]:
    data = payload.model_dump(exclude_unset=True, exclude_none=True)
    _require_account_text(data)
    service = _new_service()
    return await asyncio.to_thread(
        service.inspect_accounts,
        data,
        SETTINGS.service_config(),
    )


@app.post("/api/fetch")
async def fetch_mail(payload: FetchRequest) -> dict[str, Any]:
    """Fetch one batch through the same service used by the WebSocket route."""
    data = payload.model_dump(exclude_unset=True, exclude_none=True)
    _require_account_text(data)
    service = _new_service()
    return await asyncio.to_thread(
        service.fetch,
        data,
        SETTINGS.service_config(),
    )


@app.post("/api/otp")
async def fetch_otp(payload: OtpRequest) -> dict[str, Any]:
    data = payload.model_dump(exclude_unset=True, exclude_none=True)
    _require_account_text(data)
    service = _new_service()
    return await asyncio.to_thread(
        service.otp,
        data,
        SETTINGS.service_config(),
    )


async def _send_progress(
    websocket: WebSocket,
    payload: dict[str, Any],
) -> bool:
    try:
        await websocket.send_json({"type": "progress", **payload})
    except Exception:
        return False
    return True


async def _run_websocket_fetch(
    websocket: WebSocket,
    payload: dict[str, Any],
) -> None:
    _require_account_text(payload)
    service = _new_service()
    request: PreparedFetch = service.prepare_fetch(
        payload,
        SETTINGS.service_config(),
    )
    total = len(request.accounts)
    if total == 0:
        raise ValueError("no accounts found")

    job_id = uuid4().hex
    await _send_progress(
        websocket,
        {
            "job_id": job_id,
            "status": "started",
            "total": total,
            "completed": 0,
            "failed": 0,
        },
    )

    result_queue: Queue[Any] = Queue()
    cancel_event = Event()

    sentinel = object()

    def run_fetch() -> Any:
        try:
            return service.fetch_prepared(
                request,
                on_result=result_queue.put,
                cancel_event=cancel_event,
            )
        finally:
            # The producer writes this after every callback, so the consumer
            # cannot send the completion event before the last account event.
            result_queue.put(sentinel)

    worker = asyncio.create_task(
        asyncio.to_thread(run_fetch)
    )
    ACTIVE_WORKERS.add(worker)
    next_id = 1
    completed = 0
    failed = 0
    fetched = 0

    try:
        while True:
            try:
                result = result_queue.get_nowait()
            except Empty:
                await asyncio.sleep(0.01)
                continue
            if result is sentinel:
                break

            row, messages, next_id = serialize_fetch_result(
                result,
                next_id=next_id,
            )
            completed += 1
            if not result.is_success:
                failed += 1
            fetched += len(messages)
            event = {
                "job_id": job_id,
                "account": result.account_email,
                "status": "progress" if result.is_success else "account_failed",
                "total": total,
                "completed": completed,
                "failed": failed,
                "fetched": len(messages),
                "messages": messages,
                "row": row,
                "error": result.error,
            }
            if not await _send_progress(websocket, event):
                cancel_event.set()
                worker.cancel()
                return

        # Surface worker-side validation or infrastructure errors after all
        # account-level results have been emitted.
        await worker
    except asyncio.CancelledError:
        cancel_event.set()
        worker.cancel()
        raise
    finally:
        ACTIVE_WORKERS.discard(worker)

    await _send_progress(
        websocket,
        {
            "job_id": job_id,
            "status": "completed",
            "total": total,
            "completed": completed,
            "failed": failed,
            "fetched": fetched,
        },
    )


@app.websocket("/ws/fetch")
async def websocket_fetch(websocket: WebSocket) -> None:
    headers = dict(websocket.scope.get("headers") or [])
    origin = headers.get(b"origin", b"").decode("latin-1") or None
    host = headers.get(b"host", b"").decode("latin-1") or None
    if not is_allowed_origin(origin, host, SETTINGS.cors_origins, websocket.scope.get("scheme", "http")):
        await websocket.close(code=1008)
        return
    await websocket.accept()
    try:
        while True:
            try:
                payload = await websocket.receive_json()
            except WebSocketDisconnect:
                raise
            except (json.JSONDecodeError, TypeError, ValueError) as exc:
                if not await _send_progress(
                    websocket,
                    {"status": "error", "error": f"invalid JSON: {exc}"},
                ):
                    return
                continue

            if not isinstance(payload, dict):
                if not await _send_progress(
                    websocket,
                    {"status": "error", "error": "request payload must be an object"},
                ):
                    return
                continue

            try:
                request = FetchRequest.model_validate(payload)
                await _run_websocket_fetch(
                    websocket, request.model_dump(exclude_unset=True, exclude_none=True)
                )
            except ValidationError:
                if not await _send_progress(
                    websocket,
                    {"status": "error", "error": "invalid request payload"},
                ):
                    return
            except AccountFormatError as exc:
                if not await _send_progress(
                    websocket,
                    {"status": "error", "error": str(exc)},
                ):
                    return
            except ValueError as exc:
                if not await _send_progress(
                    websocket,
                    {"status": "error", "error": str(exc)},
                ):
                    return
    except WebSocketDisconnect:
        return
    except asyncio.CancelledError:
        raise
    except Exception as exc:
        LOGGER.exception("WebSocket request failed: %s", type(exc).__name__)
        await _send_progress(
            websocket,
            {"status": "error", "error": "internal server error"},
        )


@app.api_route(
    "/api/{path:path}",
    methods=["GET", "POST", "PUT", "PATCH", "DELETE"],
    include_in_schema=False,
)
async def unknown_api_route(path: str) -> JSONResponse:
    return JSONResponse(
        status_code=404,
        content=_error_payload(f"API route not found: /api/{path}", code="not_found"),
    )


if SETTINGS.frontend_dist.is_dir():
    # API routes are registered above, so this catch-all does not shadow them.
    app.mount(
        "/",
        StaticFiles(directory=SETTINGS.frontend_dist, html=True),
        name="frontend",
    )
else:

    @app.get("/", include_in_schema=False)
    async def frontend_not_built() -> JSONResponse:
        return JSONResponse(
            status_code=503,
            content=_error_payload(
                "frontend build is missing; run npm run build",
                code="frontend_not_built",
            ),
        )


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Run the Outlook Mail Fetcher production web server."
    )
    parser.add_argument("--host", default="127.0.0.1", help="Bind host.")
    parser.add_argument("--port", type=int, default=8765, help="Bind port.")
    parser.add_argument("--debug", action="store_true", help="Enable debug logging.")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    import uvicorn

    logging.basicConfig(
        level=logging.DEBUG if args.debug else logging.INFO,
        format="%(levelname)s %(name)s: %(message)s",
    )
    uvicorn.run(
        app,
        host=args.host,
        port=args.port,
        log_level="debug" if args.debug else "info",
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
