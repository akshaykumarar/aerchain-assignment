"""Organization profile & delivery offices management (single-org, multi-plant).

Allows buyers to configure their company legal name and delivery offices (e.g. Bangalore,
Mysore, Mumbai, Chennai) ONCE so creating an RFx only requires picking the delivery office —
auto-populating buyer_company, delivery_location, buyer_state, and buyer_country for accurate
same-state / interstate / international toll & duty calculations.
"""

from __future__ import annotations

import json
import re
from decimal import Decimal
from typing import Any
from uuid import UUID

from backend.app.db.connection import get_conn


class OfficeInUseError(ValueError):
    """Raised when attempting to archive a delivery office still referenced by active RFx events."""


def _ser(val: Any) -> Any:
    if isinstance(val, Decimal):
        return str(val.normalize()) if val != 0 else "0"
    if isinstance(val, UUID):
        return str(val)
    if hasattr(val, "isoformat"):
        return val.isoformat()
    return val


def _ser_row(row: dict[str, Any]) -> dict[str, Any]:
    return {k: _ser(v) for k, v in row.items()}


def _office_code(raw: str, city: str) -> str:
    base = re.sub(r"[^A-Za-z0-9]+", "-", (raw or city or "OFF").strip().upper()).strip("-")
    return base[:16] or "OFF"


def get_org_profile_and_offices() -> dict[str, Any]:
    """Return singleton org profile and all active delivery offices."""
    with get_conn(read_only=True) as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT * FROM org_profile ORDER BY updated_at ASC LIMIT 1")
            prof = cur.fetchone()
            cur.execute(
                """
                SELECT o.*,
                       (SELECT COUNT(*) FROM rfx r WHERE r.delivery_office_id = o.id AND r.deleted_at IS NULL) AS active_rfx_count
                FROM org_offices o
                WHERE o.deleted_at IS NULL AND o.is_active = TRUE
                ORDER BY o.is_default DESC, o.city ASC, o.office_name ASC
                """
            )
            offices = [_ser_row(dict(r)) for r in cur.fetchall()]
    return {
        "profile": _ser_row(dict(prof)) if prof else None,
        "offices": offices,
    }


def list_org_offices() -> list[dict[str, Any]]:
    return get_org_profile_and_offices()["offices"]


def get_office_with_org(office_id: UUID) -> dict[str, Any]:
    """Fetch one active delivery office joined with org_profile legal name."""
    with get_conn(read_only=True) as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT o.*, op.legal_name AS org_legal_name, op.default_payment_terms, op.default_tax_treatment,
                       op.default_cost_of_capital_pct, op.default_credit_benchmark_days
                FROM org_offices o
                JOIN org_profile op ON op.id = o.org_profile_id
                WHERE o.id = %s AND o.deleted_at IS NULL AND o.is_active = TRUE
                """,
                (office_id,),
            )
            row = cur.fetchone()
            if not row:
                raise KeyError("Delivery office not found.")
            return _ser_row(dict(row))


def update_org_profile(patch: dict[str, Any], actor: str = "buyer") -> dict[str, Any]:
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT * FROM org_profile ORDER BY updated_at ASC LIMIT 1")
            prof = cur.fetchone()
            if not prof:
                raise KeyError("Org profile not initialized.")
            updates: dict[str, Any] = {}
            for sk in ("legal_name", "short_name", "default_currency", "default_payment_terms", "default_tax_treatment"):
                if sk in patch and patch[sk] is not None and str(patch[sk]).strip() != "":
                    sv = str(patch[sk]).strip()
                    updates[sk] = sv.upper() if sk == "default_currency" else sv
            if "default_cost_of_capital_pct" in patch and patch["default_cost_of_capital_pct"] is not None:
                val = Decimal(str(patch["default_cost_of_capital_pct"]))
                if val < 0 or val > 100:
                    raise ValueError("default_cost_of_capital_pct must be between 0 and 100.")
                updates["default_cost_of_capital_pct"] = val
            for fx_key in ("default_fx_usd_inr", "default_fx_eur_inr"):
                if fx_key in patch and patch[fx_key] is not None:
                    fval = Decimal(str(patch[fx_key]))
                    if fval <= 0:
                        raise ValueError(f"{fx_key} must be greater than 0.")
                    updates[fx_key] = fval
            if "default_credit_benchmark_days" in patch and patch["default_credit_benchmark_days"] is not None:
                iv = int(patch["default_credit_benchmark_days"])
                if iv < 0 or iv > 365:
                    raise ValueError("default_credit_benchmark_days must be between 0 and 365.")
                updates["default_credit_benchmark_days"] = iv
            if not updates:
                return _ser_row(dict(prof))
            set_sql = ", ".join(f"{k} = %s" for k in updates)
            cur.execute(
                f"UPDATE org_profile SET {set_sql}, updated_at = NOW() WHERE id = %s RETURNING *",
                [*updates.values(), prof["id"]],
            )
            updated = dict(cur.fetchone())
            cur.execute(
                """
                INSERT INTO audit_events (entity_type, entity_id, event_type, actor, reason, metadata_jsonb)
                VALUES ('org_profile', %s, 'org_profile_updated', %s, 'Updated organization profile', %s::jsonb)
                """,
                (updated["id"], actor, json.dumps({k: str(v) for k, v in updates.items()})),
            )
            return _ser_row(updated)


def create_org_office(payload: dict[str, Any], actor: str = "buyer") -> dict[str, Any]:
    office_name = str(payload.get("office_name") or "").strip()
    city = str(payload.get("city") or "").strip()
    state = str(payload.get("state") or "").strip()
    if not office_name or not city or not state:
        raise ValueError("office_name, city, and state are required.")
    country = str(payload.get("country") or "IN").strip().upper() or "IN"
    code = _office_code(str(payload.get("office_code") or ""), f"{city[:3]}-{office_name[:3]}")
    is_default = bool(payload.get("is_default", False))

    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT id FROM org_profile ORDER BY updated_at ASC LIMIT 1")
            prof = cur.fetchone()
            if not prof:
                raise KeyError("Org profile not initialized.")
            if is_default:
                cur.execute("UPDATE org_offices SET is_default = FALSE WHERE deleted_at IS NULL")
            cur.execute(
                """
                INSERT INTO org_offices (
                    org_profile_id, office_code, office_name, address_line,
                    city, state, country, postal_code, gstin, is_default, is_active
                )
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, TRUE)
                RETURNING *
                """,
                (
                    prof["id"], code, office_name,
                    str(payload.get("address_line") or "").strip(),
                    city, state, country,
                    str(payload.get("postal_code") or "").strip(),
                    str(payload.get("gstin") or "").strip().upper(),
                    is_default,
                ),
            )
            row = dict(cur.fetchone())
            cur.execute(
                """
                INSERT INTO audit_events (entity_type, entity_id, event_type, actor, reason, metadata_jsonb)
                VALUES ('org_office', %s, 'org_office_saved', %s, 'Delivery office created', %s::jsonb)
                """,
                (row["id"], actor, json.dumps({"office_code": row["office_code"], "city": city, "state": state})),
            )
            return _ser_row(row)


def update_org_office(office_id: UUID, patch: dict[str, Any], actor: str = "buyer") -> dict[str, Any]:
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT * FROM org_offices WHERE id = %s AND deleted_at IS NULL", (office_id,))
            existing = cur.fetchone()
            if not existing:
                raise KeyError("Delivery office not found.")
            updates: dict[str, Any] = {}
            for sk in ("office_name", "address_line", "city", "state", "country", "postal_code", "gstin"):
                if sk in patch and patch[sk] is not None:
                    sv = str(patch[sk]).strip()
                    updates[sk] = sv.upper() if sk in ("country", "gstin") else sv
            if patch.get("is_default") is True:
                cur.execute("UPDATE org_offices SET is_default = FALSE WHERE deleted_at IS NULL")
                updates["is_default"] = True
            elif patch.get("is_default") is False:
                updates["is_default"] = False
            if not updates:
                return _ser_row(dict(existing))
            set_sql = ", ".join(f"{k} = %s" for k in updates)
            cur.execute(
                f"UPDATE org_offices SET {set_sql}, updated_at = NOW() WHERE id = %s RETURNING *",
                [*updates.values(), office_id],
            )
            row = dict(cur.fetchone())
            cur.execute(
                """
                INSERT INTO audit_events (entity_type, entity_id, event_type, actor, reason, metadata_jsonb)
                VALUES ('org_office', %s, 'org_office_saved', %s, 'Delivery office updated', %s::jsonb)
                """,
                (row["id"], actor, json.dumps({"fields": list(updates.keys()), "office_code": row["office_code"]})),
            )
            return _ser_row(row)


def archive_org_office(office_id: UUID, actor: str = "buyer") -> dict[str, Any]:
    """Soft-archive a delivery office only if no active RFx delivers to it."""
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT * FROM org_offices WHERE id = %s AND deleted_at IS NULL", (office_id,))
            existing = cur.fetchone()
            if not existing:
                raise KeyError("Delivery office not found.")
            cur.execute(
                "SELECT COUNT(*) AS cnt FROM rfx WHERE delivery_office_id = %s AND deleted_at IS NULL",
                (office_id,),
            )
            cnt = int(cur.fetchone()["cnt"])
            if cnt > 0:
                raise OfficeInUseError(
                    f"Cannot archive {existing['office_name']} — {cnt} active RFx event(s) deliver to this office."
                )
            cur.execute(
                "UPDATE org_offices SET deleted_at = NOW(), is_active = FALSE, is_default = FALSE, updated_at = NOW() WHERE id = %s",
                (office_id,),
            )
            cur.execute(
                """
                INSERT INTO audit_events (entity_type, entity_id, event_type, actor, reason, metadata_jsonb)
                VALUES ('org_office', %s, 'entity_soft_deleted', %s, 'Delivery office archived', %s::jsonb)
                """,
                (office_id, actor, json.dumps({"office_code": existing["office_code"], "office_name": existing["office_name"]})),
            )
            return {"archived": True, "id": str(office_id)}
