"""FastAPI integration routes for the Streamlit QGenerator MCP service.

Zero credentials are accepted from the frontend or exposed in responses.
"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException

from backend.app.services.qgenerator_mcp_service import (
    QGenGenerateRequest,
    QGenGenerateResult,
    QGenHealthStatus,
    QGeneratorMcpService,
)
from backend.app.tools.mcp_client import McpAuthError, McpClientError

router = APIRouter(prefix="/api/integrations/qgenerator", tags=["qgenerator-mcp"])


@router.get("/health", response_model=QGenHealthStatus, summary="Check Streamlit QGenerator MCP connectivity & auth mode")
def qgen_health() -> QGenHealthStatus:
    return QGeneratorMcpService().health_check()


@router.get("/tools", summary="Discover remote QGenerator MCP tools and input schemas")
def qgen_tools() -> dict[str, Any]:
    try:
        info, tools = QGeneratorMcpService().discover_tools()
    except McpAuthError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc
    except McpClientError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    return {
        "server_info": info.model_dump(),
        "tools": [t.model_dump() for t in tools],
    }


@router.post("/generate-package", response_model=QGenGenerateResult, summary="Generate multi-format RFx/vendor dataset package via QGenerator MCP")
def qgen_generate(body: QGenGenerateRequest) -> QGenGenerateResult:
    try:
        return QGeneratorMcpService().generate_vendor_package(body)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except McpAuthError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc
    except McpClientError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
