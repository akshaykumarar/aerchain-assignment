"""RFx lifecycle management: dual ID creation, idempotency, soft delete, and restore.

- Internal PK/FKs always use UUID.
- User-facing sequential RFx ID (`rfx_number`) is owned by PostgreSQL sequence `rfx_number_seq`
  starting at 1343 (concurrency-safe, gaps permitted, never reused).
- All deletions are soft deletes (`deleted_at` + `deleted_batch_id`). Physical DELETE is prohibited.
- Immutable tables (`decisions`, `document_blobs`, `model_execution_runs`, `audit_events`) are never
  updated or deleted; visibility flows strictly through active parent `rfx.deleted_at IS NULL`.
"""

from __future__ import annotations

import hmac
import json
from datetime import datetime, timezone
from decimal import Decimal
from typing import Any
from uuid import UUID, uuid4

from backend.app.config import get_settings
from backend.app.db.connection import get_conn

# Tables directly scoped by rfx_id (excludes shared `vendors` and immutable tables).
DIRECT_RFX_CHILD_TABLES: tuple[str, ...] = (
    "rfx_versions",
    "rfx_line_items",
    "rfx_vendors",
    "emails",
    "documents",
    "historical_prices",
    "extracted_values",
    "extracted_header_terms",
    "questionnaire_questions",
    "questionnaire_responses",
    "recalc_runs",
    "normalized_values",
    "issues",
    "buyer_overrides",
    "award_scenarios",
    "analyst_sessions",
    "sudo_execution_logs",
    "quotation_revisions",
    "relative_price_rules",
    "pending_vendor_approvals",
)

# Indirect child tables scoped through parent FK belonging to an RFx.
INDIRECT_CHILD_DELETE_SQL: tuple[tuple[str, str], ...] = (
    (
        "evidence",
        """
        UPDATE evidence SET deleted_at = %s, deleted_batch_id = %s
        WHERE deleted_at IS NULL AND document_version_id IN (
            SELECT dv.id FROM document_versions dv
            JOIN documents d ON d.id = dv.document_id
            WHERE d.rfx_id = %s
        )
        """,
    ),
    (
        "document_versions",
        """
        UPDATE document_versions SET deleted_at = %s, deleted_batch_id = %s
        WHERE deleted_at IS NULL AND document_id IN (
            SELECT id FROM documents WHERE rfx_id = %s
        )
        """,
    ),
    (
        "conversion_records",
        """
        UPDATE conversion_records SET deleted_at = %s, deleted_batch_id = %s
        WHERE deleted_at IS NULL AND normalized_value_id IN (
            SELECT id FROM normalized_values WHERE rfx_id = %s
        )
        """,
    ),
    (
        "award_allocations",
        """
        UPDATE award_allocations SET deleted_at = %s, deleted_batch_id = %s
        WHERE deleted_at IS NULL AND scenario_id IN (
            SELECT id FROM award_scenarios WHERE rfx_id = %s
        )
        """,
    ),
    (
        "query_results",
        """
        UPDATE query_results SET deleted_at = %s, deleted_batch_id = %s
        WHERE deleted_at IS NULL AND session_id IN (
            SELECT id FROM analyst_sessions WHERE rfx_id = %s
        )
        """,
    ),
    (
        "analyst_messages",
        """
        UPDATE analyst_messages SET deleted_at = %s, deleted_batch_id = %s
        WHERE deleted_at IS NULL AND session_id IN (
            SELECT id FROM analyst_sessions WHERE rfx_id = %s
        )
        """,
    ),
)

INDIRECT_CHILD_RESTORE_SQL: tuple[tuple[str, str], ...] = (
    (
        "document_versions",
        """
        UPDATE document_versions SET deleted_at = NULL, deleted_batch_id = NULL
        WHERE deleted_batch_id = %s AND document_id IN (
            SELECT id FROM documents WHERE rfx_id = %s
        )
        """,
    ),
    (
        "evidence",
        """
        UPDATE evidence SET deleted_at = NULL, deleted_batch_id = NULL
        WHERE deleted_batch_id = %s AND document_version_id IN (
            SELECT dv.id FROM document_versions dv
            JOIN documents d ON d.id = dv.document_id
            WHERE d.rfx_id = %s
        )
        """,
    ),
    (
        "conversion_records",
        """
        UPDATE conversion_records SET deleted_at = NULL, deleted_batch_id = NULL
        WHERE deleted_batch_id = %s AND normalized_value_id IN (
            SELECT id FROM normalized_values WHERE rfx_id = %s
        )
        """,
    ),
    (
        "award_allocations",
        """
        UPDATE award_allocations SET deleted_at = NULL, deleted_batch_id = NULL
        WHERE deleted_batch_id = %s AND scenario_id IN (
            SELECT id FROM award_scenarios WHERE rfx_id = %s
        )
        """,
    ),
    (
        "query_results",
        """
        UPDATE query_results SET deleted_at = NULL, deleted_batch_id = NULL
        WHERE deleted_batch_id = %s AND session_id IN (
            SELECT id FROM analyst_sessions WHERE rfx_id = %s
        )
        """,
    ),
    (
        "analyst_messages",
        """
        UPDATE analyst_messages SET deleted_at = NULL, deleted_batch_id = NULL
        WHERE deleted_batch_id = %s AND session_id IN (
            SELECT id FROM analyst_sessions WHERE rfx_id = %s
        )
        """,
    ),
)


class RfxNotFoundError(KeyError):
    """Raised when an RFx does not exist or is soft-deleted in active-only contexts."""


class RfxConflictError(ValueError):
    """Raised when an invalid lifecycle transition is requested (e.g. double delete/restore)."""


class DeletePasswordError(PermissionError):
    """Raised when the provided RFx deletion password does not match."""


class DeletePasswordConfigError(RuntimeError):
    """Raised when RFX_DELETE_PASSWORD is not configured on the server."""


def format_display_ref(rfx_number: int) -> str:
    """Format canonical user-facing RFx reference."""
    return f"RFx #{int(rfx_number)}"


def _serialize_rfx_row(row: dict[str, Any]) -> dict[str, Any]:
    num = int(row["rfx_number"])
    out: dict[str, Any] = {
        "id": str(row["id"]),
        "rfx_number": num,
        "display_ref": format_display_ref(num),
        "rfx_code": row["rfx_code"],
        "title": row["title"],
        "buyer_company": row["buyer_company"],
        "category": row.get("category") or "Corrugated Packaging",
        "status": row["status"],
        "delivery_office_id": str(row["delivery_office_id"]) if row.get("delivery_office_id") else None,
        "delivery_location": row.get("delivery_location") or "",
        "buyer_state": row.get("buyer_state") or "",
        "buyer_country": row.get("buyer_country") or "IN",
        "fx_rate_usd_inr": str(row["fx_rate_usd_inr"]) if isinstance(row.get("fx_rate_usd_inr"), Decimal) else row.get("fx_rate_usd_inr"),
        "fx_rate_source": row.get("fx_rate_source", ""),
        "fx_rate_date": row.get("fx_rate_date", ""),
        "fx_usd_default_amount": str(row.get("fx_usd_default_amount", "100")),
        "fx_rate_eur_inr": str(row.get("fx_rate_eur_inr", "93.50")),
        "fx_eur_rate_source": row.get("fx_eur_rate_source", ""),
        "fx_eur_rate_date": row.get("fx_eur_rate_date", ""),
        "fx_eur_default_amount": str(row.get("fx_eur_default_amount", "100")),
        "created_at": row["created_at"].isoformat() if row.get("created_at") else None,
        "updated_at": row["updated_at"].isoformat() if row.get("updated_at") else None,
        "line_count": int(row["line_count"]) if row.get("line_count") is not None else 0,
        "vendor_count": int(row["vendor_count"]) if row.get("vendor_count") is not None else 0,
        "open_issues_count": int(row["open_issues_count"]) if row.get("open_issues_count") is not None else 0,
    }
    if row.get("deleted_at") is not None:
        out["deleted_at"] = row["deleted_at"].isoformat()
        out["deleted_by"] = row.get("deleted_by")
        out["delete_reason"] = row.get("delete_reason")
    return out


def _insert_audit_event(
    cur: Any,
    *,
    rfx_id: UUID | None,
    rfx_number: int | None,
    entity_type: str,
    entity_id: UUID | None,
    event_type: str,
    actor: str,
    reason: str = "",
    metadata: dict[str, Any] | None = None,
) -> UUID:
    cur.execute(
        """
        INSERT INTO audit_events (rfx_id, rfx_number, entity_type, entity_id, event_type, actor, reason, metadata_jsonb)
        VALUES (%s, %s, %s, %s, %s, %s, %s, %s::jsonb)
        RETURNING id
        """,
        (
            rfx_id,
            rfx_number,
            entity_type,
            entity_id,
            event_type,
            actor,
            reason,
            json.dumps(metadata or {}),
        ),
    )
    return cur.fetchone()["id"]


def ensure_active_rfx(rfx_id: UUID) -> dict[str, Any]:
    """Return active RFx row or raise RfxNotFoundError if missing or soft-deleted."""
    with get_conn(read_only=True) as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT * FROM rfx WHERE id = %s AND deleted_at IS NULL", (rfx_id,))
            row = cur.fetchone()
            if not row:
                raise RfxNotFoundError(f"Active RFx not found.")
            return dict(row)


def list_active_rfx(*, search: str | None = None, status: str | None = None) -> list[dict[str, Any]]:
    """List active (non-deleted) RFx records ordered by rfx_number descending."""
    conditions = ["r.deleted_at IS NULL"]
    params: list[Any] = []
    if status:
        conditions.append("r.status = %s")
        params.append(status)
    if search and search.strip():
        q = search.strip()
        num_q = q.lower().replace("rfx", "").replace("#", "").strip()
        if num_q.isdigit():
            conditions.append(
                "(r.rfx_number = %s OR r.title ILIKE %s OR r.buyer_company ILIKE %s OR r.rfx_code ILIKE %s)"
            )
            like = f"%{q}%"
            params.extend([int(num_q), like, like, like])
        else:
            like = f"%{q}%"
            conditions.append("(r.title ILIKE %s OR r.buyer_company ILIKE %s OR r.rfx_code ILIKE %s OR CAST(r.rfx_number AS TEXT) ILIKE %s)")
            params.extend([like, like, like, like])

    where_sql = " AND ".join(conditions)
    with get_conn(read_only=True) as conn:
        with conn.cursor() as cur:
            cur.execute(
                f"""
                SELECT r.id, r.rfx_number, r.rfx_code, r.title, r.buyer_company, r.category,
                       r.status, r.delivery_office_id, r.delivery_location, r.buyer_state, r.buyer_country,
                       r.fx_rate_usd_inr, r.fx_rate_source, r.fx_rate_date,
                       r.created_at, r.updated_at,
                       (SELECT COUNT(*) FROM rfx_line_items l WHERE l.rfx_id = r.id AND l.active = TRUE AND l.deleted_at IS NULL) AS line_count,
                       (SELECT COUNT(*) FROM rfx_vendors rv WHERE rv.rfx_id = r.id AND rv.deleted_at IS NULL) AS vendor_count,
                       (SELECT COUNT(*) FROM issues i WHERE i.rfx_id = r.id AND i.status = 'open' AND i.deleted_at IS NULL) AS open_issues_count
                FROM rfx r
                WHERE {where_sql}
                ORDER BY r.rfx_number DESC
                """,
                params,
            )
            return [_serialize_rfx_row(dict(r)) for r in cur.fetchall()]


def list_deleted_rfx(*, search: str | None = None) -> list[dict[str, Any]]:
    """List soft-deleted RFx records for the recovery view."""
    conditions = ["r.deleted_at IS NOT NULL"]
    params: list[Any] = []
    if search and search.strip():
        q = search.strip()
        num_q = q.lower().replace("rfx", "").replace("#", "").strip()
        if num_q.isdigit():
            conditions.append("(r.rfx_number = %s OR r.title ILIKE %s OR r.buyer_company ILIKE %s)")
            like = f"%{q}%"
            params.extend([int(num_q), like, like])
        else:
            like = f"%{q}%"
            conditions.append("(r.title ILIKE %s OR r.buyer_company ILIKE %s OR CAST(r.rfx_number AS TEXT) ILIKE %s)")
            params.extend([like, like, like])

    where_sql = " AND ".join(conditions)
    with get_conn(read_only=True) as conn:
        with conn.cursor() as cur:
            cur.execute(
                f"""
                SELECT r.id, r.rfx_number, r.rfx_code, r.title, r.buyer_company, r.category,
                       r.status, r.delivery_office_id, r.delivery_location, r.buyer_state, r.buyer_country,
                       r.fx_rate_usd_inr, r.fx_rate_source, r.fx_rate_date,
                       r.created_at, r.updated_at, r.deleted_at, r.deleted_by, r.delete_reason,
                       (SELECT COUNT(*) FROM rfx_line_items l WHERE l.rfx_id = r.id AND l.deleted_batch_id = r.deleted_batch_id) AS line_count,
                       (SELECT COUNT(*) FROM rfx_vendors rv WHERE rv.rfx_id = r.id AND rv.deleted_batch_id = r.deleted_batch_id) AS vendor_count,
                       0 AS open_issues_count
                FROM rfx r
                WHERE {where_sql}
                ORDER BY r.deleted_at DESC
                """,
                params,
            )
            return [_serialize_rfx_row(dict(r)) for r in cur.fetchall()]


def get_active_rfx_detail(rfx_id: UUID) -> dict[str, Any]:
    """Fetch a single active RFx header summary."""
    with get_conn(read_only=True) as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT r.id, r.rfx_number, r.rfx_code, r.title, r.buyer_company, r.category,
                       r.status, r.delivery_office_id, r.delivery_location, r.buyer_state, r.buyer_country,
                       r.fx_rate_usd_inr, r.fx_rate_source, r.fx_rate_date,
                       r.created_at, r.updated_at,
                       (SELECT COUNT(*) FROM rfx_line_items l WHERE l.rfx_id = r.id AND l.active = TRUE AND l.deleted_at IS NULL) AS line_count,
                       (SELECT COUNT(*) FROM rfx_vendors rv WHERE rv.rfx_id = r.id AND rv.deleted_at IS NULL) AS vendor_count,
                       (SELECT COUNT(*) FROM issues i WHERE i.rfx_id = r.id AND i.status = 'open' AND i.deleted_at IS NULL) AS open_issues_count
                FROM rfx r
                WHERE r.id = %s AND r.deleted_at IS NULL
                """,
                (rfx_id,),
            )
            row = cur.fetchone()
            if not row:
                raise RfxNotFoundError("RFx not found.")
            return _serialize_rfx_row(dict(row))


def create_rfx(
    *,
    title: str,
    buyer_company: str = "",
    buyer_contact: str = "",
    buyer_email: str = "",
    category: str = "Corrugated Packaging",
    description: str = "",
    delivery_office_id: UUID | None = None,
    delivery_location: str = "",
    buyer_state: str = "",
    buyer_country: str = "IN",
    incoterm_freight_basis: str = "",
    tax_treatment: str = "",
    payment_terms: str = "",
    validity_days: int | None = None,
    contract_duration_months: int | None = None,
    fx_rate_usd_inr: Decimal | None = None,
    fx_rate_eur_inr: Decimal | None = None,
    fx_rate_source: str = "Org default reference rate (editable buyer assumption)",
    fx_rate_date: str = "2026-10-15",
    seed_default_questionnaire: bool = True,
    idempotency_key: str | None = None,
    actor: str = "buyer",
) -> tuple[dict[str, Any], bool]:
    """Create a new RFx with UUID PK and PostgreSQL sequence-owned rfx_number.

    When `delivery_office_id` is provided, org legal name and delivery city/state/country
    are resolved server-side from `org_profile` + `org_offices` (buyer never re-types company name).
    Returns (payload, is_idempotent_replay).
    """
    resolved_company = buyer_company.strip()
    resolved_loc = delivery_location.strip()
    resolved_state = buyer_state.strip()
    resolved_country = buyer_country.strip().upper() or "IN"
    resolved_payment = payment_terms.strip()
    resolved_tax = tax_treatment.strip()

    if delivery_office_id is not None:
        from backend.app.services.org_service import get_office_with_org
        office = get_office_with_org(delivery_office_id)
        if not resolved_company:
            resolved_company = str(office["org_legal_name"])
        if not resolved_loc:
            addr_bits = [office.get("office_name"), office.get("address_line"), office.get("city"), office.get("state")]
            resolved_loc = ", ".join(str(b).strip() for b in addr_bits if b and str(b).strip())
        if not resolved_state:
            resolved_state = str(office.get("state") or "")
        resolved_country = str(office.get("country") or "IN").upper()
        if not resolved_payment and office.get("default_payment_terms"):
            resolved_payment = str(office["default_payment_terms"])
        if not resolved_tax and office.get("default_tax_treatment"):
            resolved_tax = str(office["default_tax_treatment"])
    elif not resolved_company:
        from backend.app.services.org_service import get_org_profile_and_offices
        org = get_org_profile_and_offices()
        if org["profile"]:
            resolved_company = str(org["profile"]["legal_name"])
        else:
            raise ValueError("Either delivery_office_id or buyer_company is required.")

    resolved_usd_fx = fx_rate_usd_inr
    resolved_eur_fx = fx_rate_eur_inr
    if resolved_usd_fx is None or resolved_eur_fx is None:
        from backend.app.services.org_service import get_org_profile_and_offices
        org_prof = get_org_profile_and_offices().get("profile") or {}
        if resolved_usd_fx is None:
            resolved_usd_fx = Decimal(str(org_prof.get("default_fx_usd_inr") or "95.00"))
        if resolved_eur_fx is None:
            resolved_eur_fx = Decimal(str(org_prof.get("default_fx_eur_inr") or "100.00"))

    clean_idem = idempotency_key.strip() if idempotency_key and idempotency_key.strip() else None
    new_id = uuid4()
    placeholder_code = f"RFX-PENDING-{new_id.hex[:12]}"

    with get_conn() as conn:
        with conn.cursor() as cur:
            # Fast pre-check avoids consuming a sequence number on obvious retries.
            if clean_idem:
                cur.execute(
                    "SELECT * FROM rfx WHERE idempotency_key = %s",
                    (clean_idem,),
                )
                existing = cur.fetchone()
                if existing:
                    return _serialize_rfx_row(dict(existing)), True

            cur.execute(
                """
                INSERT INTO rfx (
                    id, rfx_code, idempotency_key, title, buyer_company, buyer_contact, buyer_email,
                    category, description, delivery_office_id, delivery_location, buyer_state, buyer_country,
                    incoterm_freight_basis, tax_treatment, payment_terms, validity_days, contract_duration_months,
                    fx_rate_usd_inr, fx_rate_eur_inr, fx_rate_source, fx_rate_date
                )
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                ON CONFLICT (idempotency_key) DO NOTHING
                RETURNING *
                """,
                (
                    new_id, placeholder_code, clean_idem, title.strip(), resolved_company,
                    buyer_contact.strip(), buyer_email.strip(), category.strip(), description.strip(),
                    delivery_office_id, resolved_loc, resolved_state, resolved_country,
                    incoterm_freight_basis.strip(), resolved_tax, resolved_payment,
                    validity_days, contract_duration_months,
                    resolved_usd_fx, resolved_eur_fx, fx_rate_source.strip(), fx_rate_date.strip(),
                ),
            )
            inserted = cur.fetchone()
            if not inserted and clean_idem:
                cur.execute("SELECT * FROM rfx WHERE idempotency_key = %s", (clean_idem,))
                existing = cur.fetchone()
                if existing:
                    return _serialize_rfx_row(dict(existing)), True
                raise RuntimeError("Concurrent idempotency conflict occurred without an existing row.")

            rfx_num = int(inserted["rfx_number"])
            canonical_code = f"RFX-{rfx_num}"
            cur.execute(
                "UPDATE rfx SET rfx_code = %s WHERE id = %s RETURNING *",
                (canonical_code, inserted["id"]),
            )
            final_row = dict(cur.fetchone())
            seeded_q_count = 0
            if seed_default_questionnaire:
                from backend.app.services.questionnaire_service import seed_default_questions_for_rfx_cur
                seeded_q_count = seed_default_questions_for_rfx_cur(cur, final_row["id"])
            _insert_audit_event(
                cur,
                rfx_id=final_row["id"],
                rfx_number=rfx_num,
                entity_type="rfx",
                entity_id=final_row["id"],
                event_type="rfx_created",
                actor=actor,
                metadata={
                    "display_ref": format_display_ref(rfx_num),
                    "title": final_row["title"],
                    "seeded_default_questions": seeded_q_count,
                },
            )
            return _serialize_rfx_row(final_row), False


def _verify_delete_password(provided_password: str) -> bool:
    """Constant-time validation of RFX_DELETE_PASSWORD (never logs or returns secret)."""
    secret = get_settings().rfx_delete_password
    if secret is None or not secret.get_secret_value():
        raise DeletePasswordConfigError("RFX_DELETE_PASSWORD is not configured on the server.")
    expected = secret.get_secret_value().encode("utf-8")
    provided = (provided_password or "").encode("utf-8")
    return hmac.compare_digest(provided, expected)


def soft_delete_rfx(
    rfx_id: UUID,
    *,
    password: str,
    reason: str = "",
    actor: str = "buyer",
) -> dict[str, Any]:
    """Validate deletion password and transactionally soft-delete an RFx and active children."""
    is_valid = _verify_delete_password(password)
    if not is_valid:
        # Log failed attempt immutably without ever storing the submitted password.
        with get_conn() as conn:
            with conn.cursor() as cur:
                cur.execute("SELECT id, rfx_number FROM rfx WHERE id = %s", (rfx_id,))
                row = cur.fetchone()
                _insert_audit_event(
                    cur,
                    rfx_id=row["id"] if row else None,
                    rfx_number=int(row["rfx_number"]) if row else None,
                    entity_type="rfx",
                    entity_id=rfx_id,
                    event_type="delete_password_failed",
                    actor=actor,
                    reason="Invalid deletion password submitted.",
                    metadata={"rfx_exists": row is not None},
                )
        raise DeletePasswordError("Invalid deletion password.")

    batch_id = uuid4()
    ts = datetime.now(timezone.utc)
    clean_reason = reason.strip()

    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT id, rfx_number, title, deleted_at FROM rfx WHERE id = %s FOR UPDATE",
                (rfx_id,),
            )
            rfx = cur.fetchone()
            if not rfx:
                raise RfxNotFoundError("RFx not found.")
            if rfx["deleted_at"] is not None:
                raise RfxConflictError(f"{format_display_ref(rfx['rfx_number'])} is already deleted.")

            rfx_num = int(rfx["rfx_number"])
            cur.execute(
                """
                UPDATE rfx
                SET deleted_at = %s, deleted_by = %s, delete_reason = %s,
                    deleted_batch_id = %s, updated_at = %s
                WHERE id = %s
                """,
                (ts, actor, clean_reason or None, batch_id, ts, rfx_id),
            )

            affected: dict[str, int] = {"rfx": 1}
            for tbl, sql_stmt in INDIRECT_CHILD_DELETE_SQL:
                cur.execute(sql_stmt, (ts, batch_id, rfx_id))
                affected[tbl] = cur.rowcount

            for tbl in DIRECT_RFX_CHILD_TABLES:
                cur.execute(
                    f"UPDATE {tbl} SET deleted_at = %s, deleted_batch_id = %s WHERE rfx_id = %s AND deleted_at IS NULL",
                    (ts, batch_id, rfx_id),
                )
                affected[tbl] = cur.rowcount

            audit_id = _insert_audit_event(
                cur,
                rfx_id=rfx_id,
                rfx_number=rfx_num,
                entity_type="rfx",
                entity_id=rfx_id,
                event_type="rfx_soft_deleted",
                actor=actor,
                reason=clean_reason,
                metadata={
                    "display_ref": format_display_ref(rfx_num),
                    "batch_id": str(batch_id),
                    "affected_rows": affected,
                },
            )

    return {
        "id": str(rfx_id),
        "rfx_number": rfx_num,
        "display_ref": format_display_ref(rfx_num),
        "deleted_at": ts.isoformat(),
        "deleted_by": actor,
        "delete_reason": clean_reason or None,
        "audit_event_id": str(audit_id),
    }


def restore_rfx(
    rfx_id: UUID,
    *,
    reason: str = "",
    actor: str = "buyer",
) -> dict[str, Any]:
    """Transactionally restore a soft-deleted RFx and ONLY rows from its deletion batch."""
    restored_ts = datetime.now(timezone.utc)
    clean_reason = reason.strip()

    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT id, rfx_number, title, deleted_at, deleted_batch_id FROM rfx WHERE id = %s FOR UPDATE",
                (rfx_id,),
            )
            rfx = cur.fetchone()
            if not rfx:
                raise RfxNotFoundError("RFx not found.")
            if rfx["deleted_at"] is None:
                raise RfxConflictError(f"{format_display_ref(rfx['rfx_number'])} is not deleted.")

            rfx_num = int(rfx["rfx_number"])
            batch_id: UUID | None = rfx["deleted_batch_id"]

            cur.execute(
                """
                UPDATE rfx
                SET deleted_at = NULL, deleted_by = NULL, delete_reason = NULL,
                    deleted_batch_id = NULL, updated_at = %s
                WHERE id = %s
                """,
                (restored_ts, rfx_id),
            )

            restored_counts: dict[str, int] = {"rfx": 1}
            if batch_id is not None:
                for tbl in DIRECT_RFX_CHILD_TABLES:
                    cur.execute(
                        f"UPDATE {tbl} SET deleted_at = NULL, deleted_batch_id = NULL WHERE rfx_id = %s AND deleted_batch_id = %s",
                        (rfx_id, batch_id),
                    )
                    restored_counts[tbl] = cur.rowcount

                for tbl, sql_stmt in INDIRECT_CHILD_RESTORE_SQL:
                    cur.execute(sql_stmt, (batch_id, rfx_id))
                    restored_counts[tbl] = cur.rowcount

            audit_id = _insert_audit_event(
                cur,
                rfx_id=rfx_id,
                rfx_number=rfx_num,
                entity_type="rfx",
                entity_id=rfx_id,
                event_type="rfx_restored",
                actor=actor,
                reason=clean_reason,
                metadata={
                    "display_ref": format_display_ref(rfx_num),
                    "restored_batch_id": str(batch_id) if batch_id else None,
                    "restored_rows": restored_counts,
                },
            )

    return {
        "id": str(rfx_id),
        "rfx_number": rfx_num,
        "display_ref": format_display_ref(rfx_num),
        "restored_at": restored_ts.isoformat(),
        "audit_event_id": str(audit_id),
    }


def list_audit_events(rfx_id: UUID) -> list[dict[str, Any]]:
    """Return immutable audit events for an RFx (accessible for compliance review)."""
    with get_conn(read_only=True) as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT id, rfx_id, rfx_number, entity_type, entity_id, event_type, actor, reason, metadata_jsonb, created_at
                FROM audit_events
                WHERE rfx_id = %s
                ORDER BY created_at DESC
                """,
                (rfx_id,),
            )
            return [
                {
                    "id": str(r["id"]),
                    "rfx_id": str(r["rfx_id"]) if r["rfx_id"] else None,
                    "rfx_number": int(r["rfx_number"]) if r["rfx_number"] is not None else None,
                    "entity_type": r["entity_type"],
                    "entity_id": str(r["entity_id"]) if r["entity_id"] else None,
                    "event_type": r["event_type"],
                    "actor": r["actor"],
                    "reason": r["reason"],
                    "metadata": r["metadata_jsonb"] or {},
                    "created_at": r["created_at"].isoformat(),
                }
                for r in cur.fetchall()
            ]
