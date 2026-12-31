"""Unit & safety tests for the Streamlit QGenerator MCP client and service."""

from __future__ import annotations

import io
import json
import sys
import zipfile
from pathlib import Path
from unittest.mock import MagicMock

import httpx
import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backend.app.services.qgenerator_mcp_service import (
    QGeneratorMcpService,
    find_action_key,
    find_download_buttons,
    safe_extract_zip,
)
from backend.app.tools.mcp_client import (
    McpAuthError,
    McpClientError,
    McpProtocolError,
    StreamableHttpMcpClient,
    redact_sensitive,
    validate_mcp_url,
)


def _json_response(payload: dict, status_code: int = 200, headers: dict | None = None) -> httpx.Response:
    req = httpx.Request("POST", "https://qgenerator-akshay.streamlit.app/~/+/_stcore/agent/mcp")
    return httpx.Response(status_code, json=payload, headers=headers or {"content-type": "application/json"}, request=req)


def test_validate_mcp_url_blocks_remote_http() -> None:
    assert validate_mcp_url("https://example.com/mcp") == "https://example.com/mcp"
    assert validate_mcp_url("http://127.0.0.1:8501/mcp") == "http://127.0.0.1:8501/mcp"
    with pytest.raises(McpClientError):
        validate_mcp_url("http://remote-host.example.com/mcp")


def test_redact_sensitive_scrubs_keys_and_values() -> None:
    secret = "sk-test-1234567890abcdef"
    data = {
        "OpenAI API Key": secret,
        "nested": {"note": f"err with {secret}", "ok": "hello"},
    }
    cleaned = redact_sensitive(data, extra_secrets=(secret,))
    assert cleaned["OpenAI API Key"] == "[REDACTED]"
    assert secret not in json.dumps(cleaned)
    assert cleaned["nested"]["ok"] == "hello"


def test_mcp_client_handles_sse_and_retries() -> None:
    sse_body = (
        'event: message\n'
        'data: {"jsonrpc":"2.0","id":1,"result":{"protocolVersion":"2025-11-25","serverInfo":{"name":"streamlit","version":"1.69.0"},"capabilities":{}}}\n\n'
    )
    req = httpx.Request("POST", "https://qgenerator-akshay.streamlit.app/~/+/_stcore/agent/mcp")
    fake_http = MagicMock(spec=httpx.Client)
    fake_http.post.side_effect = [
        httpx.Response(503, text="temporary unavailable", request=req),
        httpx.Response(200, text=sse_body, headers={"content-type": "text/event-stream"}, request=req),
    ]
    client = StreamableHttpMcpClient(
        "https://qgenerator-akshay.streamlit.app/~/+/_stcore/agent/mcp",
        max_retries=2,
        http_client=fake_http,
    )
    info = client.initialize()
    assert info.server_name == "streamlit"
    assert info.protocol_version == "2025-11-25"
    assert fake_http.post.call_count == 2


def test_mcp_client_auth_error_and_malformed_json() -> None:
    req = httpx.Request("POST", "https://qgenerator-akshay.streamlit.app/~/+/_stcore/agent/mcp")
    fake_http = MagicMock(spec=httpx.Client)
    fake_http.post.return_value = httpx.Response(401, text="Unauthorized", request=req)
    client = StreamableHttpMcpClient("https://qgenerator-akshay.streamlit.app/~/+/_stcore/agent/mcp", max_retries=0, http_client=fake_http)
    with pytest.raises(McpAuthError):
        client.initialize()

    fake_http.post.return_value = httpx.Response(200, text="{not-json", headers={"content-type": "application/json"}, request=req)
    with pytest.raises(McpProtocolError):
        client.list_tools()


def test_cross_origin_media_url_blocked() -> None:
    client = StreamableHttpMcpClient("https://qgenerator-akshay.streamlit.app/~/+/_stcore/agent/mcp")
    try:
        resolved = client.resolve_media_url("../../media/abc.zip")
        assert resolved == "https://qgenerator-akshay.streamlit.app/~/+/media/abc.zip"
        with pytest.raises(McpClientError):
            client.resolve_media_url("https://evil.example.com/steal.zip")
    finally:
        client.close()


def test_safe_extract_zip_blocks_zip_slip(tmp_path: Path) -> None:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("../../escape.txt", "boom")
    with pytest.raises(McpClientError):
        safe_extract_zip(buf.getvalue(), tmp_path / "out", bundle_name="evil")


def test_dynamic_widget_lookup_and_wait_timed_out_poll() -> None:
    snap = {
        "session_id": "s_abc",
        "status": "ready",
        "actions": [
            {"key": "$$ID-dyn-1", "kind": "value", "type": "text_input", "label": "OpenAI API Key"},
            {"key": "cfg_sku_count", "kind": "value", "type": "selectbox", "label": "SKU Count"},
        ],
        "tree": {
            "type": "root",
            "children": [
                {
                    "type": "download_button",
                    "key": "$$ID-dl",
                    "props": {
                        "label": "Download RFx + Vendors (.zip)",
                        "file_name": "RFx_and_Vendor_Packets.zip",
                        "mime": "application/zip",
                        "url": "../../media/test.zip",
                    },
                }
            ],
        },
    }
    assert find_action_key(snap, label_contains="openai api key", kind="value") == "$$ID-dyn-1"
    dls = find_download_buttons(snap)
    assert len(dls) == 1 and dls[0]["file_name"] == "RFx_and_Vendor_Packets.zip"

    # Simulate wait_timed_out followed by success
    fake_client = MagicMock(spec=StreamableHttpMcpClient)
    timeout_resp = _json_response({
        "jsonrpc": "2.0",
        "id": 1,
        "result": {
            "isError": True,
            "content": [{"type": "text", "text": json.dumps({"session_id": "s_abc", "error": {"code": "wait_timed_out", "message": "still running"}})}],
        },
    })
    assert timeout_resp.status_code == 200
    from backend.app.tools.mcp_client import McpToolError
    fake_client.call_tool.side_effect = [
        McpToolError("still running", code="wait_timed_out", session_id="s_abc"),
        snap,
    ]
    svc = QGeneratorMcpService(client=fake_client)
    out = svc._interact(fake_client, {"session_id": "s_abc"})
    assert out["status"] == "ready"
    assert fake_client.call_tool.call_count == 2
