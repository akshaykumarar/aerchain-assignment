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
  final_award?: FinalAwardRecord | null;
}
