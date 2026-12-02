import type {
  ButtonHTMLAttributes,
  CSSProperties,
  InputHTMLAttributes,
  ReactNode,
  SelectHTMLAttributes,
  TextareaHTMLAttributes,
} from "react";
import { ChevronDown, LoaderCircle, X } from "lucide-react";
import { createPortal } from "react-dom";
import { ALL_OWNERS, UNASSIGNED_OWNER, collectOwnerEmails } from "../candidateSearch";
import { ErrorBoundary } from "./ErrorBoundary";

export function Button({
  children,
  variant = "primary",
  icon,
  loading,
  className = "",
  disabled,
  ...props
}: ButtonHTMLAttributes<HTMLButtonElement> & {
  variant?: "primary" | "secondary" | "ghost" | "danger" | "success";
  icon?: ReactNode;
  loading?: boolean;
}) {
  return (
    <button
      className={`btn btn-${variant} ${className}`}
      // `disabled` is pulled out of props on purpose: spreading props after the
      // attribute would write the caller's value back and re-enable a loading
      // button, which let a double-click start two exports at once.
      disabled={loading || disabled}
      aria-busy={loading || undefined}
      {...props}
    >
      {loading ? <LoaderCircle size={17} className="spin" /> : icon}
      <span>{children}</span>
    </button>
  );
}

/**
 * Neutral placeholder for data that is still loading. Purely decorative: the
 * surrounding block owns the accessible "loading" announcement, so screen
 * readers skip the bars instead of reading a wall of empty spans.
 */
export function Skeleton({
  width = "100%",
  height = 12,
  radius = 6,
  className = "",
}: {
  width?: number | string;
  height?: number | string;
  radius?: number | string;
  className?: string;
}) {
  return (
    <span
      className={`skeleton ${className}`.trim()}
      style={{ width, height, borderRadius: radius }}
      aria-hidden="true"
    />
  );
}

export function Card({
  children,
  className = "",
  onClick,
  style,
}: {
  children: ReactNode;
  className?: string;
  onClick?: () => void;
  style?: CSSProperties;
}) {
  return (
    <section className={`card ${className}`} onClick={onClick} style={style}>
      {children}
    </section>
  );
}

export function Field({
  label,
  hint,
  required,
  error,
  children,
}: {
  label: string;
  hint?: string;
  required?: boolean;
  error?: string;
  children: ReactNode;
}) {
  return (
    <label className="field">
      <span className="field-label">
        {label} {required && <b>*</b>}
      </span>
      {children}
      {hint && <small>{hint}</small>}
      {error && <small className="field-error">{error}</small>}
    </label>
  );
}

export function Input(props: InputHTMLAttributes<HTMLInputElement>) {
  // `className` is written AFTER the spread: spreading last would let the caller's
  // className overwrite the `input` base class, and the control then renders with
  // no height, padding or border at all.
  return <input {...props} className={`input ${props.className ?? ""}`} />;
}

export function Textarea(props: TextareaHTMLAttributes<HTMLTextAreaElement>) {
  return <textarea {...props} className={`input textarea ${props.className ?? ""}`} />;
}

export function Select(props: SelectHTMLAttributes<HTMLSelectElement>) {
  return <select {...props} className={`input ${props.className ?? ""}`} />;
}

/**
 * Owners of record, as one dropdown. Selecting an email scopes every CV list
 * to that owner; `All owners` restores the whole library. Options come from
 * the loaded records, so a volunteer never needs the admin-only user list.
 */
export function OwnerFilter({
  records,
  value,
  onChange,
  className = "",
  ariaLabel = "Filter CVs by owner email",
}: {
  records: readonly { ownerEmail?: string | null }[];
  value: string;
  onChange: (value: string) => void;
  className?: string;
  ariaLabel?: string;
}) {
  const owners = collectOwnerEmails(records);
  const total = records.length;
  // A scope can outlive its last CV (delete the only CV of that owner). Without
  // this option the select shows nothing selected while every list is still
  // filtered to that email — three empty pages and no visible reason.
  const orphanScope =
    value !== "" &&
    value !== ALL_OWNERS &&
    value !== UNASSIGNED_OWNER &&
    !owners.some((owner) => owner.email === value);
  return (
    <div className={`owner-filter ${className}`.trim()}>
      <Select
        aria-label={ariaLabel}
        value={value}
        onChange={(event) => onChange(event.target.value)}
      >
        <option value={ALL_OWNERS}>All owners ({total})</option>
        {orphanScope ? <option value={value}>{value} (no CVs)</option> : null}
        {owners.map((owner) => (
          <option key={owner.email} value={owner.email}>
            {owner.email} ({owner.count})
          </option>
        ))}
        <option value={UNASSIGNED_OWNER}>Unassigned / demo</option>
      </Select>
      <ChevronDown size={15} aria-hidden="true" />
    </div>
  );
}

export function Badge({
  children,
  tone = "neutral",
}: {
  children: ReactNode;
  tone?: "neutral" | "success" | "warning" | "danger" | "blue";
}) {
  return <span className={`badge badge-${tone}`}>{children}</span>;
}

export function Modal({
  title,
  children,
  onClose,
  wide,
  printSolo,
}: {
  title: string;
  children: ReactNode;
  onClose: () => void;
  wide?: boolean;
  /** Mark this dialog as the only thing that may print (the CV export dialog). */
  printSolo?: boolean;
}) {
  // Portalled to <body> so the dialog is a sibling of the app shell. The print
  // stylesheet can then hide every other body child with `display: none`, which
  // is what keeps a one-page CV from printing as four pages: `visibility:
  // hidden` would still leave the dashboard occupying three pages of layout.
  return createPortal(
    <div
      className={`modal-backdrop ${printSolo ? "modal-backdrop-print" : ""}`}
      role="presentation"
      onMouseDown={onClose}
    >
      <section
        className={`modal ${wide ? "modal-wide" : ""}`}
        role="dialog"
        aria-modal="true"
        aria-label={title}
        onMouseDown={(event) => event.stopPropagation()}
      >
        <header className="modal-header">
          <h2>{title}</h2>
          <button className="icon-btn" onClick={onClose} aria-label="Close">
            <X size={20} />
          </button>
        </header>
        {/* A throw inside a dialog used to unmount the portal and leave a white
            window. The boundary keeps the frame, prints the cause, and the
            header's close button still works. */}
        <ErrorBoundary label={title}>{children}</ErrorBoundary>
      </section>
    </div>,
    document.body,
  );
}

export function EmptyState({
  icon,
  title,
  text,
  action,
}: {
  icon: ReactNode;
  title: string;
  text: string;
  action?: ReactNode;
}) {
  return (
    <div className="empty-state">
      <div className="empty-icon">{icon}</div>
      <h3>{title}</h3>
      <p>{text}</p>
      {action}
    </div>
  );
}
