import {
  AlertTriangle,
  Calculator,
  CheckCircle2,
  Flag,
  HelpCircle,
  ShieldCheck,
} from "lucide-react";
import type { CanonicalStatus } from "../types/comparison";

const STATUS_META: Record<CanonicalStatus, { label: string; Icon: typeof CheckCircle2 }> = {
  stated: { label: "Quoted", Icon: CheckCircle2 },
  derived: { label: "Derived", Icon: Calculator },
  assumed: { label: "Assumed", Icon: Flag },
  ambiguous: { label: "Ambiguous", Icon: AlertTriangle },
  missing: { label: "Missing", Icon: HelpCircle },
  buyer_confirmed: { label: "Confirmed", Icon: ShieldCheck },
};

export function StatusBadge({ status }: { status: CanonicalStatus }) {
  const meta = STATUS_META[status] ?? STATUS_META.ambiguous;
  const Icon = meta.Icon;
  return (
    <span className={`status-pill ${status}`} title={`Status: ${meta.label}`}>
      <Icon size={10} strokeWidth={2.2} aria-hidden="true" />
      <span>{meta.label}</span>
    </span>
  );
}
