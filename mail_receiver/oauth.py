from __future__ import annotations

from dataclasses import dataclass
import hashlib
import json
import threading
import time
import urllib.error
import urllib.parse
import urllib.request

from .accounts import Account


TOKEN_ENDPOINT = "https://login.microsoftonline.com/consumers/oauth2/v2.0/token"
DEFAULT_SCOPE = "https://outlook.office.com/IMAP.AccessAsUser.All offline_access"


class OAuthError(RuntimeError):
    """Raised when Microsoft OAuth token refresh fails."""

    stage = "oauth"


@dataclass(frozen=True)
class OAuthToken:
    access_token: str
    expires_in: int | None = None
    scope: str | None = None
    token_type: str | None = None


_ERROR_TEXT_LIMIT = 384


def _safe_error_text(value: object, *secrets: str) -> str:
    text = " ".join(str(value).split())
    for secret in secrets:
        if secret:
            text = text.replace(secret, "[redacted]")
            for encoded in {
                urllib.parse.quote(secret),
                urllib.parse.quote(secret, safe=""),
                urllib.parse.quote_plus(secret),
            }:
                text = text.replace(encoded, "[redacted]")
    return text[:_ERROR_TEXT_LIMIT]


def refresh_access_token(
    account: Account,
    *,
    endpoint: str = TOKEN_ENDPOINT,
    scope: str = DEFAULT_SCOPE,
    timeout: int = 30,
) -> OAuthToken:
    payload = urllib.parse.urlencode(
        {
            "client_id": account.client_id,
            "grant_type": "refresh_token",
            "refresh_token": account.refresh_token,
            "scope": scope,
        }
    ).encode("utf-8")
    request = urllib.request.Request(
        endpoint,
        data=payload,
        headers={"Content-Type": "application/x-www-form-urlencoded"},
        method="POST",
    )

    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            data = json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        body = exc.read().decode("utf-8", errors="replace")
        try:
            error_data = json.loads(body)
        except json.JSONDecodeError:
            error_data = None
        if isinstance(error_data, dict):
            details = " ".join(
                value for key in ("error", "error_description")
                if isinstance(value := error_data.get(key), str)
            )
            details = _safe_error_text(details, account.refresh_token)
            if not details:
                details = "provider error"
        else:
            details = "provider error"
        raise OAuthError(
            f"token refresh failed with HTTP {exc.code}: {details}"
        ) from exc
    except urllib.error.URLError as exc:
        reason = _safe_error_text(exc.reason, account.refresh_token)
        raise OAuthError(f"token refresh network error: {reason}") from exc
    except json.JSONDecodeError as exc:
        raise OAuthError("token refresh returned invalid JSON") from exc

    if not isinstance(data, dict):
        raise OAuthError("token refresh returned a non-object JSON response")
    access_token = data.get("access_token")
    if not isinstance(access_token, str) or not access_token:
        raise OAuthError("token refresh response did not contain a valid access_token")

    return OAuthToken(
        access_token=access_token,
        expires_in=data.get("expires_in"),
        scope=data.get("scope"),
        token_type=data.get("token_type"),
    )


# ── 进程内 access_token 缓存(线程安全) ─────────────────────────────
# 收码服务被注册机按轮询间隔反复请求, 每次请求此前都重新 refresh token:
#  1) 多花 ~200-500ms 的 OAuth 往返; 2) 高频 refresh 会放大 Microsoft 风控
#  (AADSTS70000 abuse mode)。按 (client_id, refresh_token, scope) 缓存 access_token,
#  过期前复用, 大幅降低 refresh 频率。
_token_cache: dict[str, tuple[float, str]] = {}  # key -> (expiry_epoch, access_token)
_token_cache_lock = threading.Lock()
_token_refreshing: dict[str, threading.Event] = {}
_TOKEN_CACHE_MAX = 1024
_TOKEN_CACHE_SKEW = 30  # 提前 30s 视为过期, 避免边界竞态


def _token_cache_key(
    account: Account,
    scope: str,
    endpoint: str = TOKEN_ENDPOINT,
) -> str:
    encoded = json.dumps(
        [endpoint, account.client_id, account.refresh_token, scope],
        ensure_ascii=False,
        separators=(",", ":"),
    ).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def clear_token_cache() -> None:
    """Clear process-local tokens, primarily for lifecycle hooks and tests."""
    with _token_cache_lock:
        _token_cache.clear()


def get_cached_access_token(
    account: Account,
    *,
    endpoint: str = TOKEN_ENDPOINT,
    scope: str = DEFAULT_SCOPE,
    timeout: int = 30,
) -> OAuthToken:
    """带进程内缓存的 access_token 获取(线程安全)。

    缓存命中直接返回(避免重复 refresh); 未命中/过期则 refresh 后写入缓存。
    """
    key = _token_cache_key(account, scope, endpoint)

    # Only one caller refreshes a missing key. Other callers wait and then
    # re-check the cache, which avoids an OAuth refresh stampede.
    while True:
        now = time.time()
        with _token_cache_lock:
            entry = _token_cache.get(key)
            if entry is not None and now < entry[0] - _TOKEN_CACHE_SKEW:
                expiry, access_token = entry
                return OAuthToken(
                    access_token=access_token,
                    expires_in=max(1, int(expiry - now)),
                    scope=scope,
                )
            _token_cache.pop(key, None)
            refresh_event = _token_refreshing.get(key)
            if refresh_event is None:
                refresh_event = threading.Event()
                _token_refreshing[key] = refresh_event
                break
        refresh_event.wait(timeout=max(1, timeout) + 5)

    try:
        token = refresh_access_token(
            account,
            endpoint=endpoint,
            scope=scope,
            timeout=timeout,
        )
        raw_expires_in = getattr(token, "expires_in", None)
        try:
            expires_in = max(1.0, float(raw_expires_in or 3600))
        except (TypeError, ValueError):
            expires_in = 3600.0
        expiry = time.time() + expires_in
        with _token_cache_lock:
            _token_cache[key] = (expiry, token.access_token)
            if len(_token_cache) > _TOKEN_CACHE_MAX:
                # 控制内存: 先清已过期, 仍超限则淘汰最早过期的若干条
                now = time.time()
                expired = [
                    cache_key
                    for cache_key, (exp, _) in _token_cache.items()
                    if exp <= now
                ]
                for cache_key in expired:
                    _token_cache.pop(cache_key, None)
                if len(_token_cache) > _TOKEN_CACHE_MAX:
                    stale = sorted(
                        _token_cache.items(), key=lambda item: item[1][0]
                    )[: max(1, len(_token_cache) // 4)]
                    for cache_key, _ in stale:
                        _token_cache.pop(cache_key, None)
        return token
    finally:
        with _token_cache_lock:
            refresh_event = _token_refreshing.pop(key, None)
            if refresh_event is not None:
                refresh_event.set()
