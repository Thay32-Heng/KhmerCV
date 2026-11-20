import { useState } from "react";
import { ArrowRight, KeyRound, ShieldCheck } from "lucide-react";
import { api, ApiError, writeSession, type Session } from "../api";

/**
 * Sign-in screen for server mode. Accounts are created by an administrator;
 * there is no public self-signup.
 */
export function LoginScreen({
  onSignedIn,
  notice,
}: {
  onSignedIn: (session: Session) => void;
  notice?: string;
}) {
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState(notice ?? "");
  const [busy, setBusy] = useState(false);

  const submit = async (event: React.FormEvent) => {
    event.preventDefault();
    setBusy(true);
    setError("");
    try {
      const result = await api.login(email.trim(), password);
      writeSession({ token: result.token, user: result.user });
      onSignedIn({ token: result.token, user: result.user });
    } catch (caught) {
      setError(
        caught instanceof ApiError
          ? caught.message
          : "The local backend did not answer. Check that it is running.",
      );
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="auth-screen">
      <section className="auth-brand">
        <div className="auth-mark">K</div>
        <h1>
          KhmerCV <span>AI</span>
        </h1>
        <p>
          Turn a volunteer&apos;s Khmer details into a reviewed English CV. Accounts keep every
          candidate record separate.
        </p>
        <ul>
          <li>
            <ShieldCheck size={16} /> One library per volunteer account
          </li>
          <li>
            <KeyRound size={16} /> Invite-only access, administered on this server
          </li>
        </ul>
      </section>
      <section className="auth-panel">
        <form className="auth-card" onSubmit={submit}>
          <span className="eyebrow">STAFF SIGN IN</span>
          <h2>Sign in</h2>
          <p className="auth-sub">
            Use the account an administrator created for you. There is no public sign-up.
          </p>
          <label className="field">
            <span>Email</span>
            <input
              type="email"
              autoComplete="username"
              value={email}
              onChange={(event) => setEmail(event.target.value)}
              placeholder="you@organisation.org"
              required
            />
          </label>
          <label className="field">
            <span>Password</span>
            <input
              type="password"
              autoComplete="current-password"
              value={password}
              onChange={(event) => setPassword(event.target.value)}
              placeholder="At least 8 characters"
              required
            />
          </label>
          {error && (
            <p className="auth-error" role="alert">
              {error}
            </p>
          )}
          <button className="btn btn-primary auth-submit" type="submit" disabled={busy}>
            {busy ? "Signing in…" : "Sign in"}
            {!busy && <ArrowRight size={17} />}
          </button>
          <p className="auth-foot">
            Forgotten the password? Ask an administrator to set a new one. Accounts are stored only
            on this deployment&apos;s database.
          </p>
        </form>
      </section>
    </div>
  );
}
