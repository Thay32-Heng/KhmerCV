import type { JobStatus } from "../types";

const LOGO_PALETTES = [
  { bg: "#EFF6FF", fg: "#1D4ED8", border: "#BFDBFE" },
  { bg: "#ECFDF5", fg: "#047857", border: "#A7F3D0" },
  { bg: "#FFF7ED", fg: "#C2410C", border: "#FED7AA" },
  { bg: "#F5F3FF", fg: "#6D28D9", border: "#DDD6FE" },
  { bg: "#FEF2F2", fg: "#B91C1C", border: "#FECACA" },
  { bg: "#ECFEFF", fg: "#0E7490", border: "#A5F3FC" },
];

export function companyInitials(name: string): string {
  const words = name
    .replace(/\(.*?\)/g, "")
    .split(/[\s.,&/-]+/)
    .filter((w) => w.length > 0 && !/^(co|ltd|plc|inc|group)$/i.test(w));
  if (words.length === 0) return name.slice(0, 2).toUpperCase() || "CO";
  if (words.length === 1) return words[0].slice(0, 2).toUpperCase();
  return (words[0][0] + words[1][0]).toUpperCase();
}

function companyPalette(name: string) {
  let hash = 0;
  for (let i = 0; i < name.length; i += 1) {
    hash = (hash * 31 + name.charCodeAt(i)) >>> 0;
  }
  return LOGO_PALETTES[hash % LOGO_PALETTES.length];
}

export function CompanyLogo({ name, size = 48 }: { name: string; size?: number }) {
  const palette = companyPalette(name);
  return (
    <div
      style={{
        width: size,
        height: size,
        borderRadius: 12,
        backgroundColor: palette.bg,
        color: palette.fg,
        border: `1px solid ${palette.border}`,
        display: "flex",
        alignItems: "center",
        justifyContent: "center",
        fontWeight: 700,
        fontSize: Math.round(size * 0.36),
        flexShrink: 0,
        letterSpacing: "0.02em",
      }}
      aria-hidden="true"
    >
      {companyInitials(name)}
    </div>
  );
}

const STATUS_LABEL: Record<JobStatus, string> = {
  live: "LIVE",
  draft: "Draft",
  archived: "Not in the list",
};

const STATUS_CLASS: Record<JobStatus, string> = {
  live: "status-live",
  draft: "status-draft",
  archived: "status-archived",
};

/** One pill for a job or a company state; both use the same three values. */
export function StatusPill({ status }: { status: JobStatus }) {
  return <span className={`status-pill ${STATUS_CLASS[status]}`}>{STATUS_LABEL[status]}</span>;
}

export function StatusCounts({
  live,
  draft,
  archived,
}: {
  live: number;
  draft: number;
  archived: number;
}) {
  return (
    <span className="status-counts">
      {live > 0 && (
        <span className="status-count status-count-live">
          <b>{live}</b> live
        </span>
      )}
      {draft > 0 && (
        <span className="status-count status-count-draft">
          <b>{draft}</b> draft
        </span>
      )}
      {archived > 0 && (
        <span className="status-count status-count-archived">
          <b>{archived}</b> archived
        </span>
      )}
    </span>
  );
}
