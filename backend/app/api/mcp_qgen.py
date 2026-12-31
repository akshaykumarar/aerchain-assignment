"""FastAPI integration routes for the Streamlit QGenerator MCP service.

Zero credentials are accepted from the frontend or exposed in responses.
"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException, Query, Response

from backend.app.services.job_queue import enqueue_job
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


@router.post("/generate-package", summary="Generate multi-format RFx/vendor dataset package via QGenerator MCP")
def qgen_generate(
    body: QGenGenerateRequest,
    response: Response,
    async_job: bool = Query(False),
) -> QGenGenerateResult | dict[str, Any]:
    if async_job:
        job, _replayed = enqueue_job(
            "qgen_generate_package",
            {"request": body.model_dump(mode="json")},
            requested_by="operator",
        )
        response.status_code = 202
        return {"queued": True, "job_id": job.id, "job_status": job.status, "queue_position": job.queue_position}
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
