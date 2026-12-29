import type { CellEvidenceResponse, ComparisonData } from "../types/comparison";
import type { AwardMemoResponse, AwardScenario, DecisionLogItem, IssuesResponse } from "../types/phase4";

export interface RfxSummary {
  id: string;
  rfx_code: string;
  title: string;
  buyer_company: string;
  status: string;
  fx_rate_usd_inr: string;
}

export async function fetchRfxList(): Promise<RfxSummary[]> {
  const res = await fetch("/api/rfx");
  if (!res.ok) throw new Error(`Failed to fetch RFx list (${res.status})`);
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
