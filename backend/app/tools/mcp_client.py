"""Isolated Streamable HTTP MCP client for remote Streamlit Agent MCP endpoints.

Follows repository rule: all external HTTP/AI calls live under `backend/app/tools/`.
Handles:
- JSON-RPC 2.0 `initialize`, `tools/list`, and `tools/call`
- Both `application/json` and `text/event-stream` (SSE) responses
- Connection errors, timeouts, HTTP 429/5xx retries with exponential backoff
- Explicit auth failure errors (HTTP 401/403)
- Strict HTTPS check (unless explicitly allowed for local development)
- Same-origin media/ZIP download protection with size caps
- Automatic redaction of secret fields in logs, exceptions, and diagnostics
"""

from __future__ import annotations

import json
import logging
import time
from typing import Any
from urllib.parse import urljoin, urlparse

import httpx
from pydantic import BaseModel, Field

logger = logging.getLogger(__name__)

_SECRET_SUBSTRINGS = ("api key", "api_key", "apikey", "password", "secret", "authorization", "token")
_RETRYABLE_STATUS_CODES = {429, 500, 502, 503, 504}


class McpClientError(RuntimeError):
    """Base error for MCP client failures."""


class McpAuthError(McpClientError):
    """Raised when the remote MCP endpoint returns HTTP 401/403."""


class McpProtocolError(McpClientError):
    """Raised when the remote MCP endpoint returns malformed JSON-RPC payloads."""


class McpToolError(McpClientError):
    """Raised when a remote MCP tool call returns `isError: true` or a structured error."""

    def __init__(self, message: str, *, code: str | None = None, session_id: str | None = None) -> None:
        super().__init__(message)
        self.code = code
        self.session_id = session_id


class McpToolDefinition(BaseModel):
    """Discovered MCP tool definition."""

    name: str
    description: str = ""
    input_schema: dict[str, Any] = Field(default_factory=dict)
    annotations: dict[str, Any] = Field(default_factory=dict)


class McpServerInfo(BaseModel):
    """Result of an MCP `initialize` handshake."""

    protocol_version: str = ""
    server_name: str = ""
    server_version: str = ""
    capabilities: dict[str, Any] = Field(default_factory=dict)
    instructions: str = ""


def redact_sensitive(obj: Any, *, extra_secrets: tuple[str, ...] = ()) -> Any:
    """Recursively redact secret-looking keys/values before logging or returning diagnostics."""
    if isinstance(obj, str):
        out = obj
        for sec in extra_secrets:
            if sec and len(sec) >= 8 and sec in out:
                out = out.replace(sec, "[REDACTED]")
        return out
    if isinstance(obj, list):
        return [redact_sensitive(item, extra_secrets=extra_secrets) for item in obj]
    if isinstance(obj, dict):
        cleaned: dict[str, Any] = {}
        for k, v in obj.items():
            kl = str(k).lower()
            if any(tok in kl for tok in _SECRET_SUBSTRINGS):
                cleaned[k] = "[REDACTED]"
            else:
                cleaned[k] = redact_sensitive(v, extra_secrets=extra_secrets)
        return cleaned
    return obj


def validate_mcp_url(url: str, *, allow_insecure_http: bool = False) -> str:
    """Validate that the configured MCP URL is well-formed and uses HTTPS."""
    parsed = urlparse((url or "").strip())
    if parsed.scheme not in ("https", "http") or not parsed.netloc:
        raise McpClientError(f"Invalid MCP server URL: {url!r}")
    if parsed.scheme == "http" and not allow_insecure_http:
        host = (parsed.hostname or "").lower()
        if host not in ("localhost", "127.0.0.1"):
            raise McpClientError(
                "Refusing insecure HTTP MCP endpoint. Use HTTPS or set QGEN_MCP_ALLOW_INSECURE_HTTP=true."
            )
    return url.strip()


def _parse_jsonrpc_response(response: httpx.Response) -> dict[str, Any]:
    """Parse JSON or SSE-framed JSON-RPC 2.0 response payload."""
    ct = (response.headers.get("content-type") or "").lower()
    raw_text = response.text
    if "text/event-stream" in ct:
        data_lines: list[str] = []
        for line in raw_text.splitlines():
            if line.startswith("data:"):
                chunk = line[5:].strip()
                if chunk and chunk != "[DONE]":
                    data_lines.append(chunk)
        if not data_lines:
            raise McpProtocolError("MCP SSE response contained no data events.")
        raw_text = data_lines[-1]

    try:
        payload = json.loads(raw_text)
    except json.JSONDecodeError as exc:
        raise McpProtocolError(f"Malformed JSON response from MCP server: {exc}") from exc

    if not isinstance(payload, dict):
        raise McpProtocolError("MCP JSON-RPC response root must be an object.")
    return payload


def _extract_tool_payload(rpc_result: dict[str, Any]) -> tuple[Any, bool]:
    """Unwrap an MCP `tools/call` result envelope into (parsed_data, is_error)."""
    is_error = bool(rpc_result.get("isError", False))
    content = rpc_result.get("content")
    if isinstance(content, list) and content:
        first = content[0]
        if isinstance(first, dict) and first.get("type") == "text":
            txt = str(first.get("text") or "")
            try:
                return json.loads(txt), is_error
            except json.JSONDecodeError:
                return txt, is_error
    if "structuredContent" in rpc_result:
        return rpc_result["structuredContent"], is_error
    return rpc_result, is_error


class StreamableHttpMcpClient:
    """Reusable synchronous MCP client for Streamable HTTP JSON-RPC 2.0 servers."""

    def __init__(
        self,
        server_url: str,
        *,
        timeout_seconds: float = 120.0,
        max_retries: int = 2,
        allow_insecure_http: bool = False,
        max_download_bytes: int = 50 * 1024 * 1024,
        http_client: httpx.Client | None = None,
    ) -> None:
        self.server_url = validate_mcp_url(server_url, allow_insecure_http=allow_insecure_http)
        self.timeout_seconds = timeout_seconds
        self.max_retries = max(0, max_retries)
        self.max_download_bytes = max_download_bytes
        self._parsed_url = urlparse(self.server_url)
        self._owns_client = http_client is None
        self._client = http_client or httpx.Client(
            timeout=httpx.Timeout(timeout_seconds, connect=15.0),
            follow_redirects=True,
        )
        self._request_id = 0

    def close(self) -> None:
        """Close the underlying HTTP client if owned by this instance."""
        if self._owns_client:
            self._client.close()

    def __enter__(self) -> StreamableHttpMcpClient:
        return self

    def __exit__(self, _exc_type: Any, _exc: Any, _tb: Any) -> None:
        self.close()

    def _next_id(self) -> int:
        self._request_id += 1
        return self._request_id

    def _post_rpc(
        self,
        method: str,
        params: dict[str, Any] | None = None,
        *,
        secret_values: tuple[str, ...] = (),
    ) -> dict[str, Any]:
        """Send a JSON-RPC 2.0 request with retry/backoff and secret-safe logging."""
        body: dict[str, Any] = {
            "jsonrpc": "2.0",
            "id": self._next_id(),
            "method": method,
            "params": params or {},
        }
        headers = {
            "Content-Type": "application/json",
            "Accept": "application/json, text/event-stream",
        }
        last_exc: Exception | None = None

        for attempt in range(self.max_retries + 1):
            t0 = time.monotonic()
            try:
                resp = self._client.post(self.server_url, json=body, headers=headers)
            except (httpx.ConnectError, httpx.TimeoutException, httpx.RemoteProtocolError) as exc:
                last_exc = exc
                elapsed_ms = int((time.monotonic() - t0) * 1000)
                logger.warning(
                    "MCP %s attempt %d/%d failed (%s, %dms)",
                    method, attempt + 1, self.max_retries + 1, type(exc).__name__, elapsed_ms,
                )
                if attempt < self.max_retries:
                    time.sleep(min(2.0 ** attempt, 6.0))
                    continue
                raise McpClientError(f"MCP connection/timeout error on {method}: {type(exc).__name__}") from exc

            elapsed_ms = int((time.monotonic() - t0) * 1000)
            if resp.status_code in (401, 403):
                raise McpAuthError(
                    f"MCP endpoint rejected authentication/authorization with HTTP {resp.status_code}."
                )
            if resp.status_code in _RETRYABLE_STATUS_CODES and attempt < self.max_retries:
                logger.warning(
                    "MCP %s returned HTTP %d (%dms); retrying %d/%d",
                    method, resp.status_code, elapsed_ms, attempt + 1, self.max_retries + 1,
                )
                time.sleep(min(2.0 ** attempt, 6.0))
                continue
            if resp.status_code >= 400:
                snippet = str(redact_sensitive(resp.text[:300], extra_secrets=secret_values))
                raise McpClientError(f"MCP HTTP {resp.status_code} on {method}: {snippet}")

            payload = _parse_jsonrpc_response(resp)
            if "error" in payload and payload["error"] is not None:
                err = payload["error"]
                if isinstance(err, dict):
                    msg = str(redact_sensitive(err.get("message") or str(err), extra_secrets=secret_values))
                    code = str(err.get("code")) if err.get("code") is not None else None
                else:
                    msg = str(redact_sensitive(str(err), extra_secrets=secret_values))
                    code = None
                raise McpProtocolError(f"MCP JSON-RPC error ({code}): {msg}")

            result = payload.get("result")
            if not isinstance(result, dict):
                raise McpProtocolError(f"MCP {method} returned non-object result.")
            logger.info("MCP %s succeeded in %dms", method, elapsed_ms)
            return result

        raise McpClientError(f"MCP request {method} failed after retries: {last_exc}")

    def initialize(self, *, client_name: str = "aerchain-rfx-copilot", client_version: str = "1.0.0") -> McpServerInfo:
        """Execute MCP `initialize` handshake."""
        result = self._post_rpc(
            "initialize",
            {
                "protocolVersion": "2025-11-25",
                "capabilities": {},
                "clientInfo": {"name": client_name, "version": client_version},
            },
        )
        info = result.get("serverInfo") if isinstance(result.get("serverInfo"), dict) else {}
        return McpServerInfo(
            protocol_version=str(result.get("protocolVersion") or ""),
            server_name=str(info.get("name") or ""),
            server_version=str(info.get("version") or ""),
            capabilities=result.get("capabilities") if isinstance(result.get("capabilities"), dict) else {},
            instructions=str(result.get("instructions") or ""),
        )

    def list_tools(self) -> list[McpToolDefinition]:
        """Discover available MCP tools and their schemas via `tools/list`."""
        result = self._post_rpc("tools/list", {})
        raw_tools = result.get("tools")
        if not isinstance(raw_tools, list):
            raise McpProtocolError("MCP tools/list did not return a list under 'tools'.")
        out: list[McpToolDefinition] = []
        for item in raw_tools:
            if not isinstance(item, dict) or not item.get("name"):
                continue
            out.append(
                McpToolDefinition(
                    name=str(item["name"]),
                    description=str(item.get("description") or ""),
                    input_schema=item.get("inputSchema") if isinstance(item.get("inputSchema"), dict) else {},
                    annotations=item.get("annotations") if isinstance(item.get("annotations"), dict) else {},
                )
            )
        return out

    def call_tool(
        self,
        name: str,
        arguments: dict[str, Any] | None = None,
        *,
        secret_values: tuple[str, ...] = (),
        raise_on_tool_error: bool = True,
    ) -> Any:
        """Invoke a remote MCP tool and return its unwrapped JSON/text payload."""
        result = self._post_rpc(
            "tools/call",
            {"name": name, "arguments": arguments or {}},
            secret_values=secret_values,
        )
        data, is_error = _extract_tool_payload(result)
        if is_error and raise_on_tool_error:
            err_code = None
            sid = None
            msg = "MCP tool returned an error."
            if isinstance(data, dict):
                sid = data.get("session_id")
                err = data.get("error")
                if isinstance(err, dict):
                    err_code = str(err.get("code")) if err.get("code") is not None else None
                    msg = str(err.get("message") or msg)
                elif err is not None:
                    msg = str(err)
            elif isinstance(data, str) and data:
                msg = data
            msg = str(redact_sensitive(msg, extra_secrets=secret_values))
            raise McpToolError(msg, code=err_code, session_id=str(sid) if sid else None)
        return data

    def resolve_media_url(self, relative_or_abs_url: str) -> str:
        """Resolve a Streamlit media URL strictly against the same MCP host/origin."""
        raw = (relative_or_abs_url or "").strip()
        if not raw:
            raise McpClientError("Empty media URL.")
        resolved = urljoin(self.server_url, raw)
        # Streamlit serves ../../media/<file> under /~/+/media/<file> relative to /~/+/_stcore/agent/mcp
        parsed_res = urlparse(resolved)
        if parsed_res.scheme != self._parsed_url.scheme or parsed_res.netloc != self._parsed_url.netloc:
            raise McpClientError(
                f"Blocked cross-origin media URL ({parsed_res.netloc!r} != {self._parsed_url.netloc!r})."
            )
        return resolved

    def download_bytes(self, relative_or_abs_url: str) -> tuple[bytes, str]:
        """Download a generated binary artifact from the same MCP origin with size cap."""
        target_url = self.resolve_media_url(relative_or_abs_url)
        last_exc: Exception | None = None
        for attempt in range(self.max_retries + 1):
            try:
                with self._client.stream("GET", target_url) as resp:
                    if resp.status_code in (401, 403):
                        raise McpAuthError(f"Media download rejected with HTTP {resp.status_code}.")
                    if resp.status_code in _RETRYABLE_STATUS_CODES and attempt < self.max_retries:
                        time.sleep(min(2.0 ** attempt, 6.0))
                        continue
                    if resp.status_code >= 400:
                        raise McpClientError(f"Media download failed with HTTP {resp.status_code}.")
                    chunks: list[bytes] = []
                    total = 0
                    for chunk in resp.iter_bytes():
                        total += len(chunk)
                        if total > self.max_download_bytes:
                            raise McpClientError(
                                f"Downloaded artifact exceeded limit ({self.max_download_bytes} bytes)."
                            )
                        chunks.append(chunk)
                    return b"".join(chunks), (resp.headers.get("content-type") or "application/octet-stream")
            except (httpx.ConnectError, httpx.TimeoutException, httpx.RemoteProtocolError) as exc:
                last_exc = exc
                if attempt < self.max_retries:
                    time.sleep(min(2.0 ** attempt, 6.0))
                    continue
                raise McpClientError(f"Media download error: {type(exc).__name__}") from exc
        raise McpClientError(f"Media download failed after retries: {last_exc}")
