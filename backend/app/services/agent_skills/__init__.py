"""Central registry of modular, readable RFx Command Agent skills (zero agent framework)."""

from __future__ import annotations

from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, Field

from backend.app.services.agent_skills.award_and_sharing_skill import (
    execute_award_or_share_action,
    read_vendor_memory_and_award,
)
from backend.app.services.agent_skills.commercial_controls_skill import (
    execute_commercial_action,
    read_tco_and_flips,
)
from backend.app.services.agent_skills.comms_revisions_skill import (
    execute_comms_action,
    list_pending_vendors_for_agent,
    read_revisions_and_emails,
)
from backend.app.services.agent_skills.setup_skill import execute_setup_action


class InteractivePromptOption(BaseModel):
    label: str
    value: str
    hint: str = ""
    recommended: bool = False


class InteractivePrompt(BaseModel):
    """Structured question card ALWAYS enforcing a custom input field."""

    id: str
    question: str
    why_it_matters: str = ""
    input_mode: Literal["single_choice", "multi_choice", "number", "text", "vendor_select", "file_upload"] = "single_choice"
    options: list[InteractivePromptOption] = Field(default_factory=list)
    allow_custom: Literal[True] = True
    custom_placeholder: str = "Or type a custom answer…"
    submit_label: str = "Submit"


SETUP_ACTION_KINDS = {
    "update_rfx_header",
    "update_rfx_line",
    "create_or_import_rfx_lines",
    "manage_questionnaire",
    "approve_rfx_setup",
    "lock_questionnaire_and_invite",
    "invite_org_vendors",
}
COMMS_ACTION_KINDS = {
    "ingest_vendor_text_reply",
    "reingest_document",
    "decide_revision",
    "decide_pending_vendor",
    "draft_or_send_stub_email",
}
COMMERCIAL_ACTION_KINDS = {
    "resolve_issue",
    "draft_clarification",
    "update_currency_fx",
    "update_tco_config",
    "update_vendor_logistics",
    "manage_relative_rules",
    "recalculate_and_sync",
}
AWARD_SHARE_ACTION_KINDS = {
    "update_scorecard_config",
    "finalize_award",
    "save_stub_email_share",
    "create_vendor_feedback_note",
}

ALL_ACTION_KINDS = (
    SETUP_ACTION_KINDS
    | COMMS_ACTION_KINDS
    | COMMERCIAL_ACTION_KINDS
    | AWARD_SHARE_ACTION_KINDS
)

SKILL_TOOL_SPECS: list[dict[str, Any]] = [
    {
        "type": "function",
        "function": {
            "name": "get_tco_and_flip_thresholds",
            "description": "Read TCO breakdown (tolls, credit, lead time), ranking-stability flip thresholds, recent decisions, and relative commercial rules.",
            "parameters": {"type": "object", "properties": {}, "required": []},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_pending_vendors",
            "description": "List unlisted/new vendor submissions awaiting cross-check and buyer approval.",
            "parameters": {"type": "object", "properties": {}, "required": []},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_vendor_memory_and_award",
            "description": "Read org-wide vendor feedback notes, historical rankings, and current finalized award state.",
            "parameters": {"type": "object", "properties": {}, "required": []},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_checklist",
            "description": "Fetch the live deterministic Pending Actions Checklist for this RFx.",
            "parameters": {"type": "object", "properties": {}, "required": []},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "summarize_review_queue",
            "description": "Deterministically group high-volume open issues, pending revisions, and new-vendor approvals by type/vendor/INR impact with direct workspace links.",
            "parameters": {"type": "object", "properties": {}, "required": []},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_template_download_link",
            "description": "Return the downloadable 4-tab standard org Excel quote template URL and share export options for this RFx.",
            "parameters": {"type": "object", "properties": {}, "required": []},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "recalculate_and_sync_now",
            "description": "Immediately run deterministic recalculation, TCO recompute, and issue sync (safe non-destructive recompute).",
            "parameters": {"type": "object", "properties": {}, "required": []},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "ask_user_interactive",
            "description": "Render an interactive question card in the chat whenever buyer input is needed (always includes a custom text box automatically).",
            "parameters": {
                "type": "object",
                "properties": {
                    "question": {"type": "string"},
                    "why_it_matters": {"type": "string"},
                    "input_mode": {
                        "type": "string",
                        "enum": ["single_choice", "multi_choice", "number", "text", "vendor_select", "file_upload"],
                    },
                    "options": {
                        "type": "array",
                        "items": {
                            "type": "object",
                            "properties": {
                                "label": {"type": "string"},
                                "value": {"type": "string"},
                                "hint": {"type": "string"},
                                "recommended": {"type": "boolean"},
                            },
                            "required": ["label", "value"],
                        },
                    },
                    "custom_placeholder": {"type": "string"},
                },
                "required": ["question", "input_mode"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "navigate_stage",
            "description": "Switch the left workspace view to a stage when helpful (setup | questionnaire | suppliers | resolve | compare | award).",
            "parameters": {
                "type": "object",
                "properties": {
                    "stage": {"type": "string", "enum": ["setup", "questionnaire", "suppliers", "resolve", "compare", "award"]},
                },
                "required": ["stage"],
            },
        },
    },
]


def dispatch_skill_read(name: str, args: dict[str, Any], rfx_id: UUID) -> dict[str, Any] | None:
    """Execute read-only/safe skill helpers; returns None if tool belongs to analyst core."""
    if name == "get_tco_and_flip_thresholds":
        return read_tco_and_flips(rfx_id)
    if name == "get_pending_vendors":
        return list_pending_vendors_for_agent(rfx_id)
    if name == "get_vendor_memory_and_award":
        return read_vendor_memory_and_award(rfx_id)
    if name == "get_checklist":
        from backend.app.services.agent_activity_service import build_rfx_pending_checklist
        return build_rfx_pending_checklist(rfx_id)
    if name == "summarize_review_queue":
        from backend.app.services.agent_activity_service import build_rfx_review_summary
        return build_rfx_review_summary(rfx_id)
    if name == "get_template_download_link":
        return {
            "template_xlsx_url": f"/api/rfx/{rfx_id}/template.xlsx",
            "share_export_endpoint": f"/api/rfx/{rfx_id}/share/export",
            "formats": ["docx", "pdf", "xlsx", "png", "jpeg", "zip"],
        }
    if name == "recalculate_and_sync_now":
        return execute_commercial_action(rfx_id, "recalculate_and_sync", {})
    if name == "list_revisions_and_emails":
        return read_revisions_and_emails(rfx_id, str(args.get("vendor_code") or ""))
    return None


def execute_skill_action(
    *,
    rfx_id: UUID,
    action_kind: str,
    target_id: UUID | None = None,
    action: str | None = None,
    rationale: str = "",
    payload: dict[str, Any] | None = None,
    actor: str = "buyer",
) -> dict[str, Any]:
    """Dispatch any buyer-confirmed action across modular RFx domain skills."""
    data = dict(payload or {})
    if action_kind in SETUP_ACTION_KINDS:
        return {"action_kind": action_kind, "result": execute_setup_action(rfx_id, action_kind, data, actor=actor)}
    if action_kind in COMMS_ACTION_KINDS:
        return {"action_kind": action_kind, "result": execute_comms_action(rfx_id, action_kind, data, target_id=target_id, action=action, rationale=rationale, actor=actor)}
    if action_kind in COMMERCIAL_ACTION_KINDS:
        return {"action_kind": action_kind, "result": execute_commercial_action(rfx_id, action_kind, data, target_id=target_id, action=action, rationale=rationale, actor=actor)}
    if action_kind in AWARD_SHARE_ACTION_KINDS:
        return {"action_kind": action_kind, "result": execute_award_or_share_action(rfx_id, action_kind, data, rationale=rationale, actor=actor)}
    raise ValueError(f"Unsupported action_kind {action_kind!r}. Allowed: {sorted(ALL_ACTION_KINDS)}")
