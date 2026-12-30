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
