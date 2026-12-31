"""Reusable Streamlit QGenerator MCP integration service.

Encapsulates all QGenerator workflow interactions (health check, tool discovery,
dynamic widget key resolution, RFx setup, vendor mix selection, generation,
optional ephemeral OpenAI key injection, and safe ZIP artifact retrieval).

Security invariants:
- Reuses `Settings.openai_api_key`; NEVER introduces a second API key.
- By default (`QGEN_MCP_USE_PROJECT_OPENAI_KEY=false`), the project's key is NOT sent
  to the remote Streamlit host. When explicitly enabled by an operator, it is injected
  over HTTPS only into the sidebar password widget and redacted from all logs/reports.
- Extracted artifacts are stored strictly under `data/e2e_runs/<test_run_id>/` with
  Zip-Slip protection and SHA-256 checksums. Ground truth stays separated from vendor packets.
"""

from __future__ import annotations

import hashlib
import io
import json
import logging
import re
import time
import zipfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from uuid import UUID

from pydantic import BaseModel, Field

from backend.app.config import PROJECT_ROOT, get_settings
from backend.app.db.connection import get_conn
from backend.app.tools.mcp_client import (
    McpClientError,
    McpServerInfo,
    McpToolDefinition,
    McpToolError,
    StreamableHttpMcpClient,
    redact_sensitive,
)

logger = logging.getLogger(__name__)

E2E_RUNS_ROOT = PROJECT_ROOT / "data" / "e2e_runs"
_SAFE_RUN_ID_RE = re.compile(r"^[A-Za-z0-9._-]+$")
_MAX_ZIP_FILES = 500
_MAX_ZIP_UNCOMPRESSED_BYTES = 120 * 1024 * 1024

ALL_PACKET_TYPES = (
    "Standard 4-Tab Excel",
    "Messy Excel + Email",
    "Clean PDF + Certs",
    "Clean Inline Email",
    "Old-School Bad Email + Images",
    "Rate Card PDF + Photo",
    "Word Prose + Addendum",
    "Combo (Email+XLSX+PDF+DOCX+Img)",
)


class QGenHealthStatus(BaseModel):
    """Independent health & auth snapshot for the remote QGenerator MCP server."""

    reachable: bool
    server_url: str
    server_info: McpServerInfo | None = None
    tools: list[str] = Field(default_factory=list)
    streamlit_ai_key_configured_remotely: bool = False
    project_key_forwarding_enabled: bool = False
    auth_mode: str = "deterministic_only"
    error: str | None = None
    checked_at: str


class QGenGenerateRequest(BaseModel):
    """Typed parameters for generating a vendor response package via QGenerator MCP."""

    test_run_id: str = Field(..., min_length=3, max_length=80)
    rfx_id: UUID | None = Field(
        None,
        description="Optional existing active RFx UUID to serialize into QGenerator 'Use My Existing RFx'.",
    )
    existing_rfx_text: str | None = Field(
        None,
        description="Optional raw JSON/CSV/Markdown RFx text to paste into QGenerator.",
    )
    category: str = "Corrugated Packaging"
    office_label_contains: str = "Bangalore"
    sku_count: str = "30"
    feedback_prompt: str = ""
    num_vendors: int = Field(5, ge=1, le=50)
    vendor_source: str = "Generate Brand-New Vendors"
    edge_profile: str = "Balanced (Recommended)"
    packet_mix_mode: str = "Specify Output Types"
    selected_packets: list[str] = Field(
        default_factory=lambda: [
            "Standard 4-Tab Excel",
            "Clean PDF + Certs",
            "Word Prose + Addendum",
            "Rate Card PDF + Photo",
            "Old-School Bad Email + Images",
        ]
    )
    image_quality: str = "Combo (Clean + Bad Pages)"
    include_adversarial: bool = True
    include_answer_key: bool = True
    seed: int = 0
    usd_to_inr_rate: float = Field(95.0, gt=0, le=200)
    use_ai_if_available: bool = False
    download_answer_key_zip: bool = True
    download_complete_zip: bool = True


class ArtifactEntry(BaseModel):
    """Metadata for a single downloaded/extracted artifact file."""

    bundle: str
    relative_path: str
    local_path: str
    byte_size: int
    sha256: str
    extension: str


class QGenGenerateResult(BaseModel):
    """Complete result returned after a QGenerator MCP generation run."""

    test_run_id: str
    session_id: str
    output_dir: str
    ai_enabled: bool
    auth_mode: str
    tool_calls_log: list[dict[str, Any]] = Field(default_factory=list)
    bundles_downloaded: dict[str, dict[str, Any]] = Field(default_factory=dict)
    artifacts: list[ArtifactEntry] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    manifest_path: str
    generated_at: str


def _sanitize_run_id(test_run_id: str) -> str:
    rid = (test_run_id or "").strip()
    if not _SAFE_RUN_ID_RE.match(rid):
        raise ValueError(f"Invalid test_run_id {test_run_id!r}. Allowed: letters, digits, '.', '_', '-'.")
    return rid


def _walk_nodes(node: dict[str, Any]):
    """Yield every node in a Streamlit MCP widget tree."""
    if not isinstance(node, dict):
        return
    yield node
    for child in node.get("children") or []:
        if isinstance(child, dict):
            yield from _walk_nodes(child)


def find_action_key(snapshot: dict[str, Any], *, label_contains: str, kind: str | None = None) -> str | None:
    """Resolve an active MCP widget/button key dynamically by label (never hardcode $$ID-* keys)."""
    needle = label_contains.lower()
    for action in snapshot.get("actions") or []:
        if not isinstance(action, dict):
            continue
        if kind and action.get("kind") != kind:
            continue
        lbl = str(action.get("label") or "").lower()
        if needle in lbl:
            return str(action.get("key") or "") or None
    return None


def find_node_by_key_or_label(
    snapshot: dict[str, Any],
    *,
    key: str | None = None,
    label_contains: str | None = None,
    node_type: str | None = None,
) -> dict[str, Any] | None:
    """Find a widget node in the latest Streamlit tree."""
    needle = label_contains.lower() if label_contains else None
    for node in _walk_nodes(snapshot.get("tree") or {}):
        if node_type and node.get("type") != node_type:
            continue
        if key and node.get("key") == key:
            return node
        if needle:
            lbl = str((node.get("props") or {}).get("label") or "").lower()
            if needle in lbl:
                return node
    return None


def find_download_buttons(snapshot: dict[str, Any]) -> list[dict[str, Any]]:
    """Return all downloadable button metadata nodes from a Streamlit snapshot."""
    found: list[dict[str, Any]] = []
    for node in _walk_nodes(snapshot.get("tree") or {}):
        if node.get("type") != "download_button":
            continue
        props = node.get("props") or {}
        if props.get("url"):
            found.append({
                "key": node.get("key"),
                "label": props.get("label") or "",
                "file_name": props.get("file_name") or "download.bin",
                "mime": props.get("mime") or "application/octet-stream",
                "url": props.get("url"),
            })
    return found


def safe_extract_zip(zip_bytes: bytes, dest_dir: Path, *, bundle_name: str) -> list[ArtifactEntry]:
    """Safely extract a ZIP archive with Zip-Slip and zip-bomb checks."""
    dest_dir.mkdir(parents=True, exist_ok=True)
    dest_resolved = dest_dir.resolve()
    entries: list[ArtifactEntry] = []
    total_written = 0

    with zipfile.ZipFile(io.BytesIO(zip_bytes)) as zf:
        infos = [info for info in zf.infolist() if not info.is_dir()]
        if len(infos) > _MAX_ZIP_FILES:
            raise McpClientError(f"ZIP bundle {bundle_name!r} exceeded max file count ({_MAX_ZIP_FILES}).")
        for info in infos:
            member_path = Path(info.filename)
            if member_path.is_absolute() or ".." in member_path.parts:
                raise McpClientError(f"Blocked unsafe ZIP member path: {info.filename!r}")
            target = (dest_resolved / member_path).resolve()
            if not str(target).startswith(str(dest_resolved) + "/") and target != dest_resolved:
                raise McpClientError(f"Blocked ZIP path traversal target: {info.filename!r}")
            data = zf.read(info)
            total_written += len(data)
            if total_written > _MAX_ZIP_UNCOMPRESSED_BYTES:
                raise McpClientError(f"ZIP bundle {bundle_name!r} exceeded uncompressed size limit.")
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(data)
            entries.append(
                ArtifactEntry(
                    bundle=bundle_name,
                    relative_path=info.filename,
                    local_path=str(target),
                    byte_size=len(data),
                    sha256=hashlib.sha256(data).hexdigest(),
                    extension=target.suffix.lower().lstrip("."),
                )
            )
    return entries


def export_rfx_to_qgen_json(rfx_id: UUID) -> str:
    """Serialize an active project RFx (header, lines, questionnaire) for QGenerator 'Use My Existing RFx'."""
    with get_conn(read_only=True) as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT * FROM rfx WHERE id = %s AND deleted_at IS NULL", (rfx_id,))
            rfx = cur.fetchone()
            if not rfx:
                raise KeyError(f"Active RFx {rfx_id} not found.")
            cur.execute(
                """
                SELECT line_number, item_code, description, item_kind, ply, length_mm, width_mm, height_mm,
                       thickness_mm, dimension_spec, flute_type, gsm_spec_jsonb, gsm_label,
                       print_spec, is_printed, is_die_cut, nominal_weight_kg, annual_qty, uom, notes
                FROM rfx_line_items
                WHERE rfx_id = %s AND active = TRUE AND deleted_at IS NULL
                ORDER BY line_number
                """,
                (rfx_id,),
            )
            lines = list(cur.fetchall())
            cur.execute(
                """
                SELECT q_num, category, question_text, is_mandatory, requires_attachment,
                       required_cert_type, expected_answer_type
                FROM questionnaire_questions
                WHERE rfx_id = %s AND deleted_at IS NULL
                ORDER BY q_num
                """,
                (rfx_id,),
            )
            questions = list(cur.fetchall())

    def _clean(val: Any) -> Any:
        if val is None or isinstance(val, (str, int, bool, dict, list)):
            return val
        return str(val)

    payload = {
        "rfx_code": rfx["rfx_code"],
        "rfx_number": int(rfx["rfx_number"]),
        "title": rfx["title"],
        "buyer_company": rfx["buyer_company"],
        "buyer_contact": rfx["buyer_contact"],
        "buyer_email": rfx["buyer_email"],
        "category": rfx["category"],
        "delivery_location": rfx["delivery_location"],
        "incoterm_freight_basis": rfx["incoterm_freight_basis"],
        "tax_treatment": rfx["tax_treatment"],
        "payment_terms": rfx["payment_terms"],
        "validity_days": rfx["validity_days"],
        "currency_base": rfx["currency_base"],
        "fx_rate_usd_inr": _clean(rfx["fx_rate_usd_inr"]),
        "line_items": [
            {k: _clean(v) for k, v in dict(row).items()}
            for row in lines
        ],
        "questionnaire": [
            {k: _clean(v) for k, v in dict(row).items()}
            for row in questions
        ],
    }
    return json.dumps(payload, indent=2)


class QGeneratorMcpService:
    """Reusable orchestration service for the Streamlit QGenerator MCP server."""

    def __init__(self, client: StreamableHttpMcpClient | None = None) -> None:
        self._settings = get_settings()
        self._external_client = client

    def _make_client(self) -> StreamableHttpMcpClient:
        if self._external_client is not None:
            return self._external_client
        return StreamableHttpMcpClient(
            self._settings.qgen_mcp_url,
            timeout_seconds=self._settings.qgen_mcp_timeout_seconds,
            max_retries=self._settings.qgen_mcp_max_retries,
            allow_insecure_http=self._settings.qgen_mcp_allow_insecure_http,
            max_download_bytes=self._settings.qgen_mcp_max_download_bytes,
        )

    def _interact(
        self,
        client: StreamableHttpMcpClient,
        arguments: dict[str, Any],
        *,
        tool_log: list[dict[str, Any]] | None = None,
        secret_values: tuple[str, ...] = (),
        secret_widget_keys: tuple[str, ...] = (),
        max_wait_polls: int = 12,
    ) -> dict[str, Any]:
        """Call `interact` and handle Streamlit's `wait_timed_out` and `session_busy` states."""
        cur_args = dict(arguments)
        for poll in range(max_wait_polls + 1):
            t0 = time.monotonic()
            try:
                snap = client.call_tool("interact", cur_args, secret_values=secret_values)
            except McpToolError as exc:
                if exc.code == "wait_timed_out" and exc.session_id and poll < max_wait_polls:
                    time.sleep(2.0)
                    cur_args = {"session_id": exc.session_id}
                    continue
                if exc.code == "session_busy" and cur_args.get("session_id") and poll < max_wait_polls:
                    time.sleep(1.5)
                    continue
                raise
            elapsed_ms = int((time.monotonic() - t0) * 1000)
            if not isinstance(snap, dict):
                raise McpClientError("Unexpected non-object snapshot returned by QGenerator MCP interact tool.")
            if tool_log is not None:
                safe_args = redact_sensitive(cur_args, extra_secrets=secret_values)
                if secret_widget_keys and isinstance(safe_args, dict) and isinstance(safe_args.get("widget_state"), dict):
                    ws_copy = dict(safe_args["widget_state"])
                    for sk in secret_widget_keys:
                        if sk in ws_copy:
                            ws_copy[sk] = "[REDACTED]"
                    safe_args["widget_state"] = ws_copy
                tool_log.append({
                    "tool": "interact",
                    "args": safe_args,
                    "status": snap.get("status"),
                    "latency_ms": elapsed_ms,
                })
            return snap
        raise McpClientError("QGenerator MCP interact exceeded wait_timed_out polling budget.")

    def discover_tools(self) -> tuple[McpServerInfo, list[McpToolDefinition]]:
        """Initialize and return server metadata plus discovered MCP tools."""
        client = self._make_client()
        try:
            info = client.initialize()
            tools = client.list_tools()
            return info, tools
        finally:
            if self._external_client is None:
                client.close()

    def health_check(self) -> QGenHealthStatus:
        """Independently check MCP connectivity, tool list, and Streamlit-side OpenAI auth status."""
        checked_at = datetime.now(timezone.utc).isoformat()
        client = self._make_client()
        try:
            info = client.initialize()
            tools = client.list_tools()
            snap = self._interact(client, {})
            # Jump to step 2 to inspect whether remote Streamlit already has an AI key configured
            step2 = self._interact(client, {"session_id": snap["session_id"], "trigger": {"key": "jump_step_2"}})
            use_ai_node = find_node_by_key_or_label(step2, key="cfg_use_ai")
            remote_key_present = bool(
                use_ai_node is not None and not (use_ai_node.get("props") or {}).get("disabled", True)
            )
            fwd_enabled = bool(self._settings.qgen_mcp_use_project_openai_key)
            if remote_key_present:
                auth_mode = "remote_secret_configured"
            elif fwd_enabled:
                auth_mode = "project_key_forwarding_enabled"
            else:
                auth_mode = "deterministic_only"
            return QGenHealthStatus(
                reachable=True,
                server_url=self._settings.qgen_mcp_url,
                server_info=info,
                tools=[t.name for t in tools],
                streamlit_ai_key_configured_remotely=remote_key_present,
                project_key_forwarding_enabled=fwd_enabled,
                auth_mode=auth_mode,
                checked_at=checked_at,
            )
        except Exception as exc:
            safe_err = str(redact_sensitive(str(exc), extra_secrets=(self._settings.openai_api_key.get_secret_value(),)))
            return QGenHealthStatus(
                reachable=False,
                server_url=self._settings.qgen_mcp_url,
                project_key_forwarding_enabled=bool(self._settings.qgen_mcp_use_project_openai_key),
                auth_mode="unavailable",
                error=safe_err,
                checked_at=checked_at,
            )
        finally:
            if self._external_client is None:
                client.close()

    def generate_vendor_package(self, req: QGenGenerateRequest) -> QGenGenerateResult:
        """Drive QGenerator Steps 1→4 via MCP and store retrieved bundles in an isolated run folder."""
        run_id = _sanitize_run_id(req.test_run_id)
        out_dir = E2E_RUNS_ROOT / run_id / "qgen_package"
        out_dir.mkdir(parents=True, exist_ok=True)
        tool_log: list[dict[str, Any]] = []
        warnings: list[str] = []

        existing_text = req.existing_rfx_text
        if not existing_text and req.rfx_id is not None:
            existing_text = export_rfx_to_qgen_json(req.rfx_id)

        project_key = self._settings.openai_api_key.get_secret_value()
        secret_tuple = (project_key,) if project_key else ()
        can_forward_key = bool(req.use_ai_if_available and self._settings.qgen_mcp_use_project_openai_key and project_key)
        ai_enabled = False
        auth_mode = "deterministic_only"

        client = self._make_client()
        try:
            client.initialize()
            snap = self._interact(client, {}, tool_log=tool_log, secret_values=secret_tuple)
            sid = str(snap["session_id"])

            # Optional sidebar OpenAI key injection (ONLY when explicitly authorized by server flag)
            if can_forward_key:
                key_widget = find_action_key(snap, label_contains="openai api key", kind="value")
                if key_widget:
                    snap = self._interact(
                        client,
                        {"session_id": sid, "widget_state": {key_widget: project_key}},
                        tool_log=tool_log,
                        secret_values=secret_tuple,
                        secret_widget_keys=(key_widget,),
                    )
                    auth_mode = "project_key_forwarded_ephemeral"
                else:
                    warnings.append("Sidebar OpenAI API Key widget not found; continuing in deterministic mode.")
            elif req.use_ai_if_available and not self._settings.qgen_mcp_use_project_openai_key:
                warnings.append(
                    "Project OpenAI key forwarding is disabled (QGEN_MCP_USE_PROJECT_OPENAI_KEY=false); "
                    "using QGenerator deterministic mode while project-side OpenAI handles orchestration."
                )

            # Set USD -> INR rate in sidebar if widget exists
            fx_key = find_action_key(snap, label_contains="usd", kind="value")
            if fx_key:
                snap = self._interact(
                    client,
                    {"session_id": sid, "widget_state": {fx_key: float(req.usd_to_inr_rate)}},
                    tool_log=tool_log,
                    secret_values=secret_tuple,
                )

            # Step 1: RFx Setup
            step1_state: dict[str, Any] = {}
            office_node = find_node_by_key_or_label(snap, key="cfg_office_code")
            if office_node:
                opts = (office_node.get("props") or {}).get("options") or []
                match_opt = next((o for o in opts if req.office_label_contains.lower() in str(o).lower()), None)
                if match_opt:
                    step1_state["cfg_office_code"] = match_opt
            if req.category:
                cat_node = find_node_by_key_or_label(snap, key="cfg_category")
                if cat_node and req.category in ((cat_node.get("props") or {}).get("options") or []):
                    step1_state["cfg_category"] = req.category
            if req.seed > 0:
                step1_state["cfg_seed"] = req.seed

            if existing_text:
                snap = self._interact(
                    client,
                    {"session_id": sid, "widget_state": {**step1_state, "cfg_mode_radio": "Use My Existing RFx (Optional)"}},
                    tool_log=tool_log,
                    secret_values=secret_tuple,
                )
                snap = self._interact(
                    client,
                    {"session_id": sid, "widget_state": {"cfg_existing_rfx_text": existing_text}},
                    tool_log=tool_log,
                    secret_values=secret_tuple,
                )
            else:
                step1_state["cfg_mode_radio"] = "Generate Brand-New RFx"
                step1_state["cfg_sku_count"] = str(req.sku_count)
                if req.feedback_prompt:
                    step1_state["cfg_feedback"] = req.feedback_prompt
                snap = self._interact(
                    client,
                    {"session_id": sid, "widget_state": step1_state},
                    tool_log=tool_log,
                    secret_values=secret_tuple,
                )

            # Step 2: Vendors & Mix
            snap = self._interact(
                client,
                {"session_id": sid, "trigger": {"key": "jump_step_2"}},
                tool_log=tool_log,
                secret_values=secret_tuple,
            )
            step2_state: dict[str, Any] = {
                "cfg_num_vendors": int(req.num_vendors),
                "cfg_vendor_src_radio": req.vendor_source,
                "cfg_edge_profile": req.edge_profile,
                "cfg_packet_mix_mode": req.packet_mix_mode,
                "cfg_image_quality": req.image_quality,
                "cfg_include_adv": bool(req.include_adversarial),
                "cfg_include_gt": bool(req.include_answer_key),
            }
            snap = self._interact(
                client,
                {"session_id": sid, "widget_state": step2_state},
                tool_log=tool_log,
                secret_values=secret_tuple,
            )
            if req.packet_mix_mode == "Specify Output Types" and req.selected_packets:
                ms_node = find_node_by_key_or_label(snap, key="cfg_selected_packets")
                if ms_node:
                    allowed = set((ms_node.get("props") or {}).get("options") or [])
                    valid_pkts = [p for p in req.selected_packets if p in allowed]
                    if valid_pkts:
                        snap = self._interact(
                            client,
                            {"session_id": sid, "widget_state": {"cfg_selected_packets": valid_pkts}},
                            tool_log=tool_log,
                            secret_values=secret_tuple,
                        )
            use_ai_node = find_node_by_key_or_label(snap, key="cfg_use_ai")
            if use_ai_node and not (use_ai_node.get("props") or {}).get("disabled", True) and req.use_ai_if_available:
                snap = self._interact(
                    client,
                    {"session_id": sid, "widget_state": {"cfg_use_ai": True}},
                    tool_log=tool_log,
                    secret_values=secret_tuple,
                )
                ai_enabled = True
                if auth_mode == "deterministic_only":
                    auth_mode = "remote_secret_configured"

            # Step 3: Run generation
            snap = self._interact(
                client,
                {"session_id": sid, "trigger": {"key": "jump_step_3"}},
                tool_log=tool_log,
                secret_values=secret_tuple,
            )
            snap = self._interact(
                client,
                {"session_id": sid, "trigger": {"key": "btn_run_gen"}},
                tool_log=tool_log,
                secret_values=secret_tuple,
                max_wait_polls=20,
            )
            if snap.get("status") == "error":
                warnings.append("QGenerator Step 3 reported status='error' after generation; inspect server snapshot.")

            # Step 4: Download ZIP bundles
            snap4 = self._interact(
                client,
                {"session_id": sid, "trigger": {"key": "jump_step_4"}},
                tool_log=tool_log,
                secret_values=secret_tuple,
            )
            dl_buttons = find_download_buttons(snap4)
            if not dl_buttons:
                raise McpClientError("QGenerator Step 4 returned no downloadable ZIP bundles.")

            bundles: dict[str, dict[str, Any]] = {}
            all_artifacts: list[ArtifactEntry] = []

            for btn in dl_buttons:
                fname = str(btn["file_name"])
                low = fname.lower()
                if not low.endswith(".zip"):
                    continue
                if ("ground" in low and "truth" in low) and not req.download_answer_key_zip:
                    continue
                if "complete" in low and not req.download_complete_zip:
                    continue
                bundle_key = Path(fname).stem
                zip_bytes, content_type = client.download_bytes(str(btn["url"]))
                raw_zip_path = out_dir / fname
                raw_zip_path.write_bytes(zip_bytes)
                extracted_dir = out_dir / bundle_key
                entries = safe_extract_zip(zip_bytes, extracted_dir, bundle_name=bundle_key)
                bundles[bundle_key] = {
                    "file_name": fname,
                    "content_type": content_type,
                    "byte_size": len(zip_bytes),
                    "sha256": hashlib.sha256(zip_bytes).hexdigest(),
                    "file_count": len(entries),
                    "local_zip_path": str(raw_zip_path),
                    "extracted_dir": str(extracted_dir),
                }
                all_artifacts.extend(entries)

            manifest_path = out_dir / "manifest.json"
            result = QGenGenerateResult(
                test_run_id=run_id,
                session_id=sid,
                output_dir=str(out_dir),
                ai_enabled=ai_enabled,
                auth_mode=auth_mode,
                tool_calls_log=tool_log,
                bundles_downloaded=bundles,
                artifacts=all_artifacts,
                warnings=warnings,
                manifest_path=str(manifest_path),
                generated_at=datetime.now(timezone.utc).isoformat(),
            )
            manifest_path.write_text(result.model_dump_json(indent=2), encoding="utf-8")
            return result
        finally:
            if self._external_client is None:
                client.close()
