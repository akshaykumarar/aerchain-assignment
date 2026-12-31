"""Rule-based questionnaire qualification gate (mandatory answers + valid unexpired proofs)."""

from __future__ import annotations

import json
import re
from datetime import date
from typing import Any
from uuid import UUID

from backend.app.db.connection import get_conn

_NON_SUBSTANTIVE_ANSWERS = {"", "n/a", "na", "none", "nil", "tbd", "tba", "pending", "blank", "-", "no", "will share", "will confirm"}


def is_answer_compliant(
    *,
    expected_answer_type: str | None,
    raw_answer: str | None,
    normalized_answer: str | None,
    status: str | None,
) -> bool:
    """Validate an answer honestly against the question's expected_answer_type."""
    ans_norm = (normalized_answer or "").strip().lower()
    raw_clean = (raw_answer or "").strip()
    if status == "missing" or ans_norm == "blank" or not raw_clean:
        return False

    q_type = (expected_answer_type or "yes_no").strip().lower()
    if q_type == "yes_no":
        return ans_norm in ("yes", "true", "pass", "compliant")
    if q_type == "number_days":
        if ans_norm in _NON_SUBSTANTIVE_ANSWERS or raw_clean.lower() in _NON_SUBSTANTIVE_ANSWERS:
            return False
        return bool(re.search(r"\d+(?:\.\d+)?", raw_clean))
    # Free-text technical/commercial answers require substantive text (not 'no', 'n/a', or 'tbd')
    low = raw_clean.lower()
    if low in _NON_SUBSTANTIVE_ANSWERS or ans_norm in ("no", "blank"):
        return False
    return len(raw_clean) >= 3


def evaluate_vendor_qualification(rfx_id: UUID, *, eval_date: date | None = None) -> dict[str, dict[str, Any]]:
    """Cross-link vendor certificates to questionnaire requirements and update rfx_vendors.

    A claimed certificate with NO attached document, or an EXPIRED document, is NOT a pass.
    Expired optional certificates raise warnings without disqualifying the vendor.
    """
    today = eval_date or date.today()
    results: dict[str, dict[str, Any]] = {}

    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT id, q_num, category, question_text, is_mandatory, requires_attachment, required_cert_type, expected_answer_type
                FROM questionnaire_questions
                WHERE rfx_id = %s AND deleted_at IS NULL
                ORDER BY q_num
                """,
                (rfx_id,),
            )
            questions = list(cur.fetchall())

            cur.execute(
                """
                SELECT v.id AS vendor_id, v.vendor_code, v.name
                FROM rfx_vendors rv
                JOIN vendors v ON v.id = rv.vendor_id AND v.deleted_at IS NULL
                WHERE rv.rfx_id = %s AND rv.deleted_at IS NULL
                ORDER BY v.vendor_code
                """,
                (rfx_id,),
            )
            vendors = list(cur.fetchall())

            for v in vendors:
                vid = v["vendor_id"]
                vcode = v["vendor_code"]

                # Latest version of each certificate / test_report attached by this vendor
                cur.execute(
                    """
                    SELECT d.id AS document_id, d.cert_type, dv.id AS doc_version_id,
                           dv.original_filename, dv.cert_valid_from, dv.cert_valid_until
                    FROM documents d
                    JOIN document_versions dv ON dv.document_id = d.id AND dv.version_num = d.current_version_num AND dv.deleted_at IS NULL
                    WHERE d.rfx_id = %s AND d.vendor_id = %s AND d.doc_kind IN ('certificate', 'test_report') AND d.deleted_at IS NULL
                    """,
                    (rfx_id, vid),
                )
                certs_by_type: dict[str, dict[str, Any]] = {}
                for c in cur.fetchall():
                    if c["cert_type"]:
                        certs_by_type[c["cert_type"].upper()] = dict(c)

                cur.execute(
                    """
                    SELECT qr.id, qr.question_id, qr.raw_answer, qr.normalized_answer, qr.proof_status, qr.status
                    FROM questionnaire_responses qr
                    WHERE qr.rfx_id = %s AND qr.vendor_id = %s AND qr.is_active = TRUE AND qr.deleted_at IS NULL
                    """,
                    (rfx_id, vid),
                )
                resp_by_qid = {r["question_id"]: dict(r) for r in cur.fetchall()}

                mandatory_fails: list[str] = []
                warnings: list[str] = []
                mandatory_passed = 0
                mandatory_total = 0

                for q in questions:
                    resp = resp_by_qid.get(q["id"])
                    if q["is_mandatory"]:
                        mandatory_total += 1

                    ans_norm = (resp["normalized_answer"] or "").lower() if resp else "blank"
                    is_blank = resp is None or resp["status"] == "missing" or ans_norm == "blank"
                    is_compliant = (
                        False
                        if resp is None
                        else is_answer_compliant(
                            expected_answer_type=q.get("expected_answer_type"),
                            raw_answer=resp.get("raw_answer"),
                            normalized_answer=resp.get("normalized_answer"),
                            status=resp.get("status"),
                        )
                    )
                    new_proof_status = "not_required"
                    linked_doc_id = None

                    if q["requires_attachment"] and q["required_cert_type"]:
                        cert_key = q["required_cert_type"].upper()
                        cert = certs_by_type.get(cert_key)
                        if is_blank or ans_norm == "no":
                            new_proof_status = "not_required"
                        elif cert is None:
                            new_proof_status = "missing_doc"
                        else:
                            linked_doc_id = cert["document_id"]
                            valid_until_str = cert.get("cert_valid_until")
                            expired = False
                            if valid_until_str:
                                try:
                                    exp_dt = date.fromisoformat(str(valid_until_str)[:10])
                                    expired = exp_dt < today
                                except ValueError:
                                    expired = False
                            new_proof_status = "expired_doc" if expired else "verified"

                        if resp is not None:
                            cur.execute(
                                """
                                UPDATE questionnaire_responses
                                SET proof_status = %s, linked_certificate_doc_id = %s
                                WHERE id = %s
                                """,
                                (new_proof_status, linked_doc_id, resp["id"]),
                            )

                    if q["is_mandatory"]:
                        if not is_compliant:
                            mandatory_fails.append(f"Q{q['q_num']} ({q['category']}): missing or non-compliant answer")
                        elif q["requires_attachment"] and new_proof_status != "verified":
                            if new_proof_status == "expired_doc":
                                cert_dt = certs_by_type.get((q["required_cert_type"] or "").upper(), {}).get("cert_valid_until")
                                mandatory_fails.append(f"Q{q['q_num']} ({q['required_cert_type']}): attached certificate expired ({cert_dt})")
                            else:
                                mandatory_fails.append(f"Q{q['q_num']} ({q['required_cert_type']}): claimed but proof document missing")
                        else:
                            mandatory_passed += 1
                    else:
                        if is_blank:
                            warnings.append(f"Optional Q{q['q_num']} left unanswered")
                        elif new_proof_status == "expired_doc":
                            cert_dt = certs_by_type.get((q["required_cert_type"] or "").upper(), {}).get("cert_valid_until")
                            warnings.append(f"Optional Q{q['q_num']} ({q['required_cert_type']}): attached certificate expired ({cert_dt})")
                        elif new_proof_status == "missing_doc":
                            warnings.append(f"Optional Q{q['q_num']} ({q['required_cert_type']}): proof document missing")

                qualified = len(mandatory_fails) == 0
                status_str = "qualified" if qualified else "disqualified"
                reasons_payload = {
                    "qualified": qualified,
                    "mandatory_passed": mandatory_passed,
                    "mandatory_total": mandatory_total,
                    "failures": mandatory_fails,
                    "warnings": warnings,
                    "evaluated_on": today.isoformat(),
                }
                cur.execute(
                    """
                    UPDATE rfx_vendors
                    SET qualification_status = %s, qualification_reasons_jsonb = %s::jsonb, updated_at = NOW()
                    WHERE rfx_id = %s AND vendor_id = %s
                    """,
                    (status_str, json.dumps(reasons_payload), rfx_id, vid),
                )
                results[vcode] = reasons_payload

    return results
