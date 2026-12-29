"""Idempotent loader for the RFx definition, 30 lines, 10 questions, 5 vendors, and LY prices.

Reads ONLY clean buyer RFx inputs from data/generated/rfx/.
"""

from __future__ import annotations

import json
from decimal import Decimal
from pathlib import Path
from uuid import UUID

from openpyxl import load_workbook

from backend.app.db.connection import get_conn
from backend.app.services.ingest_service import ingest_document


def load_rfx_baseline(rfx_dir: Path) -> tuple[UUID, dict[str, UUID]]:
    """Load RFx metadata, 30 line items, 10 questions, 5 vendors, and FY25-26 prices."""
    spec = json.loads((rfx_dir / "rfx_spec.json").read_text(encoding="utf-8"))

    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO rfx (
                    rfx_code, title, buyer_company, buyer_contact, buyer_email, category,
                    status, delivery_location, incoterm_freight_basis, tax_treatment,
                    payment_terms, validity_days, contract_duration_months,
                    fx_rate_usd_inr, fx_rate_source, fx_rate_date,
                    rsc_joint_allowance_mm, rsc_trim_mm, rsc_flute_takeup_jsonb
                )
                VALUES (%s, %s, %s, %s, %s, %s, 'approved', %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s::jsonb)
                ON CONFLICT (rfx_code) DO UPDATE SET title = EXCLUDED.title
                RETURNING id
                """,
                (
                    spec["rfx_code"], spec["title"], spec["buyer_company"],
                    spec["buyer_contact"], spec["buyer_email"], spec["category"],
                    spec["delivery_location"], spec["incoterm_freight_basis"], spec["tax_treatment"],
                    spec["payment_terms"], spec["validity_days"], spec["contract_duration_months"],
                    Decimal(spec["fx_rate_usd_inr"]), spec["fx_rate_source"], spec["fx_rate_date"],
                    Decimal(spec["rsc_joint_allowance_mm"]), Decimal(spec["rsc_trim_mm"]),
                    json.dumps(spec["rsc_flute_takeup"]),
                ),
            )
            rfx_id: UUID = cur.fetchone()["id"]

            line_id_by_num: dict[int, UUID] = {}
            for l in spec["lines"]:
                cur.execute(
                    """
                    INSERT INTO rfx_line_items (
                        rfx_id, line_number, item_code, description, ply,
                        length_mm, width_mm, height_mm, flute_type, gsm_spec_jsonb, gsm_label,
                        print_spec, is_printed, is_die_cut, nominal_weight_kg, annual_qty, uom, notes
                    )
                    VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s::jsonb, %s, %s, %s, %s, %s, %s, %s, %s)
                    ON CONFLICT (rfx_id, line_number) DO UPDATE SET description = EXCLUDED.description
                    RETURNING id
                    """,
                    (
                        rfx_id, l["line_number"], l["item_code"], l["description"], l["ply"],
                        Decimal(l["length_mm"]), Decimal(l["width_mm"]), Decimal(l["height_mm"]),
                        l["flute_type"],
                        json.dumps({
                            "liner_gsms": l["liner_gsms"],
                            "flute_gsms": l["flute_gsms"],
                            "flute_codes": l["flute_codes"],
                        }),
                        l["gsm_label"], l["print_spec"], l["is_printed"], l["is_die_cut"],
                        Decimal(l["nominal_weight_kg"]) if l["nominal_weight_kg"] else None,
                        Decimal(str(l["annual_qty"])), l["uom"], l["notes"],
                    ),
                )
                line_id_by_num[int(l["line_number"])] = cur.fetchone()["id"]

            for q in spec["questions"]:
                cur.execute(
                    """
                    INSERT INTO questionnaire_questions (
                        rfx_id, q_num, category, question_text, is_mandatory,
                        requires_attachment, required_cert_type, expected_answer_type
                    )
                    VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
                    ON CONFLICT (rfx_id, q_num) DO UPDATE SET question_text = EXCLUDED.question_text
                    """,
                    (
                        rfx_id, q["q_num"], q["category"], q["question_text"],
                        q["is_mandatory"], q["requires_attachment"],
                        q["required_cert_type"], q["expected_answer_type"],
                    ),
                )

            vendor_ids: dict[str, UUID] = {}
            vendor_id_by_name: dict[str, UUID] = {}
            for v in spec["vendors"]:
                cur.execute(
                    """
                    INSERT INTO vendors (vendor_code, name, city, state, contact_name, email, gstin)
                    VALUES (%s, %s, %s, %s, %s, %s, %s)
                    ON CONFLICT (vendor_code) DO UPDATE SET name = EXCLUDED.name
                    RETURNING id
                    """,
                    (v["code"], v["name"], v["city"], v["state"], v["contact_name"], v["email"], v["gstin"]),
                )
                vid = cur.fetchone()["id"]
                vendor_ids[v["code"]] = vid
                vendor_id_by_name[v["name"]] = vid
                cur.execute(
                    """
                    INSERT INTO rfx_vendors (rfx_id, vendor_id, response_status)
                    VALUES (%s, %s, 'pending')
                    ON CONFLICT (rfx_id, vendor_id) DO NOTHING
                    """,
                    (rfx_id, vid),
                )

    # Ingest last_year_prices.xlsx into document_blobs and populate historical_prices (idempotent)
    ly_path = rfx_dir / "last_year_prices.xlsx"
    if ly_path.exists():
        ing = ingest_document(
            rfx_id=rfx_id,
            vendor_id=None,
            logical_name="last_year_prices_fy25_26",
            doc_kind="price_history",
            original_filename=ly_path.name,
            content=ly_path.read_bytes(),
            uploaded_by="seed",
        )
        with get_conn() as conn:
            with conn.cursor() as cur:
                cur.execute("SELECT COUNT(*) AS cnt FROM historical_prices WHERE rfx_id = %s", (rfx_id,))
                if cur.fetchone()["cnt"] == 0:
                    wb = load_workbook(ly_path, data_only=True)
                    ws = wb.active
                    for row in ws.iter_rows(min_row=2, values_only=True):
                        line_num, _code, _desc, scope, vname, price, unit, period, notes = row
                        if line_num is None or price is None:
                            continue
                        lid = line_id_by_num.get(int(line_num))
                        if not lid:
                            continue
                        vid = None if scope == "Category Benchmark" else vendor_id_by_name.get(str(vname))
                        p_dec = Decimal(str(price))
                        cur.execute(
                            """
                            INSERT INTO historical_prices (
                                rfx_id, rfx_line_item_id, vendor_id, price_inr_per_piece,
                                original_price, original_unit, period_label, source_document_version_id, notes
                            )
                            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
                            """,
                            (rfx_id, lid, vid, p_dec, p_dec, str(unit or "per_piece"), str(period or "FY2025-26"), ing.document_version_id, str(notes or "")),
                        )

    return rfx_id, vendor_ids
