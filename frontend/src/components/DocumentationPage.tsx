import { useEffect, useMemo, useRef, useState } from "react";
import {
  AlertTriangle,
  ArrowLeft,
  ArrowRight,
  Check,
  Copy,
  Info,
  Link2,
  Menu,
  Search,
  Sparkles,
  X,
} from "lucide-react";
import { DOC_GROUPS, DOC_SECTIONS, type DocSection } from "../data/docsContent";
import { StatusBadge } from "./StatusBadge";
import type { CanonicalStatus } from "../types/comparison";

const CANONICAL_STATUSES: CanonicalStatus[] = [
  "stated",
  "derived",
  "assumed",
  "ambiguous",
  "missing",
  "buyer_confirmed",
];

function sectionMatchesQuery(section: DocSection, q: string): boolean {
  if (!q) return true;
  const hay = [
    section.title,
    section.eyebrow,
    section.summary,
    ...section.keywords,
    ...(section.steps?.flatMap((s) => [s.title, s.detail]) || []),
    ...(section.callouts?.flatMap((c) => [c.title, c.body]) || []),
    ...(section.tables?.flatMap((t) => [t.caption || "", ...t.columns, ...t.rows.flat()]) || []),
    ...(section.apis?.flatMap((a) => [a.method, a.path, a.summary, a.notes || "", a.curlExample]) || []),
  ]
    .join(" ")
    .toLowerCase();
  return hay.includes(q);
}

export function DocumentationPage() {
  const [search, setSearch] = useState("");
  const [activeId, setActiveId] = useState<string>(() => {
    const hash = window.location.hash.replace(/^#/, "");
    return DOC_SECTIONS.some((s) => s.id === hash) ? hash : DOC_SECTIONS[0].id;
  });
  const [copiedId, setCopiedId] = useState<string | null>(null);
  const [mobileMenuOpen, setMobileMenuOpen] = useState(false);
  const searchInputRef = useRef<HTMLInputElement | null>(null);

  const normalizedQuery = search.trim().toLowerCase();

  const filteredSections = useMemo(
    () => DOC_SECTIONS.filter((s) => sectionMatchesQuery(s, normalizedQuery)),
    [normalizedQuery]
  );

  // Keyboard shortcuts: "/" focuses search, "Escape" clears search
  useEffect(() => {
    const onKeyDown = (e: KeyboardEvent) => {
      const target = e.target as HTMLElement | null;
      const inInput = target && (target.tagName === "INPUT" || target.tagName === "TEXTAREA");
      if (e.key === "/" && !inInput) {
        e.preventDefault();
        searchInputRef.current?.focus();
      } else if (e.key === "Escape" && inInput && target === searchInputRef.current) {
        setSearch("");
        searchInputRef.current?.blur();
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, []);

  // Scroll directly to URL hash on initial load
  useEffect(() => {
    const hash = window.location.hash.replace(/^#/, "");
    if (!hash) return;
    const el = document.getElementById(hash);
    if (el) {
      window.setTimeout(() => {
        el.scrollIntoView({ behavior: "auto", block: "start" });
      }, 60);
    }
  }, []);

  // Scroll spy via IntersectionObserver
  useEffect(() => {
    if (typeof IntersectionObserver === "undefined") return;
    const els = filteredSections
      .map((s) => document.getElementById(s.id))
      .filter((el): el is HTMLElement => el !== null);
    if (els.length === 0) return;

    const obs = new IntersectionObserver(
      (entries) => {
        const visible = entries
          .filter((en) => en.isIntersecting)
          .sort((a, b) => a.boundingClientRect.top - b.boundingClientRect.top);
        if (visible.length > 0) {
          setActiveId(visible[0].target.id);
        }
      },
      { rootMargin: "-80px 0px -65% 0px", threshold: 0.01 }
    );
    els.forEach((el) => obs.observe(el));
    return () => obs.disconnect();
  }, [filteredSections]);

  const jumpTo = (id: string) => {
    setActiveId(id);
    setMobileMenuOpen(false);
    window.history.replaceState(null, "", `#${id}`);
    const el = document.getElementById(id);
    if (el) el.scrollIntoView({ behavior: "smooth", block: "start" });
  };

  const copyText = async (key: string, text: string) => {
    try {
      if (navigator.clipboard && window.isSecureContext) {
        await navigator.clipboard.writeText(text);
      } else {
        const ta = document.createElement("textarea");
        ta.value = text;
        ta.setAttribute("readonly", "");
        ta.style.position = "fixed";
        ta.style.opacity = "0";
        document.body.appendChild(ta);
        ta.select();
        document.execCommand("copy");
        document.body.removeChild(ta);
      }
      setCopiedId(key);
      window.setTimeout(() => setCopiedId((prev) => (prev === key ? null : prev)), 1800);
    } catch {
      // Clipboard blocked by browser permissions
    }
  };

  const currentIdx = filteredSections.findIndex((s) => s.id === activeId);
  const prevSection = currentIdx > 0 ? filteredSections[currentIdx - 1] : null;
  const nextSection = currentIdx >= 0 && currentIdx < filteredSections.length - 1 ? filteredSections[currentIdx + 1] : null;

  return (
    <div className="docs-layout">
      {/* Mobile Sidebar Toggle */}
      <button
        type="button"
        className="btn-outline docs-mobile-toggle"
        onClick={() => setMobileMenuOpen((p) => !p)}
      >
        <Menu size={13} /> {mobileMenuOpen ? "Hide Sections" : "Browse Sections"} ({filteredSections.length})
      </button>

      {/* Left Sticky Navigation Sidebar */}
      <aside className={`docs-sidebar ${mobileMenuOpen ? "open" : ""}`} aria-label="Documentation navigation">
        <div className="docs-search-box">
          <Search size={13} className="docs-search-icon" aria-hidden="true" />
          <input
            ref={searchInputRef}
            type="text"
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            placeholder="Search steps, APIs, /sudo… (/)"
            aria-label="Search documentation"
          />
          {search && (
            <button
              type="button"
              className="docs-search-clear"
              onClick={() => setSearch("")}
              aria-label="Clear search"
            >
              <X size={12} />
            </button>
          )}
        </div>
        <div className="mono docs-match-meta">
          {filteredSections.length} of {DOC_SECTIONS.length} sections
        </div>

        <nav className="docs-toc">
          {DOC_GROUPS.map((grp) => {
            const items = filteredSections.filter((s) => s.group === grp.key);
            if (items.length === 0) return null;
            return (
              <div key={grp.key} className="docs-toc-group">
                <div className="eyebrow docs-toc-group-label">{grp.label}</div>
                {items.map((item) => (
                  <a
                    key={item.id}
                    href={`#${item.id}`}
                    className={`docs-nav-link ${activeId === item.id ? "active" : ""}`}
                    onClick={(e) => {
                      e.preventDefault();
                      jumpTo(item.id);
                    }}
                  >
                    {item.title}
                  </a>
                ))}
              </div>
            );
          })}
        </nav>
      </aside>

      {/* Right Main Documentation Content */}
      <article className="docs-content">
        {filteredSections.length === 0 ? (
          <div className="section-card" style={{ textAlign: "center", padding: "40px 20px" }}>
            <div className="eyebrow" style={{ color: "var(--body-muted)" }}>No Matching Sections</div>
            <p style={{ fontSize: 13.5, color: "var(--body-muted)", margin: "8px 0 14px" }}>
              Nothing matched <strong>&ldquo;{search}&rdquo;</strong>. Try searching for <code>/sudo</code>, <code>seller</code>, <code>re-quote</code>, <code>currency</code>, or <code>curl</code>.
            </p>
            <button type="button" className="btn-primary" onClick={() => setSearch("")}>
              Reset Search
            </button>
          </div>
        ) : (
          filteredSections.map((sec) => {
            const anchorUrl = `${window.location.origin}/documentation#${sec.id}`;
            return (
              <section key={sec.id} id={sec.id} className="docs-section">
                <div className="eyebrow" style={{ color: "#2e2689" }}>{sec.eyebrow}</div>
                <div className="docs-heading-row">
                  <h2 className="docs-heading">{sec.title}</h2>
                  <button
                    type="button"
                    className="btn-outline docs-copy-btn"
                    title="Copy direct link to section"
                    onClick={() => void copyText(`sec:${sec.id}`, anchorUrl)}
                  >
                    {copiedId === `sec:${sec.id}` ? <Check size={11} /> : <Link2 size={11} />}
                    {copiedId === `sec:${sec.id}` ? "Copied" : "Link"}
                  </button>
                </div>
                <p className="docs-summary">{sec.summary}</p>

                {sec.callouts?.map((c, ci) => (
                  <div key={ci} className={`docs-callout ${c.kind}`}>
                    <div className="docs-callout-title">
                      {c.kind === "important" ? (
                        <AlertTriangle size={13} />
                      ) : c.kind === "tip" ? (
                        <Sparkles size={13} />
                      ) : (
                        <Info size={13} />
                      )}
                      <span>{c.title}</span>
                    </div>
                    <div className="docs-callout-body">{c.body}</div>
                  </div>
                ))}

                {sec.showStatusLegend && (
                  <div className="docs-status-legend">
                    {CANONICAL_STATUSES.map((st) => (
                      <StatusBadge key={st} status={st} />
                    ))}
                  </div>
                )}

                {sec.steps && sec.steps.length > 0 && (
                  <ol className="docs-step-list">
                    {sec.steps.map((st, si) => (
                      <li key={si} className="docs-step-item">
                        <div className="docs-step-num mono">{si + 1}</div>
                        <div>
                          <div className="docs-step-title">{st.title}</div>
                          <div className="docs-step-detail">{st.detail}</div>
                        </div>
                      </li>
                    ))}
                  </ol>
                )}

                {sec.tables?.map((tbl, ti) => (
                  <div key={ti} className="docs-table-wrap">
                    {tbl.caption && <div className="eyebrow docs-subhead">{tbl.caption}</div>}
                    <div className="grid-shell">
                      <table className="comp-grid" style={{ fontSize: 12.5 }}>
                        <thead>
                          <tr>
                            {tbl.columns.map((col) => (
                              <th key={col}>{col}</th>
                            ))}
                          </tr>
                        </thead>
                        <tbody>
                          {tbl.rows.map((row, ri) => (
                            <tr key={ri}>
                              {row.map((cell, ci) => (
                                <td key={ci} className={ci === 0 ? "mono" : undefined}>
                                  {cell}
                                </td>
                              ))}
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    </div>
                  </div>
                ))}

                {sec.apis && sec.apis.length > 0 && (
                  <div className="docs-api-group">
                    <div className="eyebrow docs-subhead">API Endpoints &amp; Trigger Examples ({sec.apis.length})</div>
                    <div className="docs-api-list">
                      {sec.apis.map((api, ai) => {
                        const copyKey = `api:${sec.id}:${ai}`;
                        return (
                          <div key={copyKey} className="docs-api-card">
                            <div className="docs-api-head">
                              <span className={`docs-method-pill ${api.method.toLowerCase()}`}>{api.method}</span>
                              <code className="mono docs-api-path">{api.path}</code>
                            </div>
                            <div className="docs-api-summary">{api.summary}</div>
                            {api.headers && (
                              <div className="mono docs-api-meta">
                                <strong>Headers:</strong> {api.headers}
                              </div>
                            )}
                            {api.bodyExample && (
                              <pre className="mono docs-code-block">{api.bodyExample}</pre>
                            )}
                            <div className="docs-curl-wrap">
                              <pre className="mono docs-code-block dark">{api.curlExample}</pre>
                              <button
                                type="button"
                                className="btn-ghost-dark docs-curl-copy"
                                onClick={() => void copyText(copyKey, api.curlExample)}
                              >
                                {copiedId === copyKey ? <Check size={11} /> : <Copy size={11} />}
                                {copiedId === copyKey ? "Copied" : "Copy curl"}
                              </button>
                            </div>
                            {api.notes && <div className="docs-api-meta">{api.notes}</div>}
                          </div>
                        );
                      })}
                    </div>
                  </div>
                )}

                {sec.relatedIds && sec.relatedIds.length > 0 && (
                  <div className="docs-related">
                    <span className="eyebrow" style={{ color: "var(--body-muted)" }}>Related:</span>
                    {sec.relatedIds.map((rel) => (
                      <a
                        key={rel.id}
                        href={`#${rel.id}`}
                        className="btn-outline"
                        style={{ textDecoration: "none" }}
                        onClick={(e) => {
                          e.preventDefault();
                          jumpTo(rel.id);
                        }}
                      >
                        {rel.label}
                      </a>
                    ))}
                  </div>
                )}
              </section>
            );
          })
        )}

        {filteredSections.length > 1 && (prevSection || nextSection) && (
          <div className="docs-pager">
            <div>
              {prevSection && (
                <button type="button" className="btn-outline" onClick={() => jumpTo(prevSection.id)}>
                  <ArrowLeft size={12} /> {prevSection.title}
                </button>
              )}
            </div>
            <div>
              {nextSection && (
                <button type="button" className="btn-outline" onClick={() => jumpTo(nextSection.id)}>
                  {nextSection.title} <ArrowRight size={12} />
                </button>
              )}
            </div>
          </div>
        )}
      </article>
    </div>
  );
}
