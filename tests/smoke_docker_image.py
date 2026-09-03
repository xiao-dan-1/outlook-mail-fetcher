from __future__ import annotations

import argparse
import json
import re
import socket
import subprocess
import time
from typing import Any
from urllib.error import URLError
from urllib.request import Request, urlopen
from uuid import uuid4


CONTAINER_PORT = 8765
STARTUP_TIMEOUT_SECONDS = 45
WEBSOCKET_SMOKE_CODE = r"""
import json
from websockets.sync.client import connect

payload = {
    "account_text": "socket@example.com----password----client-id----refresh-token",
    "mock": True,
    "limit": 1,
}
events = []
with connect("ws://127.0.0.1:8765/ws/fetch", open_timeout=5) as websocket:
    websocket.send(json.dumps(payload))
    for _ in range(10):
        event = json.loads(websocket.recv(timeout=10))
        events.append(event)
        if event.get("status") == "completed":
            break

statuses = [event.get("status") for event in events]
assert statuses[0] == "started", statuses
assert "progress" in statuses, statuses
assert statuses[-1] == "completed", statuses
progress = next(event for event in events if event.get("status") == "progress")
assert progress.get("fetched") == 1, progress
assert len(progress.get("messages", [])) == 1, progress
print("websocket smoke passed")
"""


def run_docker(*arguments: str, check: bool = True) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["docker", *arguments],
        check=check,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )


def request_json(url: str, *, payload: dict[str, Any] | None = None) -> dict[str, Any]:
    body = None
    headers: dict[str, str] = {}
    if payload is not None:
        body = json.dumps(payload).encode("utf-8")
        headers["Content-Type"] = "application/json"
    request = Request(url, data=body, headers=headers, method="POST" if body else "GET")
    with urlopen(request, timeout=5) as response:
        if response.status != 200:
            raise RuntimeError(f"{url} returned HTTP {response.status}")
        data = json.loads(response.read().decode("utf-8"))
    if not isinstance(data, dict):
        raise RuntimeError(f"{url} did not return a JSON object")
    return data


def wait_until_healthy(base_url: str) -> dict[str, Any]:
    deadline = time.monotonic() + STARTUP_TIMEOUT_SECONDS
    last_error: Exception | None = None
    while time.monotonic() < deadline:
        try:
            health = request_json(f"{base_url}/healthz")
            if health.get("status") == "ok" and health.get("frontend") is True:
                return health
            last_error = RuntimeError(f"unhealthy response: {health!r}")
        except (OSError, URLError, ValueError, RuntimeError) as exc:
            last_error = exc
        time.sleep(0.5)
    raise RuntimeError(f"container did not become healthy: {last_error}")


def available_host_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as listener:
        listener.bind(("127.0.0.1", 0))
        return int(listener.getsockname()[1])


def verify_application(base_url: str) -> None:
    health = wait_until_healthy(base_url)
    if not health.get("version"):
        raise RuntimeError("/healthz did not return a version")

    with urlopen(f"{base_url}/", timeout=5) as response:
        html = response.read().decode("utf-8")
    asset_match = re.search(r'(?:src|href)="(/assets/[^"]+)"', html)
    if asset_match is None:
        raise RuntimeError("React entry page does not reference a built asset")
    with urlopen(f"{base_url}{asset_match.group(1)}", timeout=5) as response:
        if not response.read(1):
            raise RuntimeError("React asset is empty")

    fetch_result = request_json(
        f"{base_url}/api/fetch",
        payload={
            "account_text": "smoke@example.com----password----client-id----refresh-token",
            "mock": True,
            "limit": 1,
        },
    )
    if fetch_result.get("fetched") != 1 or len(fetch_result.get("messages", [])) != 1:
        raise RuntimeError(f"mock fetch returned an unexpected response: {fetch_result!r}")


def verify_container_runtime(container_name: str) -> None:
    user = run_docker("exec", container_name, "id", "-u").stdout.strip()
    if user in ("", "0"):
        raise RuntimeError(f"container is not running as the application user: {user!r}")
    result = run_docker(
        "exec",
        container_name,
        "python",
        "-c",
        WEBSOCKET_SMOKE_CODE,
    )
    if "websocket smoke passed" not in result.stdout:
        raise RuntimeError(f"WebSocket smoke produced unexpected output: {result.stdout!r}")


def smoke_image(image: str) -> None:
    container_name = f"outlook-mail-fetcher-smoke-{uuid4().hex[:12]}"
    port = available_host_port()
    started = False
    try:
        run_docker(
            "run",
            "--detach",
            "--rm",
            "--name",
            container_name,
            "--publish",
            f"127.0.0.1:{port}:{CONTAINER_PORT}",
            image,
        )
        started = True
        verify_application(f"http://127.0.0.1:{port}")
        verify_container_runtime(container_name)
        print(f"smoke test passed for {image} on port {port}")
    except Exception:
        if started:
            logs = run_docker("logs", container_name, check=False)
            if logs.stdout:
                print(logs.stdout)
            if logs.stderr:
                print(logs.stderr)
        raise
    finally:
        if started:
            run_docker("stop", "--time", "2", container_name, check=False)


def main() -> int:
    parser = argparse.ArgumentParser(description="Smoke test a built application image.")
    parser.add_argument("image", help="Local Docker image tag to run.")
    arguments = parser.parse_args()
    smoke_image(arguments.image)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
