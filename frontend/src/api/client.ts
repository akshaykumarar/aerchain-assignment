import type { CellEvidenceResponse, ComparisonData } from "../types/comparison";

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
