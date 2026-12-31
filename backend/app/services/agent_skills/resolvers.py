"""Deterministic natural-reference resolvers for RFx agent skills (never guess on ambiguity)."""

from __future__ import annotations

from typing import Any
from uuid import UUID

from backend.app.db.connection import get_conn


def _maybe_uuid(raw: str | None) -> UUID | None:
    if not raw:
        return None
    try:
        return UUID(str(raw).strip())
    except ValueError:
        return None


def resolve_vendor_id(rfx_id: UUID | None, ref: str, *, org_wide: bool = False) -> UUID:
    """Resolve a vendor UUID, vendor_code, or unique name substring cleanly."""
    u = _maybe_uuid(ref)
    if u:
        return u
    token = (ref or "").strip()
    if not token:
        raise ValueError("Vendor reference is required.")
    low = token.lower()
    with get_conn(read_only=True) as conn:
        with conn.cursor() as cur:
            if org_wide or rfx_id is None:
                cur.execute(
                    "SELECT id, vendor_code, name FROM vendors WHERE deleted_at IS NULL ORDER BY vendor_code",
                )
            else:
                cur.execute(
                    """
                    SELECT v.id, v.vendor_code, v.name
                    FROM rfx_vendors rv JOIN vendors v ON v.id = rv.vendor_id AND v.deleted_at IS NULL
                    WHERE rv.rfx_id = %s AND rv.deleted_at IS NULL
                    ORDER BY v.vendor_code
                    """,
                    (rfx_id,),
                )
            rows = list(cur.fetchall())
    exact = [r for r in rows if r["vendor_code"].lower() == low or r["name"].lower() == low]
    if len(exact) == 1:
        return exact[0]["id"]
    partial = [r for r in rows if low in r["name"].lower() or f"vendor {r['vendor_code'].lower()}" == low]
    if len(partial) == 1:
        return partial[0]["id"]
    if len(partial) > 1:
        opts = ", ".join(f"{r['vendor_code']} ({r['name']})" for r in partial[:6])
        raise ValueError(f"Ambiguous vendor reference {ref!r}. Matches: {opts}")
    raise ValueError(f"Vendor {ref!r} not found.")


def resolve_line_id(rfx_id: UUID, ref: str | int) -> UUID:
    """Resolve an RFx line UUID, line_number, or item_code cleanly."""
    if isinstance(ref, str):
        u = _maybe_uuid(ref)
        if u:
            return u
    token = str(ref).strip().lstrip("#")
    if token.lower().startswith("line "):
        token = token[5:].strip().lstrip("#")
    with get_conn(read_only=True) as conn:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT id, line_number, item_code, description FROM rfx_line_items WHERE rfx_id = %s AND deleted_at IS NULL",
                (rfx_id,),
            )
            rows = list(cur.fetchall())
    if token.isdigit():
        ln = int(token)
        hits = [r for r in rows if int(r["line_number"]) == ln]
        if len(hits) == 1:
            return hits[0]["id"]
    low = token.lower()
    hits = [r for r in rows if (r.get("item_code") or "").lower() == low]
    if len(hits) == 1:
        return hits[0]["id"]
    raise ValueError(f"RFx line {ref!r} not found.")


def resolve_question_id(rfx_id: UUID, ref: str | int) -> UUID:
    """Resolve a questionnaire question UUID or q_num (e.g. 'Q3', 3)."""
    if isinstance(ref, str):
        u = _maybe_uuid(ref)
        if u:
            return u
    token = str(ref).strip().upper().lstrip("Q")
    if not token.isdigit():
        raise ValueError(f"Invalid question reference {ref!r}. Provide UUID or Q number.")
    q_num = int(token)
    with get_conn(read_only=True) as conn:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT id FROM questionnaire_questions WHERE rfx_id = %s AND q_num = %s AND deleted_at IS NULL LIMIT 1",
                (rfx_id, q_num),
            )
            row = cur.fetchone()
    if not row:
        raise ValueError(f"Question Q{q_num} not found on this RFx.")
    return row["id"]


def resolve_office_id(ref: str) -> UUID:
    """Resolve a delivery office UUID, office_code, or city/name substring."""
    u = _maybe_uuid(ref)
    if u:
        return u
    low = (ref or "").strip().lower()
    with get_conn(read_only=True) as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT id, office_code, office_name, city FROM org_offices WHERE deleted_at IS NULL")
            rows = list(cur.fetchall())
    exact = [r for r in rows if (r.get("office_code") or "").lower() == low or (r.get("city") or "").lower() == low or (r.get("office_name") or "").lower() == low]
    if len(exact) == 1:
        return exact[0]["id"]
    partial = [r for r in rows if low in (r.get("office_name") or "").lower() or low in (r.get("city") or "").lower()]
    if len(partial) == 1:
        return partial[0]["id"]
    if len(partial) > 1:
        raise ValueError(f"Ambiguous office {ref!r}: " + ", ".join(r["office_name"] for r in partial[:5]))
    raise ValueError(f"Delivery office {ref!r} not found.")


def get_compact_rfx_context(rfx_id: UUID) -> dict[str, Any]:
    """Return compact live RFx snapshot injected into the agent system prompt."""
    with get_conn(read_only=True) as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT rfx_number, title, status, approved_at, questionnaire_locked_at, awarded_at,
                       delivery_location, fx_rate_usd_inr, fx_rate_eur_inr
                FROM rfx WHERE id = %s AND deleted_at IS NULL
                """,
                (rfx_id,),
            )
            rfx = cur.fetchone()
            if not rfx:
                return {}
            cur.execute("SELECT COUNT(*) AS cnt FROM rfx_line_items WHERE rfx_id = %s AND active = TRUE AND deleted_at IS NULL", (rfx_id,))
            lines = int(cur.fetchone()["cnt"])
            cur.execute("SELECT COUNT(*) AS cnt FROM questionnaire_questions WHERE rfx_id = %s AND deleted_at IS NULL", (rfx_id,))
            qs = int(cur.fetchone()["cnt"])
            cur.execute(
                "SELECT v.vendor_code, v.name, rv.response_status, rv.qualification_status FROM rfx_vendors rv JOIN vendors v ON v.id = rv.vendor_id WHERE rv.rfx_id = %s AND rv.deleted_at IS NULL ORDER BY v.vendor_code",
                (rfx_id,),
            )
            vendors = [dict(r) for r in cur.fetchall()]
            cur.execute("SELECT COUNT(*) AS cnt FROM issues WHERE rfx_id = %s AND status = 'open' AND deleted_at IS NULL", (rfx_id,))
            open_issues = int(cur.fetchone()["cnt"])
            cur.execute("SELECT COUNT(*) AS cnt FROM quotation_revisions WHERE rfx_id = %s AND status IN ('pending_review', 'clarification_requested') AND deleted_at IS NULL", (rfx_id,))
            pending_revs = int(cur.fetchone()["cnt"])
            cur.execute("SELECT COUNT(*) AS cnt FROM pending_vendor_approvals WHERE rfx_id = %s AND status = 'pending' AND deleted_at IS NULL", (rfx_id,))
            pending_vs = int(cur.fetchone()["cnt"])
    return {
        "display_ref": f"RFx #{int(rfx['rfx_number'])}",
        "title": rfx["title"],
        "status": rfx["status"],
        "setup_approved": rfx["approved_at"] is not None or rfx["status"] in ("approved", "awarded", "closed"),
        "questionnaire_locked": rfx["questionnaire_locked_at"] is not None,
        "awarded": rfx["awarded_at"] is not None or rfx["status"] == "awarded",
        "delivery_location": rfx["delivery_location"],
        "fx_usd_inr": str(rfx["fx_rate_usd_inr"]),
        "fx_eur_inr": str(rfx["fx_rate_eur_inr"]),
        "line_count": lines,
        "question_count": qs,
        "open_issues": open_issues,
        "pending_revisions": pending_revs,
        "pending_vendor_approvals": pending_vs,
        "vendors": vendors,
    }
