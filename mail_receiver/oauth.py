from __future__ import annotations

from dataclasses import dataclass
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


@dataclass(frozen=True)
class OAuthToken:
    access_token: str
    expires_in: int | None = None
    scope: str | None = None
    token_type: str | None = None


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
        raise OAuthError(f"token refresh failed with HTTP {exc.code}: {body}") from exc
    except urllib.error.URLError as exc:
        raise OAuthError(f"token refresh network error: {exc.reason}") from exc
    except json.JSONDecodeError as exc:
        raise OAuthError("token refresh returned invalid JSON") from exc

    access_token = data.get("access_token")
    if not access_token:
        raise OAuthError(f"token refresh response did not contain access_token: {data}")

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
_TOKEN_CACHE_MAX = 1024
_TOKEN_CACHE_SKEW = 30  # 提前 30s 视为过期, 避免边界竞态


def _token_cache_key(account: Account, scope: str) -> str:
    return f"{account.client_id}\x00{account.refresh_token}\x00{scope}"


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
    key = _token_cache_key(account, scope)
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

    token = refresh_access_token(account, endpoint=endpoint, scope=scope, timeout=timeout)
    expires_in = getattr(token, "expires_in", None) or 3600
    with _token_cache_lock:
        _token_cache[key] = (now + expires_in, token.access_token)
        if len(_token_cache) > _TOKEN_CACHE_MAX:
            # 控制内存: 先清已过期, 仍超限则淘汰最早过期的若干条
            expired = [k for k, (exp, _) in _token_cache.items() if exp <= now]
            for k in expired:
                _token_cache.pop(k, None)
            if len(_token_cache) > _TOKEN_CACHE_MAX:
                stale = sorted(
                    _token_cache.items(), key=lambda kv: kv[1][0]
                )[: len(_token_cache) // 4]
                for k, _ in stale:
                    _token_cache.pop(k, None)
    return token
