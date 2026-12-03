import {
  ArrowLeft,
  ArrowRight,
  Banknote,
  BriefcaseBusiness,
  Building2,
  Car,
  ChevronRight,
  Clock,
  Code2,
  FileText,
  Gift,
  Headphones,
  Info,
  Landmark,
  MapPin,
  Megaphone,
  Package,
  Phone,
  Search,
  Settings2,
  Sparkles,
  TrendingUp,
  Users,
  Wrench,
} from "lucide-react";
import { useCallback, useEffect, useMemo, useState } from "react";
import { api, companyFromApi } from "../api";
import companyProfilesRaw from "../data/companyProfiles.json";
import {
  collectJobHardSkills,
  collectJobSoftSkills,
  DATASHEET_BY_ID,
  toEnglishRequirement,
} from "../jobKeywords";
import { companyKey, companyStatusCounts, groupByCompany, jobStatus } from "../companies";
import { mergeDatasheetCatalog } from "../jobs";
import type { Company, JobListing, Language } from "../types";
import { AddCompanyWizard, CompanyAdminPanel } from "./CompanyEditor";
import { CompanyDirectory } from "./CompanyDirectory";
import { CompanyLogo, StatusPill } from "./CompanyUI";
import { Badge, Button, Card, EmptyState, Input, Skeleton } from "./ui";

interface CompanyProfile {
  company: string;
  sheetName: string;
  introduction: string;
  address: string;
  contact: string;
  workingConditions: string;
}

const COMPANY_PROFILES = companyProfilesRaw as Record<string, CompanyProfile>;

type ViewState =
  | { kind: "home" }
  | { kind: "all-categories" }
  | { kind: "category-companies"; category: string }
  | { kind: "all-companies" }
  | { kind: "directory" }
  | {
      kind: "company-detail";
      company: string;
      tab: "jobs" | "about";
      initialCategory?: string;
      selectedJobId?: string;
      returnTo:
        | "home"
        | "all-companies"
        | "directory"
        | { kind: "category-companies"; category: string };
    };

const FEATURED_CATEGORIES = [
  "Sales, Business & Customer Service",
  "IT, CSE & Finance",
  "Logistics, Warehouse & Driver",
  "Marketing, Media & Design",
  "HR & Administration",
  "Engineering, Construction & Technical",
  "Hospitality, F&B & Services",
];

const CATEGORY_KM: Record<string, string> = {
  "Sales, Business & Customer Service": "ផ្នែកលក់ ធុរកិច្ច និងសេវាអតិថិជន",
  "IT, CSE & Finance": "ផ្នែកព័ត៌មានវិទ្យា និងហិរញ្ញវត្ថុ",
  "Logistics, Warehouse & Driver": "ផ្នែកដឹកជញ្ជូន ឃ្លាំង និងអ្នកបើកបរ",
  "Marketing, Media & Design": "ផ្នែកទីផ្សារ ប្រព័ន្ធផ្សព្វផ្សាយ និងរចនា",
  "HR & Administration": "ផ្នែកធនធានមនុស្ស និងរដ្ឋបាល",
  "Engineering, Construction & Technical": "ផ្នែកវិស្វកម្ម សំណង់ និងបច្ចេកទេស",
  "Hospitality, F&B & Services": "ផ្នែកបដិសណ្ឋារកិច្ច ម្ហូបអាហារ និងសេវាកម្ម",
};

const CATEGORY_ICONS: Record<string, typeof BriefcaseBusiness> = {
  "Sales, Business & Customer Service": TrendingUp,
  "IT, CSE & Finance": Code2,
  "Logistics, Warehouse & Driver": Package,
  "Marketing, Media & Design": Megaphone,
  "HR & Administration": Users,
  "Engineering, Construction & Technical": Wrench,
  "Hospitality, F&B & Services": Sparkles,
};

export function CompanyAndJobs({
  listings,
  language,
  loading = false,
  reviewRequired,
  admin,
  onReviewJob,
  onMatchJob,
  onRefresh,
}: {
  listings: JobListing[];
  language: Language;
  /** Backend listings are still loading: show placeholders instead of "none". */
  loading?: boolean;
  reviewRequired: boolean;
  admin: boolean;
  onReviewJob: (job: JobListing) => void;
  onMatchJob: (job: JobListing) => void;
  /** Reload the backend feed after a company or listing was changed. */
  onRefresh?: () => void;
}) {
  const [view, setView] = useState<ViewState>({ kind: "home" });
  const [search, setSearch] = useState("");
  const [companyCategoryFilter, setCompanyCategoryFilter] = useState("All");
  const [companyRows, setCompanyRows] = useState<Company[] | null>(null);
  const [companyRowsLoading, setCompanyRowsLoading] = useState(false);
  const [addingCompany, setAddingCompany] = useState(false);
  const [managingCompany, setManagingCompany] = useState<Company | null>(null);
  const [notice, setNotice] = useState("");
  const isKm = language === "km";
  const catLabel = (name: string) => (isKm ? (CATEGORY_KM[name] ?? name) : name);
  const khmerFont = {
    fontFamily:
      '"Noto Sans Khmer", "Kantumruy Pro", "Battambang", "Siemreap", Inter, system-ui, sans-serif',
  };

  useEffect(() => {
    if (!notice) return;
    const timeout = window.setTimeout(() => setNotice(""), 4000);
    return () => window.clearTimeout(timeout);
  }, [notice]);

  const catalogJobs = useMemo(() => {
    // The bundled catalog is a fallback for an empty feed, never an addition to
    // a real one, and a draft is not an open position yet.
    const merged = mergeDatasheetCatalog(listings, listings.length === 0);
    return merged.filter((job) => jobStatus(job) !== "draft");
  }, [listings]);

  const categories = useMemo(() => {
    const counts = new Map<string, number>();
    for (const job of catalogJobs) {
      const cat = job.category?.trim() || "Other";
      counts.set(cat, (counts.get(cat) ?? 0) + 1);
    }
    const ordered = FEATURED_CATEGORIES.filter((c) => counts.has(c)).map((name) => ({
      name,
      count: counts.get(name) ?? 0,
    }));
    for (const [name, count] of [...counts.entries()].sort((a, b) => b[1] - a[1])) {
      if (!FEATURED_CATEGORIES.includes(name)) {
        ordered.push({ name, count });
      }
    }
    return ordered;
  }, [catalogJobs]);

  const companies = useMemo(() => {
    // One employer, one card: the same company arrives under several spellings
    // (`Co., Ltd` / `Co., Ltd.`, English / bracketed trading name).
    return groupByCompany(catalogJobs)
      .map((group) => {
        const categories = new Set<string>();
        const locations = new Set<string>();
        for (const job of group.jobs) {
          if (job.category) categories.add(job.category);
          if (job.location) locations.add(job.location);
        }
        return { name: group.name, jobs: group.jobs, categories, locations };
      })
      .sort((a, b) => b.jobs.length - a.jobs.length);
  }, [catalogJobs]);

  const filteredSearchJobs = useMemo(() => {
    const q = search.trim().toLowerCase();
    if (!q) return [];
    return catalogJobs.filter(
      (job) =>
        job.title.toLowerCase().includes(q) ||
        job.company.toLowerCase().includes(q) ||
        (job.category ?? "").toLowerCase().includes(q) ||
        job.location.toLowerCase().includes(q),
    );
  }, [catalogJobs, search]);

  const openCompany = (
    companyName: string,
    returnTo:
      | "home"
      | "all-companies"
      | "directory"
      | { kind: "category-companies"; category: string },
    initialCategory = "All",
    selectedJobId?: string,
  ) => {
    setCompanyCategoryFilter(initialCategory);
    setView({
      kind: "company-detail",
      company: companyName,
      tab: "jobs",
      initialCategory,
      selectedJobId,
      returnTo,
    });
  };

  const loadCompanyRows = useCallback(async () => {
    if (!admin) {
      setCompanyRows(null);
      return;
    }
    setCompanyRowsLoading(true);
    try {
      const rows = await api.listCompanies("all", true);
      setCompanyRows(rows.map(companyFromApi));
    } catch {
      // Offline or signed out: the derived rows below still list employers.
      setCompanyRows(null);
    } finally {
      setCompanyRowsLoading(false);
    }
  }, [admin]);

  useEffect(() => {
    if (view.kind === "directory") void loadCompanyRows();
  }, [view, loadCompanyRows]);

  const refreshAll = useCallback(() => {
    onRefresh?.();
    void loadCompanyRows();
  }, [onRefresh, loadCompanyRows]);

  /**
   * The directory's rows. The backend is the source of truth for profiles and
   * draft state; the listing feed is the fallback so the page never goes blank.
   */
  const directoryRows = useMemo<Company[]>(() => {
    if (companyRows) return companyRows;
    return companies.map((group) => {
      const counts = companyStatusCounts(group.jobs);
      const profile = COMPANY_PROFILES[group.name];
      const first = group.jobs.find((job) => job.companyId) ?? group.jobs[0];
      return {
        id: first?.companyId ?? `local:${companyKey(group.name)}`,
        name: group.name,
        canonicalKey: companyKey(group.name),
        introduction: profile?.introduction ?? "",
        address: profile?.address ?? first?.location ?? "",
        contact: profile?.contact ?? "",
        workingConditions: profile?.workingConditions ?? first?.workType ?? "",
        createdAt: first?.updatedAt ?? "",
        updatedAt: first?.updatedAt ?? "",
        archivedAt: null,
        status: counts.live > 0 ? "live" : counts.draft > 0 ? "draft" : "archived",
        totalListings: counts.total,
        liveCount: counts.live,
        draftCount: counts.draft,
        archivedCount: counts.archived,
      };
    });
  }, [companyRows, companies]);

  /** One employer row for a name, from the directory or built from listings. */
  const companyForName = useCallback(
    (name: string): Company => {
      const key = companyKey(name);
      const found = directoryRows.find((row) => companyKey(row.name) === key);
      if (found) return found;
      const jobs = listings.filter((job) => companyKey(job.company) === key);
      const counts = companyStatusCounts(jobs);
      const profile = COMPANY_PROFILES[name];
      return {
        id: jobs.find((job) => job.companyId)?.companyId ?? `local:${key}`,
        name,
        canonicalKey: key,
        introduction: profile?.introduction ?? "",
        address: profile?.address ?? jobs[0]?.location ?? "",
        contact: profile?.contact ?? "",
        workingConditions: profile?.workingConditions ?? jobs[0]?.workType ?? "",
        createdAt: jobs[0]?.updatedAt ?? "",
        updatedAt: jobs[0]?.updatedAt ?? "",
        archivedAt: null,
        status: counts.live > 0 ? "live" : counts.draft > 0 ? "draft" : "archived",
        totalListings: counts.total,
        liveCount: counts.live,
        draftCount: counts.draft,
        archivedCount: counts.archived,
      };
    },
    [directoryRows, listings],
  );

  const overlays = (
    <>
      {managingCompany && (
        <CompanyAdminPanel
          key={managingCompany.id}
          company={managingCompany}
          language={language}
          onClose={() => setManagingCompany(null)}
          onChanged={(message) => {
            setNotice(message);
            refreshAll();
          }}
          onOpenProfile={(name) => {
            setManagingCompany(null);
            openCompany(name, "directory");
          }}
        />
      )}
      {addingCompany && (
        <AddCompanyWizard
          language={language}
          onClose={() => setAddingCompany(false)}
          onSaved={(message) => {
            setAddingCompany(false);
            setNotice(message);
            refreshAll();
          }}
        />
      )}
    </>
  );

  if (loading) {
    return (
      <div
        style={{ display: "grid", gap: "1.25rem" }}
        role="status"
        aria-label="Loading company listings"
      >
        <div style={{ display: "grid", gap: 8 }}>
          <Skeleton width={230} height={26} radius={8} />
          <Skeleton width="min(360px, 80%)" height={12} />
        </div>
        <div className="skeleton-company-grid">
          {Array.from({ length: 6 }).map((_, index) => (
            <div className="card skeleton-company-card" key={`company-skeleton-${index}`}>
              <Skeleton width={46} height={46} radius={12} />
              <Skeleton width="70%" height={13} />
              <Skeleton width="50%" height={10} />
              <Skeleton width="60%" height={10} />
            </div>
          ))}
        </div>
      </div>
    );
  }

  if (view.kind === "all-categories") {
    return (
      <div style={{ display: "grid", gap: "1.25rem" }}>
        <div
          style={{
            display: "flex",
            alignItems: "center",
            justifyContent: "space-between",
            gap: "1rem",
          }}
        >
          <Button variant="ghost" onClick={() => setView({ kind: "home" })}>
            <ArrowLeft size={16} /> {isKm ? "ត្រឡប់ក្រោយ" : "Back"}
          </Button>
          <Badge tone="blue">{categories.length} Categories</Badge>
        </div>

        <Card style={{ padding: "1.5rem" }}>
          <h2 style={{ margin: "0 0 0.35rem" }}>
            {isKm ? "ប្រភេទការងារទាំងអស់" : "All Job Categories"}
          </h2>
          <p style={{ margin: 0, color: "var(--muted)" }}>
            Select a category to see all companies hiring for that field.
          </p>
        </Card>

        <div
          style={{
            display: "grid",
            gridTemplateColumns: "repeat(3, minmax(0, 1fr))",
            gap: "1rem",
          }}
        >
          {categories.map((cat) => {
            const Icon = CATEGORY_ICONS[cat.name] ?? BriefcaseBusiness;
            return (
              <Card
                key={cat.name}
                style={{
                  padding: "1.25rem 1rem",
                  cursor: "pointer",
                  display: "flex",
                  flexDirection: "column",
                  alignItems: "center",
                  textAlign: "center",
                  gap: "0.75rem",
                  position: "relative",
                }}
                onClick={() => setView({ kind: "category-companies", category: cat.name })}
              >
                <span
                  style={{
                    position: "absolute",
                    top: 10,
                    right: 10,
                    fontSize: "0.78rem",
                    fontWeight: 600,
                    padding: "2px 8px",
                    borderRadius: 6,
                    background: "#EFF6FF",
                    color: "#2563EB",
                  }}
                >
                  {cat.count}
                </span>
                <div
                  style={{
                    width: 48,
                    height: 48,
                    borderRadius: 12,
                    background: "#EFF6FF",
                    color: "#2563EB",
                    display: "flex",
                    alignItems: "center",
                    justifyContent: "center",
                    marginTop: 6,
                  }}
                >
                  <Icon size={24} />
                </div>
                <div>
                  <div style={{ fontWeight: 600, fontSize: "0.95rem", ...khmerFont }}>
                    {catLabel(cat.name)}
                  </div>
                  {isKm && CATEGORY_KM[cat.name] && (
                    <div
                      style={{ fontSize: "0.78rem", color: "var(--muted)", marginTop: "0.2rem" }}
                    >
                      {cat.name}
                    </div>
                  )}
                </div>
              </Card>
            );
          })}
        </div>
      </div>
    );
  }

  // Category -> List of Companies offering positions in this category
  if (view.kind === "category-companies") {
    const matchingCompanies = companies
      .map((comp) => ({
        ...comp,
        matchingJobs: comp.jobs.filter((j) => (j.category?.trim() || "Other") === view.category),
      }))
      .filter((comp) => comp.matchingJobs.length > 0)
      .sort((a, b) => b.matchingJobs.length - a.matchingJobs.length);

    const totalPositions = matchingCompanies.reduce((acc, c) => acc + c.matchingJobs.length, 0);

    return (
      <div style={{ display: "grid", gap: "1.25rem" }}>
        <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between" }}>
          <Button variant="ghost" onClick={() => setView({ kind: "home" })}>
            <ArrowLeft size={16} /> {isKm ? "ត្រឡប់ក្រោយ" : "Back"}
          </Button>
          <Badge tone="blue">
            {matchingCompanies.length} companies · {totalPositions} positions
          </Badge>
        </div>

        <Card style={{ padding: "1.5rem", ...khmerFont }}>
          <h2 style={{ margin: "0 0 0.35rem" }}>{catLabel(view.category)}</h2>
          <p style={{ margin: 0, color: "var(--muted)" }}>
            {isKm ? (
              "ជ្រើសរើសក្រុមហ៊ុនខាងក្រោម ដើម្បីមើលព័ត៌មានលម្អិតអំពីការងារ និងក្រុមហ៊ុន។"
            ) : (
              <>
                Choose a company below to view its <strong>Jobs</strong> requirements and{" "}
                <strong>About</strong> details.
              </>
            )}
          </p>
        </Card>

        <div style={{ display: "grid", gap: "0.95rem" }}>
          {matchingCompanies.map((comp) => {
            const profile = COMPANY_PROFILES[comp.name];
            return comp.matchingJobs.map((job) => (
              <Card
                key={job.id}
                style={{
                  padding: "1.25rem",
                  display: "grid",
                  gap: "0.75rem",
                }}
              >
                <div
                  style={{
                    display: "flex",
                    justifyContent: "space-between",
                    alignItems: "flex-start",
                    gap: "1rem",
                  }}
                >
                  <div
                    style={{ flex: 1, minWidth: 0, cursor: "pointer" }}
                    onClick={() =>
                      openCompany(
                        comp.name,
                        { kind: "category-companies", category: view.category },
                        view.category,
                        job.id,
                      )
                    }
                  >
                    <div style={{ fontWeight: 700, fontSize: "1.12rem", color: "var(--ink)" }}>
                      {job.title}
                    </div>
                    <div style={{ fontWeight: 500, color: "var(--ink-2)", marginTop: 2 }}>
                      {comp.name}
                    </div>
                    <div
                      style={{
                        display: "flex",
                        flexWrap: "wrap",
                        gap: "0.9rem",
                        marginTop: "0.5rem",
                        fontSize: "0.88rem",
                        color: "var(--muted)",
                      }}
                    >
                      <span
                        style={{
                          display: "inline-flex",
                          alignItems: "center",
                          gap: 4,
                          color: "#2563EB",
                          fontWeight: 600,
                        }}
                      >
                        <Banknote size={14} /> {job.salary || "Negotiable"}
                      </span>
                      <span>1 Post</span>
                      <span style={{ display: "inline-flex", alignItems: "center", gap: 4 }}>
                        <MapPin size={14} /> {job.location || profile?.address || "Phnom Penh"}
                      </span>
                      <span>{job.workType || "Full-time"}</span>
                    </div>
                  </div>
                  <div
                    style={{ cursor: "pointer" }}
                    onClick={() =>
                      openCompany(
                        comp.name,
                        { kind: "category-companies", category: view.category },
                        view.category,
                        job.id,
                      )
                    }
                  >
                    <CompanyLogo name={comp.name} size={60} />
                  </div>
                </div>

                <ul
                  style={{
                    margin: 0,
                    paddingLeft: "1.2rem",
                    color: "var(--ink-2)",
                    fontSize: "0.9rem",
                    display: "grid",
                    gap: "0.25rem",
                  }}
                >
                  <li>
                    <strong>Benefits:</strong>{" "}
                    {(job.benefits || "Standard labour law benefits & NSSF").slice(0, 120)}
                  </li>
                  {profile?.workingConditions && (
                    <li>
                      <strong>Working Hours:</strong> {profile.workingConditions.slice(0, 120)}
                    </li>
                  )}
                  <li>
                    <strong>Overview:</strong>{" "}
                    {(
                      job.responsibilities ||
                      job.summary ||
                      `Open ${job.title} role at ${comp.name}.`
                    ).slice(0, 140)}
                  </li>
                </ul>

                <div
                  style={{
                    display: "flex",
                    alignItems: "center",
                    justifyContent: "space-between",
                    gap: "0.75rem",
                    flexWrap: "wrap",
                    paddingTop: "0.65rem",
                    borderTop: "1px solid var(--line)",
                  }}
                >
                  <span style={{ fontSize: "0.84rem", color: "var(--muted)" }}>
                    Job Function: <strong>{view.category}</strong> · {comp.matchingJobs.length}{" "}
                    role(s) at this company
                  </span>
                  <div style={{ display: "flex", gap: "0.5rem" }}>
                    <Button
                      variant="ghost"
                      onClick={() =>
                        openCompany(
                          comp.name,
                          { kind: "category-companies", category: view.category },
                          view.category,
                          job.id,
                        )
                      }
                    >
                      Company & Jobs
                    </Button>
                    <Button
                      variant="primary"
                      disabled={reviewRequired && !job.isDemo && !job.requirementsReviewedAt}
                      title={
                        reviewRequired && !job.isDemo && !job.requirementsReviewedAt
                          ? "This job needs an admin review before matching."
                          : undefined
                      }
                      onClick={() => onMatchJob(job)}
                    >
                      <Sparkles size={15} /> Job Matching
                    </Button>
                  </div>
                </div>
              </Card>
            ));
          })}
        </div>
      </div>
    );
  }

  if (view.kind === "directory") {
    return (
      <>
        <CompanyDirectory
          companies={directoryRows}
          loading={companyRowsLoading && companyRows === null}
          language={language}
          admin={admin}
          onBack={() => setView({ kind: "home" })}
          onOpenCompany={(name) => openCompany(name, "directory")}
          onManageCompany={(company) => setManagingCompany(company)}
          onAddCompany={() => setAddingCompany(true)}
        />
        {notice && (
          <p className="company-notice" role="status">
            {notice}
          </p>
        )}
        {overlays}
      </>
    );
  }

  if (view.kind === "all-companies") {
    const q = search.trim().toLowerCase();
    const visibleCompanies = q
      ? companies.filter((c) => c.name.toLowerCase().includes(q))
      : companies;

    return (
      <div style={{ display: "grid", gap: "1.25rem" }}>
        <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between" }}>
          <Button variant="ghost" onClick={() => setView({ kind: "home" })}>
            <ArrowLeft size={16} /> {isKm ? "ត្រឡប់ក្រោយ" : "Back"}
          </Button>
          <Badge tone="blue">{companies.length} Companies</Badge>
        </div>

        <Card style={{ padding: "1.5rem", display: "grid", gap: "0.9rem" }}>
          <div>
            <h2 style={{ margin: "0 0 0.3rem" }}>
              {isKm ? "ស្វែងរកក្រុមហ៊ុនទាំងអស់" : "Discover Companies in Cambodia"}
            </h2>
            <p style={{ margin: 0, color: "var(--muted)" }}>
              Click any company to view its open positions (Jobs tab) and company profile (About
              tab).
            </p>
          </div>
          <div className="search-field">
            <Search />
            <Input
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              placeholder="Search company name..."
            />
          </div>
        </Card>

        <div
          style={{
            display: "grid",
            gridTemplateColumns: "repeat(auto-fill, minmax(290px, 1fr))",
            gap: "1rem",
          }}
        >
          {visibleCompanies.map((comp) => (
            <Card
              key={comp.name}
              style={{
                padding: "1.1rem",
                cursor: "pointer",
                display: "flex",
                alignItems: "center",
                justifyContent: "space-between",
                gap: "0.85rem",
              }}
              onClick={() => openCompany(comp.name, "all-companies", "All", comp.jobs[0]?.id)}
            >
              <div style={{ display: "flex", alignItems: "center", gap: "0.85rem", minWidth: 0 }}>
                <CompanyLogo name={comp.name} size={48} />
                <div style={{ minWidth: 0 }}>
                  <div
                    style={{
                      fontWeight: 600,
                      overflow: "hidden",
                      textOverflow: "ellipsis",
                      whiteSpace: "nowrap",
                    }}
                    title={comp.name}
                  >
                    {comp.name}
                  </div>
                  <small style={{ color: "var(--muted)" }}>Total job: {comp.jobs.length}</small>
                </div>
              </div>
              <ChevronRight size={18} color="var(--muted)" />
            </Card>
          ))}
        </div>
      </div>
    );
  }

  // Company Detail Page with Jobs Tab & About Tab
  if (view.kind === "company-detail") {
    // The directory row is the backend's spelling of the employer; the listing
    // group keeps the longest spelling seen, so match on the canonical key.
    // A company whose only rows are drafts has no public group at all, so the
    // admin still needs a fallback built from its own listings.
    const key = companyKey(view.company);
    const draftJobs = listings.filter((job) => companyKey(job.company) === key);
    const fallbackComp =
      draftJobs.length > 0
        ? {
            name: view.company,
            jobs: draftJobs,
            categories: new Set(draftJobs.map((job) => job.category?.trim() || "Other")),
            locations: new Set(draftJobs.map((job) => job.location).filter(Boolean)),
          }
        : undefined;
    const comp =
      companies.find((c) => c.name === view.company) ??
      companies.find((c) => companyKey(c.name) === key) ??
      fallbackComp;
    if (!comp) {
      return (
        <EmptyState
          icon={<Building2 />}
          title="Company not found"
          text="No listings found for this company."
          action={
            <Button onClick={() => setView({ kind: "home" })}>
              <ArrowLeft size={16} /> Back
            </Button>
          }
        />
      );
    }

    const profile = COMPANY_PROFILES[comp.name];
    const compCategories = ["All", ...comp.categories];
    const visibleJobs =
      companyCategoryFilter === "All"
        ? comp.jobs
        : comp.jobs.filter((j) => (j.category || "Other") === companyCategoryFilter);

    const activeJob =
      visibleJobs.find((j) => j.id === view.selectedJobId) ?? visibleJobs[0] ?? comp.jobs[0];

    const goBack = () => {
      if (view.returnTo === "home") setView({ kind: "home" });
      else if (view.returnTo === "all-companies") setView({ kind: "all-companies" });
      else if (view.returnTo === "directory") setView({ kind: "directory" });
      else setView(view.returnTo);
    };
    const row = companyForName(comp.name);

    return (
      <div style={{ display: "grid", gap: "1.25rem" }}>
        <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between" }}>
          <Button variant="ghost" onClick={goBack}>
            <ArrowLeft size={16} /> {isKm ? "ត្រឡប់ក្រោយ" : "Back"}
          </Button>
          <div style={{ display: "flex", alignItems: "center", gap: "0.5rem" }}>
            <StatusPill status={row.status} />
            <Badge tone="blue">{comp.jobs.length} open positions</Badge>
            {admin && (
              <Button
                variant="secondary"
                icon={<Settings2 size={15} />}
                onClick={() => setManagingCompany(row)}
              >
                Manage listings
              </Button>
            )}
          </div>
        </div>

        {/* Company Header + Jobs / About Tabs */}
        <Card style={{ padding: "1.5rem", display: "grid", gap: "1.1rem" }}>
          <div style={{ display: "flex", alignItems: "center", gap: "1rem", flexWrap: "wrap" }}>
            <CompanyLogo name={comp.name} size={60} />
            <div style={{ flex: 1, minWidth: 220 }}>
              <h2 style={{ margin: "0 0 0.3rem" }}>{comp.name}</h2>
              <div
                style={{
                  display: "flex",
                  gap: "0.75rem",
                  flexWrap: "wrap",
                  color: "var(--muted)",
                  fontSize: "0.9rem",
                }}
              >
                <span style={{ display: "inline-flex", alignItems: "center", gap: 4 }}>
                  <MapPin size={14} />{" "}
                  {profile?.address || [...comp.locations].join(", ") || "Cambodia"}
                </span>
              </div>
            </div>
          </div>

          <div
            style={{
              display: "flex",
              gap: "0.5rem",
              borderTop: "1px solid var(--line)",
              paddingTop: "0.9rem",
            }}
          >
            <Button
              variant={view.tab === "jobs" ? "primary" : "ghost"}
              onClick={() => setView({ ...view, tab: "jobs" })}
            >
              <BriefcaseBusiness size={16} /> {isKm ? "ការងារ" : `Jobs (${comp.jobs.length})`}
            </Button>
            <Button
              variant={view.tab === "about" ? "primary" : "ghost"}
              onClick={() => setView({ ...view, tab: "about" })}
            >
              <Info size={16} /> {isKm ? "អំពីក្រុមហ៊ុន" : "About"}
            </Button>
          </div>
        </Card>

        {view.tab === "about" ? (
          <Card style={{ padding: "1.5rem", display: "grid", gap: "1.25rem" }}>
            <div>
              <h3 style={{ margin: "0 0 0.5rem" }}>{isKm ? "អំពីក្រុមហ៊ុន" : "Who We Are"}</h3>
              <p
                style={{
                  margin: 0,
                  color: "var(--ink-2)",
                  lineHeight: 1.65,
                  whiteSpace: "pre-line",
                }}
              >
                {profile?.introduction ||
                  `${comp.name} is an active employer in Cambodia recruiting across ${
                    [...comp.categories].join(", ") || "multiple roles"
                  }.`}
              </p>
            </div>

            <div
              style={{
                display: "grid",
                gridTemplateColumns: "repeat(auto-fit, minmax(240px, 1fr))",
                gap: "1rem",
                paddingTop: "0.75rem",
                borderTop: "1px solid var(--line)",
              }}
            >
              <div>
                <div
                  style={{
                    display: "flex",
                    alignItems: "center",
                    gap: 6,
                    fontWeight: 600,
                    marginBottom: 4,
                  }}
                >
                  <MapPin size={15} /> Address
                </div>
                <p
                  style={{
                    margin: 0,
                    color: "var(--muted)",
                    fontSize: "0.92rem",
                    whiteSpace: "pre-line",
                  }}
                >
                  {profile?.address || [...comp.locations].join(", ") || "Cambodia"}
                </p>
              </div>

              {profile?.workingConditions && (
                <div>
                  <div
                    style={{
                      display: "flex",
                      alignItems: "center",
                      gap: 6,
                      fontWeight: 600,
                      marginBottom: 4,
                    }}
                  >
                    <Clock size={15} /> Working Conditions
                  </div>
                  <p
                    style={{
                      margin: 0,
                      color: "var(--muted)",
                      fontSize: "0.92rem",
                      whiteSpace: "pre-line",
                    }}
                  >
                    {profile.workingConditions}
                  </p>
                </div>
              )}

              {profile?.contact && (
                <div>
                  <div
                    style={{
                      display: "flex",
                      alignItems: "center",
                      gap: 6,
                      fontWeight: 600,
                      marginBottom: 4,
                    }}
                  >
                    <Phone size={15} /> Recruitment Contact
                  </div>
                  <p
                    style={{
                      margin: 0,
                      color: "var(--muted)",
                      fontSize: "0.92rem",
                      whiteSpace: "pre-line",
                    }}
                  >
                    {profile.contact}
                  </p>
                </div>
              )}
            </div>
          </Card>
        ) : (
          <div style={{ display: "grid", gap: "1.1rem" }}>
            {/* Category Filter Pills inside Company Jobs Tab */}
            {compCategories.length > 2 && (
              <div style={{ display: "flex", gap: "0.5rem", flexWrap: "wrap" }}>
                {compCategories.map((cat) => (
                  <Button
                    key={cat}
                    variant={companyCategoryFilter === cat ? "primary" : "ghost"}
                    onClick={() => setCompanyCategoryFilter(cat)}
                  >
                    {cat}
                  </Button>
                ))}
              </div>
            )}

            <div
              style={{
                display: "grid",
                gridTemplateColumns: "minmax(260px, 1fr) minmax(0, 2fr)",
                gap: "1.15rem",
                alignItems: "start",
              }}
            >
              {/* Left: Position selector list */}
              <div style={{ display: "grid", gap: "0.65rem" }}>
                {visibleJobs.map((job) => {
                  const selected = activeJob?.id === job.id;
                  return (
                    <Card
                      key={job.id}
                      style={{
                        padding: "0.95rem 1.05rem",
                        cursor: "pointer",
                        border: selected ? "2px solid var(--brand, #2563EB)" : undefined,
                        background: selected ? "#EFF6FF" : undefined,
                      }}
                      onClick={() => setView({ ...view, selectedJobId: job.id })}
                    >
                      <div style={{ fontWeight: 600, marginBottom: 4 }}>{job.title}</div>
                      <div style={{ display: "flex", gap: "0.35rem", flexWrap: "wrap" }}>
                        {job.category && <Badge tone="blue">{job.category}</Badge>}
                        <Badge tone="neutral">{job.workType || "Full-time"}</Badge>
                      </div>
                    </Card>
                  );
                })}
              </div>

              {/* Right: Full Job Details (Position, Duty & Responsibility, Qualification, Skills, Salary, Benefit) */}
              {activeJob && (
                <Card style={{ padding: "1.5rem", display: "grid", gap: "1.15rem" }}>
                  <div
                    style={{
                      display: "flex",
                      justifyContent: "space-between",
                      alignItems: "flex-start",
                      gap: "1rem",
                      flexWrap: "wrap",
                    }}
                  >
                    <div>
                      <div
                        style={{
                          display: "flex",
                          gap: "0.45rem",
                          flexWrap: "wrap",
                          marginBottom: 6,
                        }}
                      >
                        {activeJob.category && <Badge tone="blue">{activeJob.category}</Badge>}
                        <Badge tone="neutral">{activeJob.workType || "Full-time"}</Badge>
                        <Badge tone="neutral">{activeJob.location || "Cambodia"}</Badge>
                      </div>
                      <h3 style={{ margin: 0, fontSize: "1.25rem" }}>{activeJob.title}</h3>
                    </div>
                    <div style={{ display: "flex", gap: "0.5rem", flexWrap: "wrap" }}>
                      {reviewRequired && !activeJob.isDemo && (
                        <Badge tone={activeJob.requirementsReviewedAt ? "success" : "warning"}>
                          {activeJob.requirementsReviewedAt ? "Profile reviewed" : "Review needed"}
                        </Badge>
                      )}
                      {admin && !activeJob.isDemo && (
                        <Button variant="secondary" onClick={() => onReviewJob(activeJob)}>
                          {activeJob.requirementsReviewedAt
                            ? "Edit reviewed profile"
                            : "Review requirements"}
                        </Button>
                      )}
                      <Button
                        variant="primary"
                        disabled={
                          reviewRequired && !activeJob.isDemo && !activeJob.requirementsReviewedAt
                        }
                        title={
                          reviewRequired && !activeJob.isDemo && !activeJob.requirementsReviewedAt
                            ? "This job needs an admin review before matching."
                            : undefined
                        }
                        onClick={() => onMatchJob(activeJob)}
                      >
                        <Sparkles size={16} /> {isKm ? "ផ្គូផ្គងការងារ" : "Job Matching"}
                      </Button>
                    </div>
                  </div>

                  {/* Salary & Benefit highlight strip */}
                  <div
                    style={{
                      display: "grid",
                      gridTemplateColumns: "repeat(auto-fit, minmax(200px, 1fr))",
                      gap: "0.85rem",
                      padding: "0.9rem",
                      borderRadius: 10,
                      background: "#F8FAFC",
                      border: "1px solid var(--line)",
                    }}
                  >
                    <div>
                      <div
                        style={{
                          display: "flex",
                          alignItems: "center",
                          gap: 5,
                          fontWeight: 600,
                          fontSize: "0.88rem",
                        }}
                      >
                        <Banknote size={15} /> Salary
                      </div>
                      <div style={{ marginTop: 2 }}>{activeJob.salary || "Negotiable"}</div>
                    </div>
                    <div>
                      <div
                        style={{
                          display: "flex",
                          alignItems: "center",
                          gap: 5,
                          fontWeight: 600,
                          fontSize: "0.88rem",
                        }}
                      >
                        <Gift size={15} /> Benefits
                      </div>
                      <div style={{ marginTop: 2, fontSize: "0.9rem", color: "var(--ink-2)" }}>
                        {activeJob.benefits || "Standard labour law benefits & NSSF"}
                      </div>
                      {profile?.workingConditions && (
                        <div style={{ marginTop: 6, fontSize: "0.84rem", color: "var(--muted)" }}>
                          <strong>Working Hours:</strong> {profile.workingConditions}
                        </div>
                      )}
                    </div>
                  </div>

                  {/* Duty & Responsibility */}
                  <div lang="km" style={{ fontFamily: '"Noto Sans Khmer", var(--font-sans)' }}>
                    <h4 style={{ margin: "0 0 0.4rem" }}>Duty & Responsibility</h4>
                    <p
                      style={{
                        margin: 0,
                        whiteSpace: "pre-line",
                        lineHeight: 1.8,
                        color: "var(--ink-2)",
                      }}
                    >
                      {activeJob.responsibilities ||
                        activeJob.summary ||
                        `Perform core ${activeJob.title} duties at ${activeJob.company}.`}
                    </p>
                  </div>

                  {/* Qualification & Requirements */}
                  <div lang="km" style={{ fontFamily: '"Noto Sans Khmer", var(--font-sans)' }}>
                    <h4 style={{ margin: "0 0 0.4rem" }}>Qualification & Requirements</h4>
                    {activeJob.summary && activeJob.summary !== activeJob.responsibilities && (
                      <p
                        style={{
                          margin: "0 0 0.5rem",
                          whiteSpace: "pre-line",
                          lineHeight: 1.8,
                          color: "var(--ink-2)",
                        }}
                      >
                        {activeJob.summary}
                      </p>
                    )}
                    {DATASHEET_BY_ID.get(activeJob.id)?.requirements?.inferred_note && (
                      <p
                        style={{
                          margin: "0.35rem 0 0",
                          fontSize: "0.82rem",
                          color: "var(--muted)",
                        }}
                      >
                        {DATASHEET_BY_ID.get(activeJob.id)?.requirements?.inferred_note}
                      </p>
                    )}
                  </div>

                  {/* 4 Clear Job Matching Categories below description */}
                  {(() => {
                    const meta = DATASHEET_BY_ID.get(activeJob.id)?.requirements;
                    const hardSkills = collectJobHardSkills(activeJob);
                    const dutyKeywords =
                      activeJob.requirements.duty_keywords &&
                      activeJob.requirements.duty_keywords.length > 0
                        ? activeJob.requirements.duty_keywords
                        : (meta?.duty_keywords ?? []);
                    const softSkills = collectJobSoftSkills(activeJob);
                    const educationFields =
                      activeJob.requirements.education_fields &&
                      activeJob.requirements.education_fields.length > 0
                        ? activeJob.requirements.education_fields
                        : (meta?.education_fields ?? []);

                    const workItems = Array.from(
                      new Set(
                        [...activeJob.requirements.experience, ...hardSkills, ...dutyKeywords].map(
                          toEnglishRequirement,
                        ),
                      ),
                    );

                    return (
                      <div style={{ display: "grid", gap: "0.75rem" }}>
                        {/* Education, Experience & Language summary chips */}
                        <div style={{ display: "flex", flexWrap: "wrap", gap: "0.4rem" }}>
                          {activeJob.requirements.education.map(toEnglishRequirement).map((ed) => (
                            <Badge key={`ed-${ed}`} tone="neutral">
                              Education: {ed}
                            </Badge>
                          ))}
                          {educationFields.map(toEnglishRequirement).map((ef) => (
                            <Badge key={`ef-${ef}`} tone="neutral">
                              Study: {ef}
                            </Badge>
                          ))}
                          {activeJob.requirements.experience.map(toEnglishRequirement).map((ex) => (
                            <Badge key={`ex-${ex}`} tone="neutral">
                              Experience: {ex}
                            </Badge>
                          ))}
                          {activeJob.requirements.languages.map(toEnglishRequirement).map((lg) => (
                            <Badge key={`lg-${lg}`} tone="blue">
                              Language: {lg}
                            </Badge>
                          ))}
                        </div>

                        {/* Work Experience (Hard Skills, Training Course, Role & Duties) */}
                        {workItems.length > 0 && (
                          <div>
                            <h4 style={{ margin: "0 0 0.4rem" }}>
                              Work Experience (Hard Skills, Role & Duties)
                            </h4>
                            <div style={{ display: "flex", flexWrap: "wrap", gap: "0.4rem" }}>
                              {workItems.map((item) => (
                                <Badge key={item} tone="neutral">
                                  {item}
                                </Badge>
                              ))}
                            </div>
                          </div>
                        )}

                        {/* Soft Skills */}
                        {softSkills.length > 0 && (
                          <div>
                            <h4 style={{ margin: "0 0 0.4rem" }}>Soft Skills</h4>
                            <div style={{ display: "flex", flexWrap: "wrap", gap: "0.4rem" }}>
                              {softSkills.map((skill) => (
                                <Badge key={skill} tone="blue">
                                  {skill}
                                </Badge>
                              ))}
                            </div>
                          </div>
                        )}
                      </div>
                    );
                  })()}

                  {activeJob.sourceFile && (
                    <div
                      style={{
                        fontSize: "0.82rem",
                        color: "var(--muted)",
                        display: "flex",
                        alignItems: "center",
                        gap: 6,
                        borderTop: "1px solid var(--line)",
                        paddingTop: "0.75rem",
                      }}
                    >
                      <FileText size={14} /> Source Document: {activeJob.sourceFile}
                    </div>
                  )}
                </Card>
              )}
            </div>
          </div>
        )}
        {notice && (
          <p className="company-notice" role="status">
            {notice}
          </p>
        )}
        {overlays}
      </div>
    );
  }

  // Default Home View (Banner + 3-column Job by category grid + Company job available)
  return (
    <div style={{ display: "grid", gap: "1.5rem", ...khmerFont }}>
      <Card
        style={{
          padding: "1.75rem",
          background: "linear-gradient(135deg, #EFF6FF 0%, #FFFFFF 100%)",
          border: "1px solid #BFDBFE",
          display: "grid",
          gap: "1rem",
        }}
      >
        <div
          style={{
            display: "flex",
            justifyContent: "space-between",
            alignItems: "center",
            flexWrap: "wrap",
            gap: "1rem",
          }}
        >
          <div>
            <h2 style={{ margin: "0 0 0.35rem", fontSize: "1.5rem" }}>
              {isKm ? "ស្វែងរកការងារនៅកម្ពុជា" : "Discover job in Cambodia"}
            </h2>
            <p style={{ margin: 0, color: "var(--muted)" }}>
              {companies.length} companies · {catalogJobs.length} open positions ready for Job
              Matching
            </p>
          </div>
          <div style={{ display: "flex", gap: "0.5rem", flexWrap: "wrap" }}>
            <Button variant="ghost" onClick={() => setView({ kind: "all-categories" })}>
              {isKm ? "ការងារតាមប្រភេទ" : "Job by category"}
            </Button>
            <Button variant="ghost" onClick={() => setView({ kind: "all-companies" })}>
              <Building2 size={16} /> {isKm ? "ការងារតាមក្រុមហ៊ុន" : "Job by company"}
            </Button>
            <Button variant="primary" onClick={() => setView({ kind: "directory" })}>
              <Settings2 size={16} /> {admin ? "Manage companies" : "List All Companies"}
            </Button>
            {admin && (
              <Button variant="secondary" onClick={() => setAddingCompany(true)}>
                Add New Company
              </Button>
            )}
          </div>
        </div>

        <div className="search-field">
          <Search />
          <Input
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            placeholder="Search job title, company, or category..."
          />
        </div>
      </Card>

      {search.trim() !== "" && (
        <div style={{ display: "grid", gap: "0.75rem" }}>
          <h3 style={{ margin: 0 }}>Search Results ({filteredSearchJobs.length})</h3>
          {filteredSearchJobs.length === 0 ? (
            <EmptyState
              icon={<Search />}
              title="No matching jobs"
              text="Try a different job title, company, or category."
            />
          ) : (
            filteredSearchJobs.slice(0, 20).map((job) => (
              <Card
                key={job.id}
                style={{
                  padding: "1rem",
                  display: "flex",
                  alignItems: "center",
                  justifyContent: "space-between",
                  gap: "1rem",
                  flexWrap: "wrap",
                }}
              >
                <div
                  style={{
                    display: "flex",
                    alignItems: "center",
                    gap: "0.85rem",
                    cursor: "pointer",
                    flex: 1,
                  }}
                  onClick={() => openCompany(job.company, "home", job.category || "All", job.id)}
                >
                  <CompanyLogo name={job.company} size={42} />
                  <div>
                    <div style={{ fontWeight: 600 }}>{job.title}</div>
                    <small style={{ color: "var(--muted)" }}>
                      {job.company} · {job.category} · {job.location}
                    </small>
                  </div>
                </div>
                <Button
                  variant="primary"
                  disabled={reviewRequired && !job.isDemo && !job.requirementsReviewedAt}
                  title={
                    reviewRequired && !job.isDemo && !job.requirementsReviewedAt
                      ? "This job needs an admin review before matching."
                      : undefined
                  }
                  onClick={() => onMatchJob(job)}
                >
                  <Sparkles size={15} /> Job Matching
                </Button>
              </Card>
            ))
          )}
        </div>
      )}

      {/* Section 1: Job by category (3-column grid) */}
      <div style={{ display: "grid", gap: "0.9rem" }}>
        <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between" }}>
          <h3 style={{ margin: 0, ...khmerFont }}>{isKm ? "ការងារតាមប្រភេទ" : "Job by category"}</h3>
          <Button variant="ghost" onClick={() => setView({ kind: "all-categories" })}>
            {isKm ? "បង្ហាញបន្ថែម" : "Show more"} <ArrowRight size={15} />
          </Button>
        </div>
        <div
          style={{
            display: "grid",
            gridTemplateColumns: "repeat(3, minmax(0, 1fr))",
            gap: "0.9rem",
          }}
        >
          {categories.map((cat) => {
            const Icon = CATEGORY_ICONS[cat.name] ?? BriefcaseBusiness;
            return (
              <Card
                key={cat.name}
                style={{
                  padding: "1.2rem 1rem",
                  cursor: "pointer",
                  display: "flex",
                  flexDirection: "column",
                  alignItems: "center",
                  textAlign: "center",
                  gap: "0.7rem",
                  position: "relative",
                }}
                onClick={() => setView({ kind: "category-companies", category: cat.name })}
              >
                <span
                  style={{
                    position: "absolute",
                    top: 10,
                    right: 10,
                    fontSize: "0.78rem",
                    fontWeight: 600,
                    padding: "2px 8px",
                    borderRadius: 6,
                    background: "#EFF6FF",
                    color: "#2563EB",
                  }}
                >
                  {cat.count}
                </span>
                <div
                  style={{
                    width: 46,
                    height: 46,
                    borderRadius: 12,
                    background: "#EFF6FF",
                    color: "#2563EB",
                    display: "flex",
                    alignItems: "center",
                    justifyContent: "center",
                    marginTop: 6,
                  }}
                >
                  <Icon size={23} />
                </div>
                <div>
                  <div style={{ fontWeight: 600, fontSize: "0.93rem", ...khmerFont }}>
                    {catLabel(cat.name)}
                  </div>
                  {isKm && CATEGORY_KM[cat.name] && (
                    <div
                      style={{ fontSize: "0.78rem", color: "var(--muted)", marginTop: "0.2rem" }}
                    >
                      {cat.name}
                    </div>
                  )}
                </div>
              </Card>
            );
          })}
        </div>
      </div>

      {/* Section 2: Company job available */}
      <div style={{ display: "grid", gap: "0.9rem", ...khmerFont }}>
        <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between" }}>
          <h3 style={{ margin: 0 }}>{isKm ? "ក្រុមហ៊ុនដែលមានការងារ" : "Company job available"}</h3>
          <Button variant="ghost" onClick={() => setView({ kind: "all-companies" })}>
            {isKm ? "បង្ហាញបន្ថែម" : "Show more"} <ArrowRight size={15} />
          </Button>
        </div>
        <div
          style={{
            display: "grid",
            gridTemplateColumns: "repeat(auto-fill, minmax(300px, 1fr))",
            gap: "0.85rem",
          }}
        >
          {companies.map((comp) => (
            <Card
              key={comp.name}
              style={{
                padding: "1.05rem 1.25rem",
                cursor: "pointer",
                display: "flex",
                alignItems: "center",
                justifyContent: "space-between",
                gap: "1rem",
              }}
              onClick={() => openCompany(comp.name, "home", "All", comp.jobs[0]?.id)}
            >
              <div style={{ display: "flex", alignItems: "center", gap: "1rem", minWidth: 0 }}>
                <CompanyLogo name={comp.name} size={48} />
                <div style={{ minWidth: 0 }}>
                  <div style={{ fontWeight: 600, fontSize: "1.02rem" }}>{comp.name}</div>
                  <small style={{ color: "var(--muted)" }}>Total job: {comp.jobs.length}</small>
                </div>
              </div>
              <ChevronRight size={18} color="var(--muted)" />
            </Card>
          ))}
        </div>
      </div>
      {notice && (
        <p className="company-notice" role="status">
          {notice}
        </p>
      )}
      {overlays}
    </div>
  );
}
