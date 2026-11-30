import {
  Bell,
  BriefcaseBusiness,
  Building2,
  Users,
  ChevronDown,
  FilePlus2,
  Files,
  LayoutDashboard,
  LogOut,
  Menu,
  PanelLeftClose,
  Search,
  Settings,
  Sparkles,
  X,
} from "lucide-react";
import { useEffect, useRef, useState, type ReactNode } from "react";
import { i18n } from "../data";
import { LOCAL_API } from "../env";
import type { Language, Page } from "../types";

const navItems: { id: Page; icon: typeof LayoutDashboard; en: string; km: string }[] = [
  { id: "dashboard", icon: LayoutDashboard, en: "Dashboard", km: "ផ្ទាំងគ្រប់គ្រង" },
  { id: "create", icon: FilePlus2, en: "Create New CV", km: "បង្កើត CV ថ្មី" },
  { id: "cvs", icon: Files, en: "My CVs", km: "CV របស់ខ្ញុំ" },
  { id: "matching", icon: BriefcaseBusiness, en: "Job Matching", km: "ផ្គូផ្គងការងារ" },
  { id: "templates", icon: Sparkles, en: "CV Templates", km: "គំរូ CV" },
  { id: "companies", icon: Building2, en: "Company and Jobs", km: "ក្រុមហ៊ុន និងការងារ" },
  { id: "users", icon: Users, en: "Users", km: "អ្នកប្រើប្រាស់" },
  { id: "settings", icon: Settings, en: "Settings", km: "ការកំណត់" },
];

function initials(name?: string, email?: string): string {
  const source = (name || email || "HV").trim();
  const parts = source.split(/[\s.@_-]+/).filter(Boolean);
  if (parts.length === 0) return "HV";
  if (parts.length === 1) return parts[0].slice(0, 2).toUpperCase();
  return (parts[0][0] + parts[1][0]).toUpperCase();
}

export interface TopbarNotice {
  id: string;
  title: string;
  detail: string;
}

export function AppLayout({
  page,
  language,
  onNavigate,
  onLanguage,
  server,
  admin,
  account,
  notifications,
  onSignOut,
  children,
}: {
  page: Page;
  language: Language;
  onNavigate: (page: Page) => void;
  onLanguage: (language: Language) => void;
  /** Local backend state, shown as a pill in the top bar when server mode is on. */
  server?: { mode: boolean; status: "idle" | "loading" | "ready" | "error" };
  /** Show the account-management entry (administrators only). */
  admin?: boolean;
  /** Signed-in account, when server mode is active. */
  account?: { name: string; email: string; role: string } | null;
  /** Recent library activity, newest first; the bell shows what changed. */
  notifications?: TopbarNotice[];
  onSignOut?: () => void;
  children: ReactNode;
}) {
  const [drawer, setDrawer] = useState(false);
  const [compact, setCompact] = useState(false);
  const [menu, setMenu] = useState<"none" | "bell" | "profile">("none");
  const bellRef = useRef<HTMLButtonElement>(null);
  const profileRef = useRef<HTMLButtonElement>(null);
  const panelRef = useRef<HTMLDivElement>(null);
  const current = navItems.find((item) => item.id === page)!;
  const noticeCount = notifications?.length ?? 0;

  const closeMenu = () => setMenu("none");
  const toggleMenu = (next: "bell" | "profile") =>
    setMenu((open) => (open === next ? "none" : next));

  // The topbar has a backdrop-filter, which makes it the containing block for
  // fixed children — an overlay shade would only cover the header strip. A
  // document-level listener dismisses reliably instead.
  useEffect(() => {
    if (menu === "none") return;
    panelRef.current?.focus();
    const onKey = (event: KeyboardEvent) => {
      if (event.key !== "Escape") return;
      setMenu("none");
      (menu === "bell" ? bellRef : profileRef).current?.focus();
    };
    const onPointer = (event: PointerEvent) => {
      const target = event.target as HTMLElement | null;
      // Clicks inside an anchor are handled by its own button.
      if (target?.closest(".topbar-anchor")) return;
      setMenu("none");
    };
    document.addEventListener("keydown", onKey);
    document.addEventListener("pointerdown", onPointer);
    return () => {
      document.removeEventListener("keydown", onKey);
      document.removeEventListener("pointerdown", onPointer);
    };
  }, [menu]);

  // Navigating away must never leave a panel floating over the new page.
  useEffect(() => setMenu("none"), [page]);

  return (
    <div className={`app-shell ${compact ? "sidebar-compact" : ""}`}>
      {drawer && <div className="drawer-shade" onClick={() => setDrawer(false)} />}
      <aside id="app-navigation" className={`sidebar ${drawer ? "drawer-open" : ""}`}>
        <div className="brand">
          <div className="brand-mark">K</div>
          <div className="brand-copy">
            <strong>
              KhmerCV <span>AI</span>
            </strong>
            <small>HRCC Volunteer Edition</small>
          </div>
          <button
            className="sidebar-close"
            onClick={() => setDrawer(false)}
            aria-label="Close navigation"
          >
            <X />
          </button>
        </div>
        <nav>
          {navItems
            .filter((item) => item.id !== "users" || admin)
            .map((item) => {
              const Icon = item.icon;
              return (
                <button
                  key={item.id}
                  className={page === item.id ? "active" : ""}
                  onClick={() => {
                    onNavigate(item.id);
                    setDrawer(false);
                  }}
                  title={item.en}
                >
                  <Icon size={20} />
                  <span>
                    <b>{language === "km" ? item.km : item.en}</b>
                    <small>{language === "km" ? item.en : item.km}</small>
                  </span>
                </button>
              );
            })}
        </nav>
        <div className="sidebar-footer">
          <div className="volunteer-mini">
            <div className="avatar">{initials(account?.name, account?.email)}</div>
            <span>
              <b>{account?.name || "HRCC Volunteer"}</b>
              <small>
                {account ? (account.role === "admin" ? "Administrator" : account.email) : "អ្នកស្ម័គ្រចិត្ត"}
              </small>
            </span>
          </div>
          {account && onSignOut ? (
            <button title="Sign out" onClick={onSignOut}>
              <LogOut size={19} />
              <span>
                <b>ចាកចេញ</b>
                <small>Sign out</small>
              </span>
            </button>
          ) : null}
        </div>
        <button
          className="collapse-btn"
          onClick={() => setCompact(!compact)}
          aria-label="Collapse sidebar"
        >
          <PanelLeftClose size={17} />
        </button>
      </aside>

      <main className="main-area">
        <header className="topbar">
          <div className="topbar-title">
            <button
              className="mobile-menu"
              onClick={() => setDrawer(true)}
              aria-label="Open navigation"
              aria-controls="app-navigation"
              aria-expanded={drawer}
            >
              <Menu />
            </button>
            <div>
              <h1>{language === "km" ? current.km : current.en}</h1>
              <span>{language === "km" ? current.en : current.km}</span>
            </div>
          </div>
          <div className="topbar-actions">
            {server?.mode && (
              <span
                className={`server-pill server-pill-${server.status}`}
                role="status"
                aria-live="polite"
                title={
                  server.status === "ready"
                    ? "Connected to the backend"
                    : server.status === "error"
                      ? LOCAL_API
                        ? "The local backend is not reachable. Nothing will be saved."
                        : "The server is not reachable. Nothing will be saved."
                      : "Connecting to the backend"
                }
              >
                <i />
                {server.status === "ready"
                  ? LOCAL_API
                    ? "Local server"
                    : "Server"
                  : server.status === "error"
                    ? "Server offline"
                    : "Connecting"}
              </span>
            )}
            {page === "cvs" && (
              <div className="top-search">
                <Search size={17} />
                <span>{i18n[language].search}</span>
              </div>
            )}
            <div className="topbar-anchor">
              <button
                ref={bellRef}
                className={`icon-btn notification ${menu === "bell" ? "is-open" : ""}`}
                aria-label="Notifications"
                aria-haspopup="dialog"
                aria-expanded={menu === "bell"}
                aria-controls="topbar-notifications"
                onClick={() => toggleMenu("bell")}
              >
                <Bell size={20} />
                {noticeCount > 0 && <i />}
              </button>
              {menu === "bell" && (
                <div
                  id="topbar-notifications"
                  ref={panelRef}
                  tabIndex={-1}
                  className="topbar-popover notifications-popover"
                  role="dialog"
                  aria-label="Notifications"
                >
                  <header>
                    <strong>Notifications</strong>
                    <span>{noticeCount > 0 ? `${noticeCount} recent` : "All caught up"}</span>
                  </header>
                  {noticeCount > 0 ? (
                    <ul>
                      {notifications?.map((item) => (
                        <li key={item.id}>
                          <b>{item.title}</b>
                          <small>{item.detail}</small>
                        </li>
                      ))}
                    </ul>
                  ) : (
                    <p className="topbar-popover-empty">
                      No recent activity yet. Saving or archiving a CV shows up here.
                    </p>
                  )}
                </div>
              )}
            </div>
            <div className="language-toggle">
              <button
                className={language === "km" ? "active" : ""}
                onClick={() => onLanguage("km")}
              >
                ខ្មែរ
              </button>
              <button
                className={language === "en" ? "active" : ""}
                onClick={() => onLanguage("en")}
              >
                EN
              </button>
            </div>
            <div className="topbar-anchor">
              <button
                ref={profileRef}
                className={`profile-btn ${menu === "profile" ? "is-open" : ""}`}
                title={account?.email || "Prototype account"}
                aria-haspopup="dialog"
                aria-expanded={menu === "profile"}
                aria-controls="topbar-account"
                onClick={() => toggleMenu("profile")}
              >
                <div className="avatar">{initials(account?.name, account?.email)}</div>
                <span>{account?.name || "HRCC Volunteer"}</span>
                <ChevronDown size={15} />
              </button>
              {menu === "profile" && (
                <div
                  id="topbar-account"
                  ref={panelRef}
                  tabIndex={-1}
                  className="topbar-popover account-popover"
                  role="dialog"
                  aria-label="Account"
                >
                  <header>
                    <div className="avatar">{initials(account?.name, account?.email)}</div>
                    <div>
                      <strong>{account?.name || "HRCC Volunteer"}</strong>
                      <small>{account?.email || "Not signed in"}</small>
                    </div>
                  </header>
                  <p className="topbar-popover-role">
                    <span>
                      {account
                        ? account.role === "admin"
                          ? "Administrator"
                          : "Volunteer"
                        : "Guest"}
                    </span>
                    <small>
                      {server?.mode
                        ? LOCAL_API
                          ? "Local server"
                          : "Hosted server"
                        : "Browser storage"}
                    </small>
                  </p>
                  {account && onSignOut ? (
                    <button
                      className="topbar-popover-action"
                      onClick={() => {
                        closeMenu();
                        onSignOut();
                      }}
                    >
                      <LogOut size={16} />
                      Sign out
                    </button>
                  ) : (
                    <p className="topbar-popover-empty">Sign in to manage this account.</p>
                  )}
                </div>
              )}
            </div>
          </div>
        </header>
        <div className="page-wrap">{children}</div>
      </main>
    </div>
  );
}
