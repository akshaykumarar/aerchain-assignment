import { Loader2 } from "lucide-react";

/** Compact inline spinner for buttons and headers. */
export function InlineSpinner({
  size = 13,
  color,
}: {
  size?: number;
  color?: string;
}) {
  return <Loader2 size={size} className="spin" color={color} aria-hidden="true" style={{ flexShrink: 0 }} />;
}

/** Clean DESIGN.md-aligned loading banner for async panels, drawers, and chat sessions. */
export function LoadingBanner({
  label,
  detail,
  dark = false,
}: {
  label: string;
  detail?: string;
  dark?: boolean;
}) {
  return (
    <div
      className="section-card"
      role="status"
      aria-live="polite"
      style={{
        display: "flex",
        alignItems: "center",
        gap: 10,
        padding: "14px 16px",
        background: dark ? "#010120" : "#fafafa",
        color: dark ? "#ffffff" : "var(--ink)",
        borderColor: dark ? "var(--hairline-dark)" : "var(--hairline-strong)",
      }}
    >
      <InlineSpinner size={15} color={dark ? "#c8f6f9" : "#2e2689"} />
      <div style={{ minWidth: 0 }}>
        <div className="eyebrow" style={{ color: dark ? "#c8f6f9" : "var(--body-muted)" }}>
          {label}
        </div>
        {detail && (
          <div style={{ fontSize: 12, color: dark ? "rgba(255,255,255,0.75)" : "var(--body-muted)", marginTop: 2 }}>
            {detail}
          </div>
        )}
      </div>
    </div>
  );
}

/** Flat hairline skeleton card placeholder matching DESIGN.md 4px chrome. */
export function SkeletonCard({ rows = 3 }: { rows?: number }) {
  return (
    <div className="section-card" aria-busy="true" aria-label="Loading content" style={{ display: "grid", gap: 10 }}>
      <div className="skeleton-bar" style={{ width: "34%", height: 11 }} />
      {Array.from({ length: rows }).map((_, i) => (
        <div
          key={i}
          className="skeleton-bar"
          style={{
            width: i === rows - 1 ? "62%" : i === 0 ? "88%" : "100%",
            height: i === 0 ? 18 : 12,
          }}
        />
      ))}
    </div>
  );
}

/** Responsive grid of skeleton cards matching RFx dashboard / KPI tiles. */
export function SkeletonGrid({ count = 3, minWidth = 280 }: { count?: number; minWidth?: number }) {
  return (
    <div
      style={{
        display: "grid",
        gridTemplateColumns: `repeat(auto-fill, minmax(${minWidth}px, 1fr))`,
        gap: 12,
      }}
    >
      {Array.from({ length: count }).map((_, i) => (
        <SkeletonCard key={i} rows={3} />
      ))}
    </div>
  );
}

/** Flat hairline skeleton table placeholder matching .comp-grid. */
export function SkeletonTable({ rows = 6, cols = 5 }: { rows?: number; cols?: number }) {
  return (
    <div className="grid-shell" aria-busy="true" aria-label="Loading table">
      <div
        style={{
          display: "grid",
          gridTemplateColumns: `2fr repeat(${Math.max(1, cols - 1)}, 1fr)`,
          gap: 10,
          padding: "12px 14px",
          background: "var(--hairline)",
          borderBottom: "1px solid var(--hairline-strong)",
        }}
      >
        {Array.from({ length: cols }).map((_, i) => (
          <div key={i} className="skeleton-bar" style={{ height: 10, width: i === 0 ? "55%" : "70%" }} />
        ))}
      </div>
      {Array.from({ length: rows }).map((_, r) => (
        <div
          key={r}
          style={{
            display: "grid",
            gridTemplateColumns: `2fr repeat(${Math.max(1, cols - 1)}, 1fr)`,
            gap: 10,
            padding: "12px 14px",
            borderBottom: "1px solid var(--hairline)",
          }}
        >
          {Array.from({ length: cols }).map((_, c) => (
            <div
              key={c}
              className="skeleton-bar"
              style={{
                height: 12,
                width: c === 0 ? "82%" : c % 2 === 0 ? "62%" : "74%",
              }}
            />
          ))}
        </div>
      ))}
    </div>
  );
}
