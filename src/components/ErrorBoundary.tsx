import { Component, type ErrorInfo, type ReactNode } from "react";
import { AlertCircle } from "lucide-react";

type Props = {
  children: ReactNode;
  /** What was being drawn, used only in the fallback sentence. */
  label?: string;
};

type State = {
  /** Gated separately from `error` on purpose: `throw null` must still be caught. */
  hasError: boolean;
  error: unknown;
};

/** Whatever was thrown, as two displayable strings. */
function describe(thrown: unknown): { message: string; stack: string } {
  if (thrown instanceof Error) {
    return {
      message: thrown.message || thrown.name || "An unknown error",
      stack: thrown.stack ?? "",
    };
  }
  if (thrown === null || thrown === undefined) {
    return { message: "An empty value was thrown while drawing this part of the page.", stack: "" };
  }
  return { message: String(thrown), stack: "" };
}

/**
 * A render error in React tears down the whole root, which reaches the visitor as
 * a blank window with no message and no way back — and that is exactly how the
 * "click a job, screen goes white" report looked. Catching it here keeps the
 * failure inside the frame that threw and prints the real cause instead.
 *
 * A class is required: `getDerivedStateFromError` has no hook equivalent.
 */
export class ErrorBoundary extends Component<Props, State> {
  state: State = { hasError: false, error: null };

  static getDerivedStateFromError(error: unknown): State {
    // `hasError` is the gate, not the truthiness of `error`: `throw null` and
    // `throw undefined` are legal, and gating on `error` would re-render the
    // throwing subtree forever instead of showing this fallback.
    return { hasError: true, error };
  }

  componentDidCatch(error: Error, info: ErrorInfo) {
    console.error(
      `[KhmerCV] render error${this.props.label ? ` in ${this.props.label}` : ""}`,
      error,
      info.componentStack,
    );
  }

  private reset = () => this.setState({ hasError: false, error: null });

  render() {
    if (!this.state.hasError) return this.props.children;

    const { message, stack } = describe(this.state.error);

    return (
      <div className="empty-state error-boundary" role="alert">
        <div className="empty-icon">
          <AlertCircle size={22} />
        </div>
        <h3>
          {this.props.label
            ? `${this.props.label} could not be drawn.`
            : "This screen could not be drawn."}
        </h3>
        <p>{message} The rest of the page is still usable, and nothing you saved was changed.</p>
        <div className="error-boundary-actions">
          <button className="btn btn-secondary" onClick={this.reset}>
            Try again
          </button>
          <button className="btn btn-primary" onClick={() => window.location.reload()}>
            Reload the page
          </button>
        </div>
        {stack ? (
          <details className="error-boundary-details">
            <summary>Technical details</summary>
            <pre>{stack}</pre>
          </details>
        ) : null}
      </div>
    );
  }
}
