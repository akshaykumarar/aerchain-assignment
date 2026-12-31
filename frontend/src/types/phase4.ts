import type { CanonicalStatus } from "./comparison";

export interface IssueItem {
  id: string;
  vendor_id: string | null;
  vendor_code: string | null;
  vendor_name: string | null;
  line_id: string | null;
  line_number: number | null;
  item_code: string | null;
  line_description: string | null;
  issue_type: string;
  severity: "blocker" | "material" | "info";
  title: string;
  description: string;
  inr_impact: string | null;
  impact_basis: string;
  status: string;
  created_at: string;
  resolved_at: string | null;
}

export interface IssuesResponse {
  kpis: {
    open_total: number;
    open_blockers: number;
    open_material: number;
    inr_at_stake: string;
  };
  issues: IssueItem[];
}

export interface DecisionLogItem {
  id: string;
  issue_id: string | null;
  issue_title: string | null;
  action_type: string;
  target_table: string;
  previous_value: Record<string, unknown> | null;
  new_value: Record<string, unknown>;
  rationale: string;
  actor: string;
  clarification_email_id: string | null;
  created_at: string;
}

export interface AwardAllocation {
  line_number: number;
  item_code: string;
  description: string;
  qty: string;
  vendor_code: string | null;
  effective_unit_inr: string | null;
  freight_inr: string | null;
  discount_applied: { pct: string; threshold: string; currency: string } | null;
  line_total_inr: string | null;
  status: CanonicalStatus;
  selection_reason: string;
}

export interface AwardScenario {
  scenario_id?: string | null;
  name: string;
  feasible: boolean;
  reason?: string;
  constraints?: {
    qualified_only?: boolean;
    max_vendors?: number | null;
    excluded_vendors?: string[];
    apply_conditional_discounts?: boolean;
    default_freight_assumption_inr_pc?: string | null;
    use_landed_if_known?: boolean;
  };
  total_cost_inr: string;
  covered_lines: number;
  total_lines: number;
  uncovered_lines: number[];
  yoy_savings_inr: string | null;
  yoy_ly_total_inr: string | null;
  yoy_lines_count: number;
  vendor_split: Record<string, { name: string; lines_won: number; total_inr: string; discount_triggered: boolean }>;
  discount_active_codes: string[];
  is_provisional: boolean;
  provisional_reasons: string[];
  exclusions: { vendor_code: string; name: string; reason: string }[];
  assumptions: string[];
  open_material_issues: { id: string; severity: string; title: string }[];
  allocations: AwardAllocation[];
}

export interface FinalAwardRecord {
  scenario_id: string;
  scenario_name: string;
  total_cost_inr: string;
  covered_lines: number;
  total_lines: number;
  is_provisional: boolean;
  provisional_reasons: string[];
  vendor_split: Record<string, { name: string; lines_won: number; total_inr: string }>;
  awarded_at: string | null;
  awarded_by: string;
  award_note: string;
  decision_id: string | null;
  status: string;
}

export interface ScorecardConfig {
  commercial_weight: string;
  technical_weight: string;
  historical_weight: string;
  cost_basis: "tco_if_known" | "landed_if_known" | "base";
  qualified_only: boolean;
  coverage_blend_weight: string;
}

export interface ScorecardPreset {
  key: string;
  label: string;
  commercial_weight: string;
  technical_weight: string;
  historical_weight: string;
}

export interface ScorecardLeaderBrief {
  vendor_code: string;
  vendor_name: string;
  qualification_status: string;
  overall_score: string | null;
  metric: string;
  metric_value: string | null;
  coverage_pct: string | null;
  avg_unit_inr: string | null;
}

export interface ScorecardVendorRow {
  rank: number | null;
  vendor_id: string;
  vendor_code: string;
  vendor_name: string;
  city: string;
  qualification_status: string;
  eligible_for_winner: boolean;
  overall_score: string | null;
  is_provisional_score: boolean;
  pillars_available: string;
  missing_pillars: string[];
  effective_weights: Record<string, string>;
  contributions: Record<string, string>;
  overall_formula: string;
  scoring_note: string;
  commercial: {
    score: string | null;
    status: string;
    price_index: string | null;
    coverage_pct: string | null;
    priced_clean_lines: number;
    total_lines: number;
    missing_lines: number;
    ambiguous_lines: number;
    freight_unknown_lines: number;
    avg_unit_inr: string | null;
    total_quoted_spend_inr: string | null;
    formula: string;
  };
  technical: {
    score: string | null;
    status: string;
    mandatory_passed: number;
    mandatory_total: number;
    proofs_verified: number;
    proofs_total: number;
    optional_passed: number;
    optional_total: number;
    failures: string[];
    warnings: string[];
    formula: string;
  };
  historical: {
    score: string | null;
    status: string;
    org_avg_score: string | null;
    tier: string;
    trend: string;
    trend_delta: string | null;
    scored_notes: number;
    total_notes: number;
    positive_count: number;
    mixed_count: number;
    negative_count: number;
    top_strengths: string[];
    top_watchouts: string[];
    formula: string;
  };
}

export interface VendorScorecardResponse {
  rfx_number: number;
  display_ref: string;
  config: ScorecardConfig;
  presets: ScorecardPreset[];
  total_lines: number;
  vendors_evaluated: number;
  eligible_vendors_count: number;
  leaders: {
    lowest_cost: ScorecardLeaderBrief | null;
    best_technical: ScorecardLeaderBrief | null;
    best_historical: ScorecardLeaderBrief | null;
    best_overall: ScorecardLeaderBrief | null;
  };
  divergence_note: string | null;
  vendors: ScorecardVendorRow[];
}

export interface AwardMemoResponse {
  recommended_scenario: AwardScenario;
  scenarios: AwardScenario[];
  qualification_gate: {
    vendor_code: string;
    name: string;
    qualification_status: string;
    reasons: {
      mandatory_passed?: number;
      mandatory_total?: number;
      failures?: string[];
      warnings?: string[];
    };
  }[];
  is_provisional: boolean;
  provisional_reasons: string[];
  scorecard?: VendorScorecardResponse | null;
  final_award?: FinalAwardRecord | null;
}
