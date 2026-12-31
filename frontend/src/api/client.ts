import type { CellEvidenceResponse, ComparisonData } from "../types/comparison";
import type { AwardMemoResponse, AwardScenario, DecisionLogItem, IssuesResponse } from "../types/phase4";

export interface RfxSummary {
  id: string;
  rfx_number: number;
  display_ref: string;
  rfx_code: string;
  title: string;
  buyer_company: string;
  category?: string;
  status: string;
  delivery_office_id?: string | null;
  delivery_location?: string;
  buyer_state?: string;
  buyer_country?: string;
  fx_rate_usd_inr: string;
  fx_rate_source?: string;
  fx_rate_date?: string;
  created_at?: string | null;
  updated_at?: string | null;
  line_count?: number;
  vendor_count?: number;
  open_issues_count?: number;
  deleted_at?: string | null;
  deleted_by?: string | null;
  delete_reason?: string | null;
}

export async function fetchRfxList(search?: string): Promise<RfxSummary[]> {
  const qs = search?.trim() ? `?search=${encodeURIComponent(search.trim())}` : "";
  const res = await fetch(`/api/rfx${qs}`);
  if (!res.ok) throw new Error(`Failed to fetch RFx list (${res.status})`);
  return res.json();
}

export async function fetchDeletedRfxList(search?: string): Promise<RfxSummary[]> {
  const qs = search?.trim() ? `?search=${encodeURIComponent(search.trim())}` : "";
  const res = await fetch(`/api/rfx/deleted${qs}`);
  if (!res.ok) throw new Error(`Failed to fetch deleted RFx list (${res.status})`);
  return res.json();
}

export interface OrgProfile {
  id: string;
  legal_name: string;
  short_name: string;
  default_currency: string;
  default_fx_usd_inr?: string;
  default_fx_eur_inr?: string;
  default_cost_of_capital_pct: string;
  default_credit_benchmark_days: number;
  default_payment_terms: string;
  default_tax_treatment: string;
}

export interface OrgOffice {
  id: string;
  office_code: string;
  office_name: string;
  address_line: string;
  city: string;
  state: string;
  country: string;
  postal_code: string;
  gstin: string;
  is_default: boolean;
  is_active: boolean;
  active_rfx_count?: number;
}

export async function fetchOrg(): Promise<{ profile: OrgProfile | null; offices: OrgOffice[] }> {
  const res = await fetch("/api/org");
  if (!res.ok) throw new Error(`Failed to load organization profile (${res.status})`);
  return res.json();
}

export async function createRfx(payload: {
  title: string;
  buyer_company?: string;
  delivery_office_id?: string | null;
  category?: string;
  delivery_location?: string;
  payment_terms?: string;
  buyer_state?: string;
  buyer_country?: string;
  seed_default_questionnaire?: boolean;
  idempotency_key?: string;
}): Promise<RfxSummary> {
  const headers: Record<string, string> = { "Content-Type": "application/json" };
  if (payload.idempotency_key) {
    headers["Idempotency-Key"] = payload.idempotency_key;
  }
  const res = await fetch("/api/rfx", {
    method: "POST",
    headers,
    body: JSON.stringify(payload),
  });
  if (!res.ok) {
    const err = await res.json().catch(() => null);
    throw new Error(err?.detail || `Failed to create RFx (${res.status})`);
  }
  return res.json();
}

export async function softDeleteRfx(
  rfxId: string,
  payload: { password: string; reason: string }
): Promise<{ id: string; rfx_number: number; display_ref: string; deleted_at: string; audit_event_id: string }> {
  const res = await fetch(`/api/rfx/${rfxId}/delete`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  if (!res.ok) {
    const err = await res.json().catch(() => null);
    throw new Error(err?.detail || `Failed to delete RFx (${res.status})`);
  }
  return res.json();
}

export async function restoreRfx(
  rfxId: string,
  reason = ""
): Promise<{ id: string; rfx_number: number; display_ref: string; restored_at: string; audit_event_id: string }> {
  const res = await fetch(`/api/rfx/${rfxId}/restore`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ reason }),
  });
  if (!res.ok) {
    const err = await res.json().catch(() => null);
    throw new Error(err?.detail || `Failed to restore RFx (${res.status})`);
  }
  return res.json();
}

export async function fetchComparison(rfxId: string): Promise<ComparisonData> {
  const res = await fetch(`/api/rfx/${rfxId}/comparison`);
  if (!res.ok) throw new Error(`Failed to load comparison (${res.status})`);
  return res.json();
}

export async function fetchCellEvidence(
  rfxId: string,
  lineId: string,
  vendorId: string
): Promise<CellEvidenceResponse> {
  const params = new URLSearchParams({ line_id: lineId, vendor_id: vendorId });
  const res = await fetch(`/api/rfx/${rfxId}/evidence/cell?${params.toString()}`);
  if (!res.ok) throw new Error(`Failed to load evidence (${res.status})`);
  return res.json();
}

export async function triggerRecalc(rfxId: string): Promise<unknown> {
  const res = await fetch(`/api/rfx/${rfxId}/recalc`, { method: "POST" });
  if (!res.ok) throw new Error(`Recalc failed (${res.status})`);
  return res.json();
}

export async function fetchIssues(rfxId: string): Promise<IssuesResponse> {
  const res = await fetch(`/api/rfx/${rfxId}/issues`);
  if (!res.ok) throw new Error(`Failed to load issues (${res.status})`);
  return res.json();
}

export async function syncIssues(rfxId: string): Promise<unknown> {
  const res = await fetch(`/api/rfx/${rfxId}/issues/sync`, { method: "POST" });
  if (!res.ok) throw new Error(`Failed to sync issues (${res.status})`);
  return res.json();
}

export async function resolveIssue(
  rfxId: string,
  issueId: string,
  payload: {
    action_type: string;
    rationale: string;
    override_type?: string | null;
    override_value?: string | null;
    override_text?: string | null;
    send_stub_email?: boolean;
  }
): Promise<{
  decision_id: string;
  issue_status: string;
  draft_email?: { subject: string; body_text: string } | null;
}> {
  const res = await fetch(`/api/rfx/${rfxId}/issues/${issueId}/resolve`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  if (!res.ok) {
    const err = await res.text();
    throw new Error(err || `Resolve failed (${res.status})`);
  }
  return res.json();
}

export async function fetchDecisions(rfxId: string): Promise<DecisionLogItem[]> {
  const res = await fetch(`/api/rfx/${rfxId}/decisions`);
  if (!res.ok) throw new Error(`Failed to load decisions (${res.status})`);
  return res.json();
}

export interface CurrencyEntry {
  currency: "USD" | "EUR";
  default_amount: string;
  rate_inr: string;
  converted_inr: string;
  rate_source: string;
  effective_date: string;
}

export interface CurrencyConfigResponse {
  rfx_id: string;
  rfx_number: number;
  display_ref: string;
  usd: CurrencyEntry;
  eur: CurrencyEntry;
  history: {
    id: string;
    currency_code: string;
    previous_rate_inr: string | null;
    new_rate_inr: string;
    default_amount: string;
    rate_source: string;
    effective_date: string;
    rationale: string;
    actor: string;
    created_at: string;
  }[];
}

export async function fetchCurrencyConfig(rfxId: string): Promise<CurrencyConfigResponse> {
  const res = await fetch(`/api/rfx/${rfxId}/currency`);
  if (!res.ok) throw new Error(`Failed to fetch currency config (${res.status})`);
  return res.json();
}

export async function saveCurrencyConfig(
  rfxId: string,
  payload: {
    usd_rate_inr: string;
    usd_default_amount: string;
    usd_rate_source: string;
    usd_effective_date: string;
    eur_rate_inr: string;
    eur_default_amount: string;
    eur_rate_source: string;
    eur_effective_date: string;
    rationale?: string;
  }
): Promise<CurrencyConfigResponse> {
  const res = await fetch(`/api/rfx/${rfxId}/currency`, {
    method: "PUT",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  if (!res.ok) {
    const err = await res.json().catch(() => null);
    throw new Error(err?.detail || `Failed to save currency settings (${res.status})`);
  }
  return res.json();
}

export async function updateFxRate(
  rfxId: string,
  payload: { fx_rate_usd_inr: string; fx_rate_source: string; fx_rate_date: string; rationale: string }
): Promise<unknown> {
  const res = await fetch(`/api/rfx/${rfxId}/fx`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  if (!res.ok) throw new Error(`FX update failed (${res.status})`);
  return res.json();
}

export async function fetchAwardMemo(rfxId: string): Promise<AwardMemoResponse> {
  const res = await fetch(`/api/rfx/${rfxId}/award/memo`);
  if (!res.ok) throw new Error(`Failed to load award memo (${res.status})`);
  return res.json();
}

export async function fetchVendorScorecard(
  rfxId: string,
  overrides?: {
    commercial_weight?: number | string;
    technical_weight?: number | string;
    historical_weight?: number | string;
    cost_basis?: "tco_if_known" | "landed_if_known" | "base";
    qualified_only?: boolean;
  }
): Promise<import("../types/phase4").VendorScorecardResponse> {
  const params = new URLSearchParams();
  if (overrides) {
    if (overrides.commercial_weight !== undefined) params.set("commercial_weight", String(overrides.commercial_weight));
    if (overrides.technical_weight !== undefined) params.set("technical_weight", String(overrides.technical_weight));
    if (overrides.historical_weight !== undefined) params.set("historical_weight", String(overrides.historical_weight));
    if (overrides.cost_basis !== undefined) params.set("cost_basis", overrides.cost_basis);
    if (overrides.qualified_only !== undefined) params.set("qualified_only", String(overrides.qualified_only));
  }
  const qs = params.toString() ? `?${params.toString()}` : "";
  const res = await fetch(`/api/rfx/${rfxId}/award/scorecard${qs}`);
  if (!res.ok) {
    const err = await res.json().catch(() => null);
    throw new Error(err?.detail || `Failed to load vendor scorecard (${res.status})`);
  }
  return res.json();
}

export async function saveScorecardConfig(
  rfxId: string,
  payload: {
    commercial_weight: number;
    technical_weight: number;
    historical_weight: number;
    cost_basis: "tco_if_known" | "landed_if_known" | "base";
    qualified_only: boolean;
  }
): Promise<import("../types/phase4").VendorScorecardResponse> {
  const res = await fetch(`/api/rfx/${rfxId}/award/scorecard/config`, {
    method: "PUT",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  if (!res.ok) {
    const err = await res.json().catch(() => null);
    throw new Error(err?.detail || `Failed to save scorecard config (${res.status})`);
  }
  return res.json();
}

export async function runCustomScenario(
  rfxId: string,
  payload: {
    name: string;
    qualified_only: boolean;
    max_vendors: number | null;
    excluded_vendors: string[];
    apply_conditional_discounts: boolean;
    default_freight_assumption_inr_pc: string | null;
    use_landed_if_known: boolean;
  }
): Promise<AwardScenario> {
  const res = await fetch(`/api/rfx/${rfxId}/award/scenario`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  if (!res.ok) throw new Error(`Scenario failed (${res.status})`);
  return res.json();
}

export async function finalizeAward(
  rfxId: string,
  payload: {
    name: string;
    qualified_only: boolean;
    max_vendors: number | null;
    excluded_vendors: string[];
    apply_conditional_discounts: boolean;
    default_freight_assumption_inr_pc: string | null;
    use_landed_if_known: boolean;
    rationale: string;
    approved_by: string;
    acknowledge_provisional: boolean;
  }
): Promise<import("../types/phase4").FinalAwardRecord> {
  const res = await fetch(`/api/rfx/${rfxId}/award/finalize`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  if (!res.ok) {
    const err = await res.json().catch(() => null);
    throw new Error(err?.detail || `Finalize award failed (${res.status})`);
  }
  return res.json();
}

export type RandomRfxSpendBand = "small_25l_1cr" | "mid_1cr_4cr" | "large_4cr_10cr";

export type RandomRfxThemeKey =
  | "random"
  | "cold_chain_dairy"
  | "ecommerce_d2c"
  | "pharma_export"
  | "automotive_ckd"
  | "craft_beverage"
  | "consumer_electronics"
  | "agro_export"
  | "personal_care_retail";

export interface RandomRfxOptions {
  theme: RandomRfxThemeKey;
  custom_hint?: string;
  line_count: number;
  spend_band: RandomRfxSpendBand;
  delivery_office_id?: string | null;
  include_tailored_questionnaire: boolean;
  include_historical_benchmarks: boolean;
}

export interface RandomRfxPreviewLine {
  line_number: number;
  item_code: string;
  description: string;
  product_context: string;
  item_kind?: "corrugated_box" | "twine_or_strap" | "film_or_tape" | "consumable";
  ply: 3 | 5 | 7 | null;
  length_mm: string | null;
  width_mm: string | null;
  height_mm: string | null;
  thickness_mm?: string | null;
  dimension_spec?: string;
  flute_type: string;
  liner_gsms: number[];
  flute_gsms: number[];
  flute_codes: string[];
  gsm_label: string;
  print_spec: string;
  is_printed: boolean;
  is_die_cut: boolean;
  nominal_weight_kg: string | null;
  rsc_estimated_weight_kg: string | null;
  weight_source: "nominal" | "rsc_derived" | "not_applicable";
  annual_qty: string;
  uom: string;
  benchmark_inr_per_piece: string;
  benchmark_annual_spend_inr: string;
  category_tags: string[];
  notes: string;
}

export interface RandomRfxPreviewQuestion {
  q_num: number;
  category: string;
  question_text: string;
  is_mandatory: boolean;
  requires_attachment: boolean;
  required_cert_type: string | null;
  expected_answer_type: "yes_no" | "text" | "number_days" | string;
  source: "org_default" | "scenario_ai";
}

export interface RandomRfxPreview {
  theme_key: string;
  theme_label: string;
  theme_summary: string;
  model_id: string;
  title: string;
  category: string;
  description: string;
  buyer_company: string;
  buyer_contact: string;
  buyer_email: string;
  delivery_office_id: string | null;
  delivery_office_label: string;
  delivery_location: string;
  buyer_state: string;
  buyer_country: string;
  incoterm_freight_basis: string;
  tax_treatment: string;
  payment_terms: string;
  validity_days: number;
  contract_duration_months: number;
  spend_band: RandomRfxSpendBand;
  estimated_annual_spend_inr: string;
  ply_mix: Record<string, number>;
  missing_weight_count: number;
  include_tailored_questionnaire: boolean;
  include_historical_benchmarks: boolean;
  lines: RandomRfxPreviewLine[];
  questions: RandomRfxPreviewQuestion[];
  warnings: string[];
}

export interface RandomRfxCommitResponse extends RfxSummary {
  estimated_annual_spend_inr: string;
  benchmark_document_version_id: string | null;
  questions_count: number;
  missing_weight_count: number;
}

export async function generateRandomRfxPreview(options: RandomRfxOptions): Promise<RandomRfxPreview> {
  const res = await fetch("/api/rfx/generate-preview", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(options),
  });
  if (!res.ok) {
    const err = await res.json().catch(() => null);
    throw new Error(err?.detail || `Failed to generate RFx preview (${res.status})`);
  }
  return res.json();
}

export async function commitRandomRfx(payload: {
  title: string;
  category: string;
  description: string;
  buyer_contact: string;
  buyer_email: string;
  delivery_office_id: string | null;
  incoterm_freight_basis: string;
  tax_treatment: string;
  payment_terms: string;
  validity_days: number | null;
  contract_duration_months: number | null;
  theme_key: string;
  theme_label: string;
  model_id: string;
  include_historical_benchmarks: boolean;
  lines: {
    item_code: string;
    description: string;
    item_kind?: "corrugated_box" | "twine_or_strap" | "film_or_tape" | "consumable";
    ply: 3 | 5 | 7 | null;
    length_mm: string | null;
    width_mm: string | null;
    height_mm: string | null;
    thickness_mm?: string | null;
    dimension_spec?: string;
    flute_type: string;
    liner_gsms: number[];
    flute_gsms: number[];
    flute_codes: string[];
    print_spec: string;
    is_printed: boolean;
    is_die_cut: boolean;
    has_nominal_weight: boolean;
    nominal_weight_kg: string | null;
    annual_qty: string;
    uom: string;
    notes: string;
  }[];
  questions: {
    category: string;
    question_text: string;
    is_mandatory: boolean;
    requires_attachment: boolean;
    required_cert_type: string | null;
    expected_answer_type: string;
  }[];
  idempotency_key: string;
}): Promise<RandomRfxCommitResponse> {
  const res = await fetch("/api/rfx/generate-commit", {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      "Idempotency-Key": payload.idempotency_key,
    },
    body: JSON.stringify(payload),
  });
  if (!res.ok) {
    const err = await res.json().catch(() => null);
    throw new Error(err?.detail || `Failed to create generated RFx (${res.status})`);
  }
  return res.json();
}
