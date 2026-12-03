import { ArrowLeft, Building2, Plus, Search, Settings2 } from "lucide-react";
import { useMemo, useState } from "react";
import { companyMatchesStatus } from "../companies";
import type { Company, JobStatus, Language } from "../types";
import { CompanyLogo, StatusCounts, StatusPill } from "./CompanyUI";
import { Badge, Button, Card, EmptyState, Input, Skeleton } from "./ui";

type Filter = "all" | JobStatus;

const FILTER_LABEL: Record<Filter, string> = {
  all: "All",
  live: "LIVE",
  draft: "Drafted",
  archived: "Not in the list",
};

function asCounts(company: Company) {
  return {
    live: company.liveCount,
    draft: company.draftCount,
    archived: company.archivedCount,
    archivedAt: company.archivedAt,
  };
}

/** The management directory: one row per employer, filterable by publish state. */
export function CompanyDirectory({
  companies,
  loading,
  language,
  admin,
  onBack,
  onOpenCompany,
  onManageCompany,
  onAddCompany,
}: {
  companies: Company[];
  loading: boolean;
  language: Language;
  admin: boolean;
  onBack: () => void;
  onOpenCompany: (name: string) => void;
  onManageCompany: (company: Company) => void;
  onAddCompany: () => void;
}) {
  const isKm = language === "km";
  const [filter, setFilter] = useState<Filter>("all");
  const [query, setQuery] = useState("");

  const counts = useMemo(() => {
    const result: Record<Filter, number> = {
      all: companies.length,
      live: 0,
      draft: 0,
      archived: 0,
    };
    for (const company of companies) {
      const source = asCounts(company);
      for (const key of ["live", "draft", "archived"] as const) {
        if (companyMatchesStatus(source, key)) result[key] += 1;
      }
    }
    return result;
  }, [companies]);

  const visible = useMemo(() => {
    const needle = query.trim().toLowerCase();
    return companies.filter((company) => {
      if (!companyMatchesStatus(asCounts(company), filter)) return false;
      if (!needle) return true;
      return (
        company.name.toLowerCase().includes(needle) ||
        company.address.toLowerCase().includes(needle) ||
        company.contact.toLowerCase().includes(needle)
      );
    });
  }, [companies, filter, query]);

  if (loading) {
    return (
      <div style={{ display: "grid", gap: "1rem" }} role="status" aria-label="Loading companies">
        <Skeleton width={240} height={26} radius={8} />
        <Skeleton width="100%" height={64} radius={12} />
        <Skeleton width="100%" height={64} radius={12} />
        <Skeleton width="100%" height={64} radius={12} />
      </div>
    );
  }

  return (
    <div className="company-directory">
      <div className="company-directory-top">
        <Button variant="ghost" onClick={onBack}>
          <ArrowLeft size={16} /> {isKm ? "ត្រឡប់ក្រោយ" : "Back"}
        </Button>
        <div className="company-directory-actions">
          <Badge tone="blue">{companies.length} companies</Badge>
          {admin && (
            <Button variant="primary" icon={<Plus size={16} />} onClick={onAddCompany}>
              Add New Company
            </Button>
          )}
        </div>
      </div>

      <Card className="company-directory-toolbar">
        <div>
          <h2 style={{ margin: "0 0 0.3rem" }}>{isKm ? "ក្រុមហ៊ុនទាំងអស់" : "List All Companies"}</h2>
          <p style={{ margin: 0, color: "var(--muted)" }}>
            Open a company profile, or filter to the positions still drafted, not in the list, or
            live in the backend.
          </p>
        </div>
        <div className="search-field">
          <Search />
          <Input
            value={query}
            onChange={(event) => setQuery(event.target.value)}
            placeholder="Search company, address or contact..."
            aria-label="Search companies"
          />
        </div>
      </Card>

      <div className="status-tabs" role="tablist" aria-label="Filter companies by status">
        {(Object.keys(FILTER_LABEL) as Filter[]).map((key) => (
          <button
            key={key}
            type="button"
            role="tab"
            aria-selected={filter === key}
            className={`status-tab${filter === key ? " is-active" : ""} status-tab-${key}`}
            onClick={() => setFilter(key)}
          >
            {FILTER_LABEL[key]}
            <span className="status-tab-count">{counts[key]}</span>
          </button>
        ))}
      </div>

      {visible.length === 0 ? (
        <EmptyState
          icon={<Building2 />}
          title={companies.length === 0 ? "No companies yet" : "No company matches this filter"}
          text={
            companies.length === 0
              ? "Add the first company and scan its job descriptions."
              : "Change the status tab or clear the search."
          }
          action={
            admin && companies.length === 0 ? (
              <Button variant="primary" icon={<Plus size={16} />} onClick={onAddCompany}>
                Add New Company
              </Button>
            ) : undefined
          }
        />
      ) : (
        <div className="company-directory-list">
          {visible.map((company) => (
            <div className="company-directory-row" key={company.id}>
              <CompanyLogo name={company.name} size={46} />
              <button
                type="button"
                className="company-directory-open"
                onClick={() => onOpenCompany(company.name)}
              >
                <span className="company-directory-name">{company.name}</span>
                <span className="company-directory-meta">
                  {company.address || "Cambodia"} · {company.totalListings} position
                  {company.totalListings === 1 ? "" : "s"}
                  {company.introduction ? ` · ${company.introduction}` : ""}
                </span>
                <StatusCounts
                  live={company.liveCount}
                  draft={company.draftCount}
                  archived={company.archivedCount}
                />
              </button>
              <StatusPill status={company.status} />
              <div className="company-directory-row-actions">
                <Button variant="ghost" onClick={() => onOpenCompany(company.name)}>
                  Profile
                </Button>
                {admin && (
                  <Button
                    variant="secondary"
                    icon={<Settings2 size={15} />}
                    onClick={() => onManageCompany(company)}
                  >
                    Manage
                  </Button>
                )}
              </div>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}
