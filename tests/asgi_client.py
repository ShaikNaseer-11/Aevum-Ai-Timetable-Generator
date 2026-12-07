"""Lightweight zero-dependency ASGI test client for FastAPI endpoints."""
import contextlib
import functools
import json as json_lib
from dataclasses import dataclass
from typing import Any, Dict, Optional
from urllib.parse import urlencode

import anyio.to_thread
import fastapi.concurrency as fc
import fastapi.dependencies.utils as fdu
import fastapi.routing as fr
import starlette.concurrency as sc


async def _direct_run_sync(func, *args, cancellable=False, limiter=None, **kwargs):
    """Execute sync FastAPI handlers directly without spawning worker threads."""
    if kwargs:
        return functools.partial(func, **kwargs)(*args)
    return func(*args)


@contextlib.asynccontextmanager
async def _direct_contextmanager_in_threadpool(cm):
    """Drive sync generator dependencies (e.g., get_db) directly in-process."""
    yield cm.__enter__()
    try:
        cm.__exit__(None, None, None)
    except Exception:
        raise


def _run_coro_sync(coro):
    """Drive an in-process ASGI coroutine synchronously without creating event-loop sockets."""
    try:
        while True:
            yielded = coro.send(None)
            if yielded is not None:
                raise RuntimeError(f"Unexpected suspension on {yielded!r} inside in-process ASGI test")
    except StopIteration as exc:
        return exc.value


@dataclass
class ASGIResponse:
    status_code: int
    headers: Dict[str, str]
    content: bytes

    @property
    def text(self) -> str:
        return self.content.decode("utf-8", errors="replace")

    def json(self) -> Any:
        return json_lib.loads(self.text)


class ASGITestClient:
    """Invoke a Starlette/FastAPI ASGI application in-process without requiring httpx."""

    def __init__(self, app):
        self.app = app

    def request(
        self,
        method: str,
        path: str,
        json: Any = None,
        params: Optional[Dict[str, Any]] = None,
        headers: Optional[Dict[str, str]] = None,
    ) -> ASGIResponse:
        orig_anyio = anyio.to_thread.run_sync
        orig_sc = sc.run_in_threadpool
        orig_fr = fr.run_in_threadpool
        orig_fdu = fdu.run_in_threadpool
        orig_cm_fc = fc.contextmanager_in_threadpool
        orig_cm_fdu = fdu.contextmanager_in_threadpool
        anyio.to_thread.run_sync = _direct_run_sync
        sc.run_in_threadpool = _direct_run_sync
        fr.run_in_threadpool = _direct_run_sync
        fdu.run_in_threadpool = _direct_run_sync
        fc.contextmanager_in_threadpool = _direct_contextmanager_in_threadpool
        fdu.contextmanager_in_threadpool = _direct_contextmanager_in_threadpool
        try:
            return _run_coro_sync(self._async_request(method, path, json=json, params=params, headers=headers))
        finally:
            anyio.to_thread.run_sync = orig_anyio
            sc.run_in_threadpool = orig_sc
            fr.run_in_threadpool = orig_fr
            fdu.run_in_threadpool = orig_fdu
            fc.contextmanager_in_threadpool = orig_cm_fc
            fdu.contextmanager_in_threadpool = orig_cm_fdu

    async def _async_request(
        self,
        method: str,
        path: str,
        json: Any = None,
        params: Optional[Dict[str, Any]] = None,
        headers: Optional[Dict[str, str]] = None,
    ) -> ASGIResponse:
        body = b""
        raw_headers = [(b"host", b"testserver")]
        if headers:
            for k, v in headers.items():
                raw_headers.append((k.lower().encode("latin-1"), v.encode("latin-1")))
        if json is not None:
            body = json_lib.dumps(json).encode("utf-8")
            raw_headers.append((b"content-type", b"application/json"))
            raw_headers.append((b"content-length", str(len(body)).encode("latin-1")))

        query_bytes = urlencode(params).encode("latin-1") if params else b""
        scope = {
            "type": "http",
            "asgi": {"version": "3.0"},
            "http_version": "1.1",
            "method": method.upper(),
            "scheme": "http",
            "path": path,
            "raw_path": path.encode("latin-1"),
            "query_string": query_bytes,
            "headers": raw_headers,
            "client": ("127.0.0.1", 50000),
            "server": ("testserver", 80),
        }

        request_sent = False

        async def receive():
            nonlocal request_sent
            if not request_sent:
                request_sent = True
                return {"type": "http.request", "body": body, "more_body": False}
            return {"type": "http.disconnect"}

        status_code = 500
        resp_headers: Dict[str, str] = {}
        chunks = []

        async def send(message):
            nonlocal status_code
            if message["type"] == "http.response.start":
                status_code = message["status"]
                resp_headers.update(
                    {k.decode("latin-1").lower(): v.decode("latin-1") for k, v in message.get("headers", [])}
                )
            elif message["type"] == "http.response.body":
                chunks.append(message.get("body", b""))

        await self.app(scope, receive, send)
        return ASGIResponse(status_code=status_code, headers=resp_headers, content=b"".join(chunks))

    def get(self, path: str, **kwargs) -> ASGIResponse:
        return self.request("GET", path, **kwargs)

    def post(self, path: str, **kwargs) -> ASGIResponse:
        return self.request("POST", path, **kwargs)

    def put(self, path: str, **kwargs) -> ASGIResponse:
        return self.request("PUT", path, **kwargs)

    def delete(self, path: str, **kwargs) -> ASGIResponse:
        return self.request("DELETE", path, **kwargs)

    def options(self, path: str, **kwargs) -> ASGIResponse:
        return self.request("OPTIONS", path, **kwargs)
