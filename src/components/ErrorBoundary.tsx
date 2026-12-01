import { Component, type ErrorInfo, type ReactNode } from "react";
import { AlertCircle } from "lucide-react";

type Props = {
  children: ReactNode;
  /** What was being drawn, used only in the fallback sentence. */
  label?: string;
};

type State = { error: Error | null };

/**
 * A render error in React tears down the whole root, which reaches the visitor as
 * a blank window with no message and no way back — and that is exactly how the
 * "click a job, screen goes white" report looked. Catching it here keeps the
 * failure inside the frame that threw and prints the real cause instead.
 *
 * A class is required: `getDerivedStateFromError` has no hook equivalent.
 */
export class ErrorBoundary extends Component<Props, State> {
  state: State = { error: null };

  static getDerivedStateFromError(error: Error): State {
    return { error };
  }

  componentDidCatch(error: Error, info: ErrorInfo) {
    console.error(
      `[KhmerCV] render error${this.props.label ? ` in ${this.props.label}` : ""}`,
      error,
      info.componentStack,
    );
  }

  private reset = () => this.setState({ error: null });

  render() {
    const { error } = this.state;
    if (!error) return this.props.children;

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
        <p>
          {error.message || "An unknown error stopped this part of the page from rendering."} The
          rest of the page is still usable, and nothing you saved was changed.
        </p>
        <div className="error-boundary-actions">
          <button className="btn btn-secondary" onClick={this.reset}>
            Try again
          </button>
          <button className="btn btn-primary" onClick={() => window.location.reload()}>
            Reload the page
          </button>
        </div>
        {error.stack ? (
          <details className="error-boundary-details">
            <summary>Technical details</summary>
            <pre>{error.stack}</pre>
          </details>
        ) : null}
      </div>
    );
  }
}
