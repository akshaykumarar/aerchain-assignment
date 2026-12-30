"""Comparison grid, evidence drawer, documents, and recalculation API endpoints."""

from __future__ import annotations

from decimal import Decimal
from typing import Any
from uuid import UUID

import pymupdf
from fastapi import APIRouter, HTTPException, Response

from backend.app.db.connection import get_conn
from backend.app.models.enums import STATUS_DISPLAY_LABELS, ValueStatus
from backend.app.services.ingest_service import get_document_blob
from backend.app.services.recalc_service import _parse_vendor_header_profile, run_recalculation
from backend.app.services.rfx_lifecycle_service import RfxNotFoundError, ensure_active_rfx, format_display_ref

router = APIRouter(prefix="/api/rfx/{rfx_id}", tags=["comparison"])


def _s(val: Any) -> Any:
    """Serialize Decimal/UUID cleanly to strings for exact JSON fidelity."""
    if isinstance(val, Decimal):
        return str(val.normalize()) if val != 0 else "0"
    if isinstance(val, UUID):
        return str(val)
    return val


@router.get("/comparison")
def get_comparison_grid(rfx_id: UUID) -> dict[str, Any]:
    """Return full 30-line × 5-vendor comparison matrix with qualification & attachments."""
    with get_conn(read_only=True) as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT * FROM rfx WHERE id = %s AND deleted_at IS NULL", (rfx_id,))
            rfx = cur.fetchone()
            if not rfx:
                raise HTTPException(status_code=404, detail="RFx not found")

            cur.execute(
                """
                SELECT id, line_number, item_code, description, ply, length_mm, width_mm, height_mm,
                       flute_type, gsm_label, print_spec, is_printed, is_die_cut, nominal_weight_kg,
                       annual_qty, uom, notes, item_kind, thickness_mm, dimension_spec
                FROM rfx_line_items
                WHERE rfx_id = %s AND active = TRUE AND deleted_at IS NULL
                ORDER BY line_number
                """,
                (rfx_id,),
            )
            lines = list(cur.fetchall())

            cur.execute(
                "SELECT rfx_line_item_id, price_inr_per_piece FROM historical_prices WHERE rfx_id = %s AND vendor_id IS NULL AND deleted_at IS NULL",
                (rfx_id,),
            )
            ly_bench = {r["rfx_line_item_id"]: Decimal(str(r["price_inr_per_piece"])) for r in cur.fetchall()}

            cur.execute(
                """
                SELECT v.id, v.vendor_code, v.name, v.city, v.state, v.email,
                       rv.response_status, rv.qualification_status, rv.qualification_reasons_jsonb
                FROM rfx_vendors rv
                JOIN vendors v ON v.id = rv.vendor_id AND v.deleted_at IS NULL
                WHERE rv.rfx_id = %s AND rv.deleted_at IS NULL
                ORDER BY v.vendor_code
                """,
                (rfx_id,),
            )
            vendors = list(cur.fetchall())

            cur.execute(
                """
                SELECT nv.*, ev.raw_price_str, ev.raw_currency, ev.raw_unit_basis, ev.pack_size,
                       ev.spec_deviation_note, ev.match_status, dv.original_filename, dv.file_format,
                       dv.version_num
                FROM normalized_values nv
                LEFT JOIN extracted_values ev ON ev.id = nv.source_extracted_value_id AND ev.deleted_at IS NULL
                LEFT JOIN document_versions dv ON dv.id = nv.source_doc_version_id AND dv.deleted_at IS NULL
                WHERE nv.rfx_id = %s AND nv.is_current = TRUE AND nv.deleted_at IS NULL
                """,
                (rfx_id,),
            )
            norm_rows = list(cur.fetchall())

            # Header terms per vendor
            cur.execute(
                """
                SELECT vendor_id, term_type, raw_value, structured_jsonb
                FROM extracted_header_terms
                WHERE rfx_id = %s AND is_active = TRUE AND deleted_at IS NULL
                ORDER BY term_type
                """,
                (rfx_id,),
            )
            ht_by_vendor: dict[UUID, list[dict[str, Any]]] = {}
            for ht in cur.fetchall():
                ht_by_vendor.setdefault(ht["vendor_id"], []).append(dict(ht))

            # Certificates & attachments per vendor
            cur.execute(
                """
                SELECT d.id AS document_id, d.vendor_id, d.logical_name, d.doc_kind, d.cert_type,
                       dv.id AS version_id, dv.original_filename, dv.file_format, dv.version_num,
                       dv.cert_valid_from, dv.cert_valid_until, dv.cert_issuer, dv.cert_number
                FROM documents d
                JOIN document_versions dv ON dv.document_id = d.id AND dv.version_num = d.current_version_num AND dv.deleted_at IS NULL
                WHERE d.rfx_id = %s AND d.vendor_id IS NOT NULL AND d.deleted_at IS NULL
                ORDER BY d.doc_kind, dv.original_filename
                """,
                (rfx_id,),
            )
            docs_by_vendor: dict[UUID, list[dict[str, Any]]] = {}
            for doc in cur.fetchall():
                docs_by_vendor.setdefault(doc["vendor_id"], []).append({
                    **{k: _s(v) for k, v in doc.items()},
                    "download_url": f"/api/documents/{doc['version_id']}/blob",
                })

            # Questionnaire responses summary per vendor
            cur.execute(
                """
                SELECT qr.vendor_id, qq.q_num, qq.category, qq.question_text, qq.is_mandatory,
                       qq.requires_attachment, qq.required_cert_type,
                       qr.raw_answer, qr.normalized_answer, qr.proof_status, qr.status
                FROM questionnaire_responses qr
                JOIN questionnaire_questions qq ON qq.id = qr.question_id AND qq.deleted_at IS NULL
                WHERE qr.rfx_id = %s AND qr.is_active = TRUE AND qr.deleted_at IS NULL
                ORDER BY qq.q_num
                """,
                (rfx_id,),
            )
            q_by_vendor: dict[UUID, list[dict[str, Any]]] = {}
            for qr in cur.fetchall():
                q_by_vendor.setdefault(qr["vendor_id"], []).append({k: _s(v) for k, v in qr.items()})

            # Unmatched rows
            cur.execute(
                """
                SELECT ev.id, v.vendor_code, v.name AS vendor_name, ev.raw_item_text,
                       ev.raw_price_str, ev.raw_currency, ev.raw_unit_basis, ev.match_reason,
                       ev.status, dv.original_filename
                FROM extracted_values ev
                JOIN vendors v ON v.id = ev.vendor_id AND v.deleted_at IS NULL
                JOIN document_versions dv ON dv.id = ev.document_version_id AND dv.deleted_at IS NULL
                WHERE ev.rfx_id = %s AND ev.is_active = TRUE AND ev.match_status = 'unmatched' AND ev.deleted_at IS NULL
                """,
                (rfx_id,),
            )
            unmatched_rows = [{k: _s(v) for k, v in r.items()} for r in cur.fetchall()]

            cur.execute("SELECT COUNT(*) AS cnt FROM issues WHERE rfx_id = %s AND status = 'open' AND deleted_at IS NULL", (rfx_id,))
            open_issues_count = int(cur.fetchone()["cnt"])
            cur.execute("SELECT COUNT(*) AS cnt FROM quotation_revisions WHERE rfx_id = %s AND status IN ('pending_review', 'clarification_requested') AND deleted_at IS NULL", (rfx_id,))
            pending_revisions_count = int(cur.fetchone()["cnt"])
            cur.execute("SELECT COUNT(*) AS cnt FROM emails WHERE rfx_id = %s AND email_type = 'rfx_invite' AND direction = 'outbound' AND deleted_at IS NULL", (rfx_id,))
            invites_sent_count = int(cur.fetchone()["cnt"])
            cur.execute("SELECT COUNT(*) AS cnt FROM emails WHERE rfx_id = %s AND direction = 'inbound' AND deleted_at IS NULL", (rfx_id,))
            inbound_emails_count = int(cur.fetchone()["cnt"])
            cur.execute("SELECT DISTINCT vendor_id FROM emails WHERE rfx_id = %s AND direction = 'inbound' AND deleted_at IS NULL", (rfx_id,))
            inbound_vendor_ids = {r["vendor_id"] for r in cur.fetchall()}
            cur.execute(
                """
                SELECT vendor_id, MAX(sent_at) AS invited_at
                FROM emails
                WHERE rfx_id = %s AND email_type = 'rfx_invite' AND direction = 'outbound' AND deleted_at IS NULL
                GROUP BY vendor_id
                """,
                (rfx_id,),
            )
            invited_at_by_vendor = {r["vendor_id"]: r["invited_at"].isoformat() if r["invited_at"] else None for r in cur.fetchall()}
            cur.execute("SELECT COUNT(*) AS cnt FROM pending_vendor_approvals WHERE rfx_id = %s AND status = 'pending' AND deleted_at IS NULL", (rfx_id,))
            pending_vendor_approvals_count = int(cur.fetchone()["cnt"])
            cur.execute(
                """
                SELECT COUNT(*) AS total_q,
                       COUNT(*) FILTER (WHERE is_mandatory = TRUE) AS mandatory_q
                FROM questionnaire_questions
                WHERE rfx_id = %s AND deleted_at IS NULL
                """,
                (rfx_id,),
            )
            q_counts = cur.fetchone()
            total_questions_count = int(q_counts["total_q"])
            mandatory_questions_count = int(q_counts["mandatory_q"])

    cell_map: dict[tuple[UUID, UUID], dict[str, Any]] = {}
    vendor_totals: dict[UUID, dict[str, Any]] = {
        v["id"]: {"base_total": Decimal("0"), "priced_lines": 0, "missing_lines": 0, "ambiguous_lines": 0, "assumed_lines": 0}
        for v in vendors
    }
    for nr in norm_rows:
        lid = nr["rfx_line_item_id"]
        vid = nr["vendor_id"]
        st = ValueStatus(nr["status"])
        cell_map[(lid, vid)] = {
            "normalized_value_id": str(nr["id"]),
            "base_unit_inr": _s(nr["base_unit_inr"]),
            "freight_per_piece_inr": _s(nr["freight_per_piece_inr"]),
            "landed_ex_tax_inr": _s(nr["landed_ex_tax_inr"]),
            "sensitivity_low_inr": _s(nr["sensitivity_low_inr"]),
            "sensitivity_high_inr": _s(nr["sensitivity_high_inr"]),
            "annual_line_spend_inr": _s(nr["annual_line_spend_inr"]),
            "freight_basis": nr["freight_basis"],
            "tax_basis": nr["tax_basis"],
            "weight_used_kg": _s(nr["weight_used_kg"]),
            "weight_source": nr["weight_source"],
            "conversion_formula": nr["conversion_formula"],
            "flags": nr["flags_jsonb"] or [],
            "status": nr["status"],
            "status_label": STATUS_DISPLAY_LABELS[st],
            "raw_price_str": nr["raw_price_str"],
            "raw_currency": nr["raw_currency"],
            "raw_unit_basis": nr["raw_unit_basis"],
            "pack_size": _s(nr["pack_size"]),
            "spec_deviation_note": nr["spec_deviation_note"],
            "original_filename": nr["original_filename"],
            "file_format": nr["file_format"],
            "version_num": nr["version_num"],
            "source_doc_version_id": _s(nr["source_doc_version_id"]),
        }
        vt = vendor_totals[vid]
        if nr["base_unit_inr"] is not None:
            vt["priced_lines"] += 1
            vt["base_total"] += Decimal(str(nr["annual_line_spend_inr"] or "0"))
        if nr["status"] == "missing":
            vt["missing_lines"] += 1
        elif nr["status"] == "ambiguous":
            vt["ambiguous_lines"] += 1
        elif nr["status"] == "assumed":
            vt["assumed_lines"] += 1

    default_gst = Decimal(str(rfx["gst_default_rate_pct"]))
    responded_vendors: list[dict[str, Any]] = []
    awaiting_vendors: list[dict[str, Any]] = []
    all_invited_vendors: list[dict[str, Any]] = []
    for v in vendors:
        vid = v["id"]
        hts = ht_by_vendor.get(vid, [])
        profile = _parse_vendor_header_profile(hts, default_gst)
        vt = vendor_totals[vid]
        v_docs = docs_by_vendor.get(vid, [])
        has_responded = (
            v["response_status"] in ("received", "partial", "clarified")
            or vt["priced_lines"] > 0
            or vid in inbound_vendor_ids
            or len(v_docs) > 0
        )
        v_obj = {
            "id": str(vid),
            "vendor_code": v["vendor_code"],
            "name": v["name"],
            "city": v["city"],
            "state": v["state"],
            "email": v["email"],
            "response_status": v["response_status"],
            "has_responded": has_responded,
            "invited_at": invited_at_by_vendor.get(vid),
            "qualification_status": v["qualification_status"],
            "qualification_reasons": v["qualification_reasons_jsonb"] or {},
            "priced_lines": vt["priced_lines"],
            "missing_lines": vt["missing_lines"],
            "ambiguous_lines": vt["ambiguous_lines"],
            "assumed_lines": vt["assumed_lines"],
            "total_base_spend_inr": str(vt["base_total"].quantize(Decimal("0.01"))) if vt["priced_lines"] > 0 else None,
            "freight_basis": profile["freight_basis"],
            "freight_per_piece_inr": _s(profile["freight_per_piece_inr"]),
            "tax_basis": profile["tax_basis"],
            "tax_rate_pct": _s(profile["tax_rate_pct"]),
            "conditional_discount": profile["conditional_discount"],
            "header_terms": [{"term_type": h["term_type"], "raw_value": h["raw_value"]} for h in hts],
            "documents": v_docs,
            "questionnaire": q_by_vendor.get(vid, []),
        }
        all_invited_vendors.append(v_obj)
        if has_responded:
            responded_vendors.append(v_obj)
        else:
            awaiting_vendors.append(v_obj)
    vendor_payload = responded_vendors
    responded_vendor_id_set = {UUID(v["id"]) for v in responded_vendors}

    rows_payload = []
    best_qual_base_total = Decimal("0")
    best_qual_landed_total = Decimal("0")
    best_qual_covered = 0
    best_qual_vendors: set[str] = set()
    best_all_base_total = Decimal("0")
    best_all_covered = 0
    cell_status_counts: dict[str, int] = {
        "stated": 0,
        "derived": 0,
        "assumed": 0,
        "ambiguous": 0,
        "missing": 0,
        "buyer_confirmed": 0,
        "total": 0,
    }

    for l in lines:
        lid = l["id"]
        qty = Decimal(str(l["annual_qty"]))
        ly = ly_bench.get(lid)
        # Find lowest eligible base & landed INR/pc (excludes missing & ambiguous, matching award_service.py)
        q_base: list[tuple[Decimal, str]] = []
        q_landed: list[tuple[Decimal, str]] = []
        all_base: list[Decimal] = []
        cells: dict[str, Any] = {}
        for v in vendors:
            if v["id"] not in responded_vendor_id_set:
                continue
            cell = cell_map.get((lid, v["id"]))
            cells[v["vendor_code"]] = cell
            if not cell:
                continue
            st_key = str(cell.get("status") or "")
            if st_key in cell_status_counts:
                cell_status_counts[st_key] += 1
                cell_status_counts["total"] += 1
            if cell["base_unit_inr"] is not None and st_key not in ("missing", "ambiguous"):
                p_base = Decimal(cell["base_unit_inr"])
                all_base.append(p_base)
                if v["qualification_status"] == "qualified":
                    q_base.append((p_base, v["vendor_code"]))
                    p_landed = Decimal(cell["landed_ex_tax_inr"]) if cell["landed_ex_tax_inr"] is not None else p_base
                    q_landed.append((p_landed, v["vendor_code"]))

        lowest_all = min(all_base) if all_base else None
        lowest_q_base_pair = min(q_base, key=lambda x: x[0]) if q_base else None
        lowest_q_landed_pair = min(q_landed, key=lambda x: x[0]) if q_landed else None

        if lowest_all is not None:
            best_all_base_total += lowest_all * qty
            best_all_covered += 1
        if lowest_q_base_pair is not None:
            best_qual_base_total += lowest_q_base_pair[0] * qty
            best_qual_covered += 1
            best_qual_vendors.add(lowest_q_base_pair[1])
        if lowest_q_landed_pair is not None:
            best_qual_landed_total += lowest_q_landed_pair[0] * qty

        if l.get("length_mm") is not None and l.get("width_mm") is not None and l.get("height_mm") is not None:
            size_label = f"{int(l['length_mm'])}×{int(l['width_mm'])}×{int(l['height_mm'])} mm"
        elif l.get("dimension_spec"):
            size_label = str(l["dimension_spec"])
        elif l.get("thickness_mm") is not None:
            size_label = f"{Decimal(str(l['thickness_mm'])).normalize()} mm thickness"
        else:
            size_label = str(l.get("uom") or "unit")

        rows_payload.append({
            "id": str(lid),
            "line_number": l["line_number"],
            "item_code": l["item_code"],
            "description": l["description"],
            "item_kind": l.get("item_kind") or "corrugated_box",
            "ply": l["ply"],
            "size_label": size_label,
            "thickness_mm": _s(l.get("thickness_mm")),
            "dimension_spec": l.get("dimension_spec") or "",
            "flute_type": l["flute_type"] or "",
            "gsm_label": l["gsm_label"] or "",
            "print_spec": l["print_spec"] or "",
            "is_die_cut": l["is_die_cut"],
            "nominal_weight_kg": _s(l["nominal_weight_kg"]),
            "annual_qty": str(int(qty)),
            "uom": l.get("uom") or "piece",
            "last_year_benchmark_inr": _s(ly.quantize(Decimal("0.01"))) if ly is not None else None,
            "lowest_all_inr": _s(lowest_all) if lowest_all is not None else None,
            "lowest_qualified_inr": _s(lowest_q_base_pair[0]) if lowest_q_base_pair is not None else None,
            "lowest_qualified_landed_inr": _s(lowest_q_landed_pair[0]) if lowest_q_landed_pair is not None else None,
            "cells": cells,
        })

    setup_done = (
        len(lines) >= 1
        and (rfx.get("approved_at") is not None or rfx["status"] in ("approved", "closed"))
    )
    questionnaire_locked = rfx.get("questionnaire_locked_at") is not None
    responses_received_count = len(responded_vendors)
    norm_count = len(norm_rows)
    # Per user requirement: lock-out applies ONLY to Setup & Questionnaire.
    # Post-questionnaire, ALL stages (Suppliers, Compare, Resolve, Award) are accessible!
    post_q_unlocked = questionnaire_locked
    suppliers_unlocked = post_q_unlocked
    compare_unlocked = post_q_unlocked
    resolve_unlocked = post_q_unlocked
    award_unlocked = post_q_unlocked

    return {
        "rfx": {
            "id": str(rfx["id"]),
            "rfx_number": int(rfx["rfx_number"]),
            "display_ref": format_display_ref(int(rfx["rfx_number"])),
            "rfx_code": rfx["rfx_code"],
            "title": rfx["title"],
            "buyer_company": rfx["buyer_company"],
            "delivery_location": rfx["delivery_location"],
            "payment_terms": rfx["payment_terms"],
            "tax_treatment": rfx["tax_treatment"],
            "fx_rate_usd_inr": _s(rfx["fx_rate_usd_inr"]),
            "fx_rate_source": rfx["fx_rate_source"],
            "fx_rate_date": rfx["fx_rate_date"],
            "fx_usd_default_amount": _s(rfx.get("fx_usd_default_amount") or Decimal("100")),
            "fx_rate_eur_inr": _s(rfx.get("fx_rate_eur_inr") or Decimal("93.50")),
            "fx_eur_rate_source": rfx.get("fx_eur_rate_source") or "Reference rate (editable buyer assumption)",
            "fx_eur_rate_date": rfx.get("fx_eur_rate_date") or rfx["fx_rate_date"],
            "fx_eur_default_amount": _s(rfx.get("fx_eur_default_amount") or Decimal("100")),
            "rsc_joint_allowance_mm": _s(rfx["rsc_joint_allowance_mm"]),
            "rsc_trim_mm": _s(rfx["rsc_trim_mm"]),
            "rsc_flute_takeup": rfx["rsc_flute_takeup_jsonb"],
            "status": rfx["status"],
            "approved_at": rfx["approved_at"].isoformat() if rfx.get("approved_at") else None,
            "questionnaire_locked_at": rfx["questionnaire_locked_at"].isoformat() if rfx.get("questionnaire_locked_at") else None,
            "questionnaire_locked_by": rfx.get("questionnaire_locked_by"),
        },
        "stage_status": {
            "setup_done": setup_done,
            "questionnaire_unlocked": setup_done,
            "questionnaire_locked": questionnaire_locked,
            "suppliers_unlocked": suppliers_unlocked,
            "compare_unlocked": compare_unlocked,
            "resolve_unlocked": resolve_unlocked,
            "award_unlocked": award_unlocked,
            "line_count": len(lines),
            "vendor_count": len(vendors),
            "responded_count": len(responded_vendors),
            "awaiting_count": len(awaiting_vendors),
            "pending_vendor_approvals_count": pending_vendor_approvals_count,
            "invites_sent_count": invites_sent_count,
            "inbound_emails_count": inbound_emails_count,
            "responses_received_count": responses_received_count,
            "norm_count": norm_count,
        },
        "kpis": {
            "best_qualified_split_base_inr": str(best_qual_base_total.quantize(Decimal("0.01"))) if best_qual_covered > 0 else None,
            "best_qualified_split_landed_inr": str(best_qual_landed_total.quantize(Decimal("0.01"))) if best_qual_covered > 0 else None,
            "best_qualified_covered_lines": best_qual_covered,
            "best_qualified_vendor_codes": sorted(best_qual_vendors),
            "best_all_split_base_inr": str(best_all_base_total.quantize(Decimal("0.01"))) if best_all_covered > 0 else None,
            "best_all_covered_lines": best_all_covered,
            "total_lines": len(lines),
            "mandatory_questions_count": mandatory_questions_count,
            "total_questions_count": total_questions_count,
            "cell_status_counts": cell_status_counts,
        },
        "open_issues_count": open_issues_count,
        "pending_revisions_count": pending_revisions_count,
        "pending_vendor_approvals_count": pending_vendor_approvals_count,
        "vendors": vendor_payload,
        "awaiting_vendors": awaiting_vendors,
        "all_invited_vendors": all_invited_vendors,
        "lines": rows_payload,
        "unmatched_rows": unmatched_rows,
    }


@router.get("/evidence/cell")
def get_cell_evidence(rfx_id: UUID, line_id: UUID, vendor_id: UUID) -> dict[str, Any]:
    """Return full 2-click provenance & calculation breakdown for one grid cell."""
    with get_conn(read_only=True) as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT nv.*, l.line_number, l.item_code, l.description AS line_description,
                       l.ply, l.gsm_label, l.print_spec, l.annual_qty, l.nominal_weight_kg,
                       v.vendor_code, v.name AS vendor_name
                FROM normalized_values nv
                JOIN rfx r ON r.id = nv.rfx_id AND r.deleted_at IS NULL
                JOIN rfx_line_items l ON l.id = nv.rfx_line_item_id AND l.deleted_at IS NULL
                JOIN vendors v ON v.id = nv.vendor_id AND v.deleted_at IS NULL
                WHERE nv.rfx_id = %s AND nv.rfx_line_item_id = %s AND nv.vendor_id = %s
                  AND nv.is_current = TRUE AND nv.deleted_at IS NULL
                LIMIT 1
                """,
                (rfx_id, line_id, vendor_id),
            )
            nv = cur.fetchone()
            if not nv:
                raise HTTPException(status_code=404, detail="Normalized cell not found")

            cur.execute(
                "SELECT step_order, step_name, formula, inputs_jsonb, output_value, output_unit, note FROM conversion_records WHERE normalized_value_id = %s ORDER BY step_order",
                (nv["id"],),
            )
            steps = [{k: _s(v) for k, v in r.items()} for r in cur.fetchall()]

            extracted = None
            evidence = None
            doc_info = None
            versions = []

            if nv["source_extracted_value_id"]:
                cur.execute("SELECT * FROM extracted_values WHERE id = %s", (nv["source_extracted_value_id"],))
                er = cur.fetchone()
                if er:
                    extracted = {k: _s(v) for k, v in er.items()}
                    if er["evidence_id"]:
                        cur.execute("SELECT * FROM evidence WHERE id = %s", (er["evidence_id"],))
                        ev = cur.fetchone()
                        if ev:
                            evidence = {k: _s(v) for k, v in ev.items() if k != "crop_blob"}
                    cur.execute(
                        """
                        SELECT dv.id, dv.document_id, dv.version_num, dv.original_filename, dv.file_format,
                               dv.mime_type, dv.sha256, dv.byte_size, dv.uploaded_at, d.logical_name
                        FROM document_versions dv
                        JOIN documents d ON d.id = dv.document_id
                        WHERE dv.id = %s
                        """,
                        (er["document_version_id"],),
                    )
                    dv = cur.fetchone()
                    if dv:
                        doc_info = {
                            **{k: _s(v) for k, v in dv.items()},
                            "uploaded_at": dv["uploaded_at"].isoformat(),
                            "download_url": f"/api/documents/{dv['id']}/blob",
                            "page_preview_url": f"/api/rfx/{rfx_id}/documents/{dv['id']}/page/1" if dv["file_format"] == "pdf" else (
                                f"/api/documents/{dv['id']}/blob" if dv["file_format"] in ("jpg", "jpeg", "png") else None
                            ),
                        }
                        cur.execute(
                            "SELECT id, version_num, original_filename, sha256, uploaded_at, is_duplicate_of_version_id FROM document_versions WHERE document_id = %s ORDER BY version_num DESC",
                            (dv["document_id"],),
                        )
                        versions = [
                            {**{k: _s(v) for k, v in vr.items()}, "uploaded_at": vr["uploaded_at"].isoformat()}
                            for vr in cur.fetchall()
                        ]

            st = ValueStatus(nv["status"])
            return {
                "line": {
                    "id": str(nv["rfx_line_item_id"]),
                    "line_number": nv["line_number"],
                    "item_code": nv["item_code"],
                    "description": nv["line_description"],
                    "ply": nv["ply"],
                    "gsm_label": nv["gsm_label"],
                    "print_spec": nv["print_spec"],
                    "annual_qty": _s(nv["annual_qty"]),
                    "nominal_weight_kg": _s(nv["nominal_weight_kg"]),
                },
                "vendor": {"id": str(nv["vendor_id"]), "vendor_code": nv["vendor_code"], "name": nv["vendor_name"]},
                "normalized": {
                    "id": str(nv["id"]),
                    "base_unit_inr": _s(nv["base_unit_inr"]),
                    "freight_per_piece_inr": _s(nv["freight_per_piece_inr"]),
                    "landed_ex_tax_inr": _s(nv["landed_ex_tax_inr"]),
                    "sensitivity_low_inr": _s(nv["sensitivity_low_inr"]),
                    "sensitivity_high_inr": _s(nv["sensitivity_high_inr"]),
                    "annual_line_spend_inr": _s(nv["annual_line_spend_inr"]),
                    "freight_basis": nv["freight_basis"],
                    "tax_basis": nv["tax_basis"],
                    "weight_used_kg": _s(nv["weight_used_kg"]),
                    "weight_source": nv["weight_source"],
                    "conversion_formula": nv["conversion_formula"],
                    "flags": nv["flags_jsonb"] or [],
                    "status": nv["status"],
                    "status_label": STATUS_DISPLAY_LABELS[st],
                },
                "conversion_steps": steps,
                "extracted": extracted,
                "evidence": evidence,
                "document": doc_info,
                "versions": versions,
            }


@router.get("/documents/{document_version_id}/page/{page_num}")
def preview_pdf_page(rfx_id: UUID, document_version_id: UUID, page_num: int = 1) -> Response:
    """Render one page of a stored PostgreSQL PDF blob to PNG for inline Evidence Drawer preview."""
    _ = rfx_id
    try:
        content, _mime, fname = get_document_blob(document_version_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    if not fname.lower().endswith(".pdf"):
        raise HTTPException(status_code=400, detail="Page preview is supported for PDF documents only.")
    pdf = pymupdf.open(stream=content, filetype="pdf")
    idx = max(0, min(len(pdf) - 1, page_num - 1))
    pix = pdf[idx].get_pixmap(dpi=140, alpha=False)
    return Response(content=pix.tobytes("png"), media_type="image/png")


@router.post("/recalc")
def trigger_recalc(rfx_id: UUID) -> dict[str, Any]:
    """Trigger deterministic recalculation for the given RFx."""
    try:
        ensure_active_rfx(rfx_id)
        return run_recalculation(rfx_id, trigger_reason="api_manual_recalc")
    except (KeyError, RfxNotFoundError) as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
