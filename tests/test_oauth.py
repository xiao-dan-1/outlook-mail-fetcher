"""oauth.get_cached_access_token 进程内缓存测试。"""
from __future__ import annotations

import unittest
from unittest.mock import patch

from mail_receiver.accounts import Account
from mail_receiver import oauth


def _account() -> Account:
    return Account(
        email="user@outlook.com",
        password="secret",
        client_id="client-id",
        refresh_token="refresh-token",
        source_line=1,
    )


class OAuthTokenCacheTests(unittest.TestCase):
    def setUp(self) -> None:
        oauth._token_cache.clear()

    def tearDown(self) -> None:
        oauth._token_cache.clear()

    def test_cached_token_is_reused_within_ttl(self) -> None:
        calls: list[int] = []

        def fake_refresh(_account, **_kwargs):
            calls.append(1)
            return oauth.OAuthToken(access_token="tok-1", expires_in=3600, scope="scope")

        with patch("mail_receiver.oauth.refresh_access_token", side_effect=fake_refresh):
            first = oauth.get_cached_access_token(_account())
            second = oauth.get_cached_access_token(_account())

        self.assertEqual(first.access_token, "tok-1")
        self.assertEqual(second.access_token, "tok-1")
        self.assertEqual(len(calls), 1)  # 第二次命中缓存，不再 refresh

    def test_expired_token_triggers_refresh(self) -> None:
        calls: list[int] = []

        def fake_refresh(_account, **_kwargs):
            calls.append(1)
            return oauth.OAuthToken(
                access_token=f"tok-{len(calls)}", expires_in=3600, scope="scope"
            )

        with patch("mail_receiver.oauth.refresh_access_token", side_effect=fake_refresh):
            first = oauth.get_cached_access_token(_account())

        # 模拟 token 过期：把缓存 entry 的 expiry 改成过去
        key = next(iter(oauth._token_cache))
        _expiry, token = oauth._token_cache[key]
        oauth._token_cache[key] = (0.0, token)

        with patch("mail_receiver.oauth.refresh_access_token", side_effect=fake_refresh):
            second = oauth.get_cached_access_token(_account())

        self.assertEqual(first.access_token, "tok-1")
        self.assertEqual(second.access_token, "tok-2")  # 过期后重新刷新
        self.assertEqual(len(calls), 2)


if __name__ == "__main__":
    unittest.main()
