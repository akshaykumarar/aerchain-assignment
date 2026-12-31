export type CanonicalStatus =
  | "stated"
  | "derived"
  | "assumed"
  | "ambiguous"
  | "missing"
  | "buyer_confirmed";

export interface ComparisonCell {
  normalized_value_id: string;
  base_unit_inr: string | null;
  freight_per_piece_inr: string | null;
  landed_ex_tax_inr: string | null;
  sensitivity_low_inr: string | null;
  sensitivity_high_inr: string | null;
  annual_line_spend_inr: string | null;
  freight_basis: string;
  tax_basis: string;
  weight_used_kg: string | null;
  weight_source: string | null;
  conversion_formula: string;
  flags: string[];
  status: CanonicalStatus;
  status_label: string;
  raw_price_str: string | null;
  raw_currency: string | null;
  raw_unit_basis: string | null;
  pack_size: string | null;
  spec_deviation_note: string | null;
  original_filename: string | null;
  file_format: string | null;
  version_num: number | null;
  source_doc_version_id: string | null;
}

export interface ComparisonVendorDoc {
  document_id: string;
  version_id: string;
  doc_kind: string;
  cert_type: string | null;
  original_filename: string;
  file_format: string;
  version_num: number;
  cert_valid_until: string | null;
  download_url: string;
}

export interface ComparisonVendor {
  id: string;
  vendor_code: string;
  name: string;
  city: string;
  state: string;
  email: string;
  response_status?: string;
  has_responded?: boolean;
  invited_at?: string | null;
  qualification_status: "qualified" | "disqualified" | "pending_review";
  qualification_reasons: {
    qualified?: boolean;
    mandatory_passed?: number;
    mandatory_total?: number;
    failures?: string[];
    warnings?: string[];
    evaluated_on?: string;
  };
  priced_lines: number;
  missing_lines: number;
  ambiguous_lines: number;
  assumed_lines: number;
  total_base_spend_inr: string | null;
  freight_basis: string;
  freight_per_piece_inr: string | null;
  tax_basis: string;
  tax_rate_pct: string | null;
  conditional_discount: {
    pct: string;
    threshold_amount: string | null;
    currency: string;
    condition_text: string;
  } | null;
  header_terms: { term_type: string; raw_value: string }[];
  documents: ComparisonVendorDoc[];
  questionnaire: {
    q_num: number;
    category: string;
    question_text: string;
    is_mandatory: boolean;
    requires_attachment: boolean;
    required_cert_type: string | null;
    raw_answer: string | null;
    normalized_answer: string | null;
    proof_status: string;
    status: CanonicalStatus;
  }[];
}

export interface ComparisonLine {
  id: string;
  line_number: number;
  item_code: string;
  description: string;
  item_kind?: string;
  ply: number | null;
  size_label: string;
  thickness_mm?: string | null;
  dimension_spec?: string;
  flute_type: string;
  gsm_label: string;
  print_spec: string;
  is_die_cut: boolean;
  nominal_weight_kg: string | null;
  annual_qty: string;
  uom?: string;
  last_year_benchmark_inr: string | null;
  lowest_all_inr: string | null;
  lowest_qualified_inr: string | null;
  lowest_qualified_landed_inr?: string | null;
  cells: Record<string, ComparisonCell | null>;
}

export interface ComparisonData {
  rfx: {
    id: string;
    rfx_number: number;
    display_ref: string;
    rfx_code: string;
    title: string;
    buyer_company: string;
    delivery_location: string;
    payment_terms: string;
    tax_treatment: string;
    fx_rate_usd_inr: string;
    fx_rate_source: string;
    fx_rate_date: string;
    fx_usd_default_amount?: string;
    fx_rate_eur_inr?: string;
    fx_eur_rate_source?: string;
    fx_eur_rate_date?: string;
    fx_eur_default_amount?: string;
    rsc_joint_allowance_mm: string;
    rsc_trim_mm: string;
    rsc_flute_takeup: Record<string, string>;
    status: string;
    approved_at?: string | null;
    questionnaire_locked_at?: string | null;
    questionnaire_locked_by?: string | null;
  };
  stage_status?: {
    setup_done: boolean;
    questionnaire_unlocked: boolean;
    questionnaire_locked: boolean;
    suppliers_unlocked: boolean;
    compare_unlocked: boolean;
    resolve_unlocked: boolean;
    award_unlocked: boolean;
    line_count: number;
    vendor_count: number;
    invites_sent_count: number;
    inbound_emails_count: number;
    responses_received_count: number;
    norm_count: number;
  };
  kpis?: {
    best_qualified_split_base_inr: string | null;
    best_qualified_split_landed_inr: string | null;
    best_qualified_covered_lines: number;
    best_qualified_vendor_codes: string[];
    best_all_split_base_inr: string | null;
    best_all_covered_lines: number;
    total_lines: number;
    mandatory_questions_count: number;
    total_questions_count: number;
    cell_status_counts: {
      stated: number;
      derived: number;
      assumed: number;
      ambiguous: number;
      missing: number;
      buyer_confirmed: number;
      total: number;
    };
  };
  open_issues_count: number;
  pending_revisions_count?: number;
  pending_vendor_approvals_count?: number;
  vendors: ComparisonVendor[];
  awaiting_vendors?: ComparisonVendor[];
  all_invited_vendors?: ComparisonVendor[];
  lines: ComparisonLine[];
  unmatched_rows: {
    id: string;
    vendor_code: string;
    vendor_name: string;
    raw_item_text: string;
    raw_price_str: string;
    raw_currency: string | null;
    raw_unit_basis: string | null;
    match_reason: string;
    original_filename: string;
  }[];
}

export interface CellEvidenceResponse {
  line: {
    id: string;
    line_number: number;
    item_code: string;
    description: string;
    ply: number;
    gsm_label: string;
    print_spec: string;
    annual_qty: string;
    nominal_weight_kg: string | null;
  };
  vendor: { id: string; vendor_code: string; name: string };
  normalized: {
    id: string;
    base_unit_inr: string | null;
    freight_per_piece_inr: string | null;
    landed_ex_tax_inr: string | null;
    sensitivity_low_inr: string | null;
    sensitivity_high_inr: string | null;
    annual_line_spend_inr: string | null;
    freight_basis: string;
    tax_basis: string;
    weight_used_kg: string | null;
    weight_source: string | null;
    conversion_formula: string;
    flags: string[];
    status: CanonicalStatus;
    status_label: string;
  };
  conversion_steps: {
    step_order: number;
    step_name: string;
    formula: string;
    inputs_jsonb: Record<string, string>;
    output_value: string | null;
    output_unit: string;
    note: string;
  }[];
  extracted: Record<string, unknown> | null;
  evidence: {
    id: string;
    source_type: string;
    sheet_name: string | null;
    cell_ref: string | null;
    page_num: number | null;
    verbatim_text: string;
  } | null;
  document: {
    id: string;
    version_num: number;
    original_filename: string;
    file_format: string;
    sha256: string;
    byte_size: number;
    uploaded_at: string;
    download_url: string;
    page_preview_url: string | null;
  } | null;
  versions: {
    id: string;
    version_num: number;
    original_filename: string;
    sha256: string;
    uploaded_at: string;
    is_duplicate_of_version_id: string | null;
  }[];
}
