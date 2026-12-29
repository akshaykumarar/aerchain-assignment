"""Orchestrate generation of the full Phase 1 demo dataset and ground truth."""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from data.generators.generate_adversarial import generate_adversarial_artifacts
from data.generators.generate_certificates import generate_all_certificates_and_questionnaires
from data.generators.generate_ground_truth import generate_ground_truth
from data.generators.generate_rfx_and_history import generate_rfx_artifacts
from data.generators.generate_vendor_docs import (
    generate_vendor_a_xlsx,
    generate_vendor_b_pdf,
    generate_vendor_c_docx,
    generate_vendor_d_rate_card,
    generate_vendor_e_eml,
)
from data.generators.spec import compute_vendor_quotes, total_benchmark_spend_inr, total_estimated_spend_inr


def main() -> None:
    """Build all generated documents and ground-truth JSON deterministically."""
    gen_dir = ROOT / "data" / "generated"
    gt_dir = ROOT / "data" / "ground_truth"
    quotes = compute_vendor_quotes()

    generate_rfx_artifacts(gen_dir)
    # Certificates first so Vendor E .eml can attach its ISO certificate
    generate_all_certificates_and_questionnaires(gen_dir)
    generate_vendor_a_xlsx(gen_dir, quotes)
    generate_vendor_b_pdf(gen_dir, quotes)
    generate_vendor_c_docx(gen_dir, quotes)
    generate_vendor_d_rate_card(gen_dir)
    generate_vendor_e_eml(gen_dir)
    generate_adversarial_artifacts(gen_dir)
    generate_ground_truth(gt_dir)

    print("Generated Phase 1 dataset successfully:")
    print(f"  Generated docs: {gen_dir}")
    print(f"  Ground truth:   {gt_dir}")
    print(f"  26-line LY benchmark spend: INR {total_benchmark_spend_inr():,.2f}")
    print(f"  30-line est annual spend:   INR {total_estimated_spend_inr():,.2f}")


if __name__ == "__main__":
    main()
