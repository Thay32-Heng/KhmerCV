import { useEffect, useState } from "react";
import { KeyRound, Plus, ShieldCheck, UserPlus, Users } from "lucide-react";
import { api, ApiError, type ApiUser } from "../api";
import { Badge, Button, Card, Field, Input, Select, Skeleton } from "./ui";

/**
 * Administrator-only account management. No self-signup: an administrator
 * creates each account and hands over the password out of band.
 */
export function UsersPage({
  currentUserId,
  onSessionRefreshed,
}: {
  currentUserId: string;
  /** Called with a fresh token after an administrator resets their own password. */
  onSessionRefreshed?: (token: string) => void;
}) {
  const [users, setUsers] = useState<ApiUser[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [form, setForm] = useState({
    email: "",
    name: "",
    role: "user" as "user" | "admin",
    password: "",
  });
  const [saving, setSaving] = useState(false);
  const [passwordFor, setPasswordFor] = useState<string | null>(null);
  const [newPassword, setNewPassword] = useState("");
  /** Account waiting for the type-the-email confirmation. */
  const [deleteFor, setDeleteFor] = useState<ApiUser | null>(null);
  const [deleteConfirm, setDeleteConfirm] = useState("");
  /** One role change at a time; two fast ones resolved out of order before. */
  const [roleBusy, setRoleBusy] = useState(false);

  const load = async () => {
    setLoading(true);
    setError("");
    try {
      const result = await api.listUsers();
      setUsers(result.users);
    } catch (caught) {
      setError(
        caught instanceof ApiError ? caught.message : "The account list could not be loaded.",
      );
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    void load();
  }, []);

  const createAccount = async (event: React.FormEvent) => {
    event.preventDefault();
    setSaving(true);
    setError("");
    setNotice("");
    try {
      const result = await api.createUser({
        email: form.email.trim(),
        name: form.name.trim(),
        role: form.role,
        password: form.password,
      });
      setUsers((current) => [result.user, ...current]);
      setNotice(
        `Account created for ${result.user.email}. Share the password with them securely — it is not shown again.`,
      );
      setForm({ email: "", name: "", role: "user", password: "" });
    } catch (caught) {
      setError(caught instanceof ApiError ? caught.message : "The account could not be created.");
    } finally {
      setSaving(false);
    }
  };

  const toggleActive = async (user: ApiUser) => {
    setError("");
    try {
      const result = await api.setUserActive(user.id, !user.is_active);
      setUsers((current) => current.map((item) => (item.id === user.id ? result.user : item)));
    } catch (caught) {
      setError(caught instanceof ApiError ? caught.message : "That change was not saved.");
    }
  };

  const savePassword = async (user: ApiUser) => {
    setError("");
    try {
      const result = await api.setUserPassword(user.id, newPassword);
      setPasswordFor(null);
      setNewPassword("");
      if (result.token) {
        onSessionRefreshed?.(result.token);
        setNotice("Your password was replaced. You are still signed in.");
      } else {
        setNotice(`Password replaced for ${user.email}. Share it with them securely.`);
      }
    } catch (caught) {
      setError(caught instanceof ApiError ? caught.message : "The password was not changed.");
    }
  };

  const changeRole = async (user: ApiUser, role: "admin" | "user") => {
    if (roleBusy || user.id === currentUserId) return;
    setRoleBusy(true);
    setError("");
    setNotice("");
    try {
      const result = await api.setUserRole(user.id, role);
      setUsers((current) => current.map((item) => (item.id === user.id ? result.user : item)));
      setNotice(`${user.email} is now ${role === "admin" ? "an administrator" : "a volunteer"}.`);
    } catch (caught) {
      setError(caught instanceof ApiError ? caught.message : "That role change was not saved.");
    } finally {
      setRoleBusy(false);
    }
  };

  const removeAccount = async () => {
    if (!deleteFor) return;
    if (deleteConfirm.trim().toLowerCase() !== deleteFor.email.trim().toLowerCase()) {
      setError("Type the account's email exactly to confirm the removal.");
      return;
    }
    setError("");
    setNotice("");
    try {
      await api.deleteUser(deleteFor.id);
      setUsers((current) => current.filter((item) => item.id !== deleteFor.id));
      setNotice(
        `${deleteFor.email} was removed. Their CVs are kept as unowned records, visible to administrators.`,
      );
      setDeleteFor(null);
      setDeleteConfirm("");
    } catch (caught) {
      setError(caught instanceof ApiError ? caught.message : "That account was not removed.");
    }
  };

  return (
    <div className="content-page">
      <div className="page-heading">
        <div>
          <span className="eyebrow">ADMINISTRATION</span>
          <h2>
            អ្នកប្រើប្រាស់ <span>/ Users</span>
          </h2>
          <p>
            Create an account for each volunteer. Each account sees only its own CVs; administrators
            can see every record.
          </p>
        </div>
      </div>

      <div className="privacy-strip">
        <ShieldCheck />
        <span>
          <b>No public sign-up.</b> Only an administrator can create accounts. Passwords are stored
          as scrypt hashes and are never shown again after creation.
        </span>
      </div>

      {error && (
        <div className="jobs-error" role="alert">
          {error}
        </div>
      )}
      {notice && (
        <div className="users-notice" role="status">
          {notice}
        </div>
      )}

      <Card>
        <div className="card-title-row">
          <div>
            <h2>
              <UserPlus size={18} /> New account
            </h2>
            <p>Give the volunteer their email and temporary password directly.</p>
          </div>
        </div>
        <form className="users-form" onSubmit={createAccount}>
          <Field label="Email">
            <Input
              type="email"
              required
              value={form.email}
              onChange={(event) => setForm({ ...form, email: event.target.value })}
              placeholder="volunteer@organisation.org"
            />
          </Field>
          <Field label="Display name">
            <Input
              value={form.name}
              onChange={(event) => setForm({ ...form, name: event.target.value })}
              placeholder="Sokha Volunteer"
            />
          </Field>
          <Field label="Role">
            <Select
              value={form.role}
              onChange={(event) =>
                setForm({ ...form, role: event.target.value as "user" | "admin" })
              }
            >
              <option value="user">Volunteer — own CVs only</option>
              <option value="admin">Administrator — all CVs and accounts</option>
            </Select>
          </Field>
          <Field label="Temporary password">
            <Input
              type="password"
              required
              minLength={8}
              value={form.password}
              onChange={(event) => setForm({ ...form, password: event.target.value })}
              placeholder="At least 8 characters"
            />
          </Field>
          <Button type="submit" icon={<Plus size={17} />} loading={saving}>
            Create account
          </Button>
        </form>
      </Card>

      <Card className="users-card">
        <div className="card-title-row">
          <div>
            <h2>
              <Users size={18} /> Accounts
            </h2>
            <p>
              {loading
                ? "Loading…"
                : `${users.length} ${users.length === 1 ? "account" : "accounts"} on this deployment.`}
            </p>
          </div>
        </div>
        <div className="table-scroll">
          <table className="data-table">
            <thead>
              <tr>
                <th>Account</th>
                <th>Role</th>
                <th>Status</th>
                <th>Last sign-in</th>
                <th>Actions</th>
              </tr>
            </thead>
            <tbody>
              {loading &&
                Array.from({ length: 5 }).map((_, index) => (
                  <tr key={`account-skeleton-${index}`}>
                    <td colSpan={5}>
                      <div className="skeleton-person" style={{ gap: 16, flexWrap: "wrap" }}>
                        <Skeleton width={34} height={34} radius={999} />
                        <div className="skeleton-stat-lines" style={{ flex: "1 1 180px" }}>
                          <Skeleton width="55%" height={11} />
                          <Skeleton width="35%" height={9} />
                        </div>
                        <Skeleton width={64} height={22} radius={999} />
                        <Skeleton width={72} height={22} radius={999} />
                        <Skeleton width={86} height={10} />
                        <Skeleton width={118} height={32} radius={9} />
                      </div>
                    </td>
                  </tr>
                ))}
              {!loading &&
                users.map((user) => (
                  <tr key={user.id}>
                    <td>
                      <div className="user-cell">
                        <b>{user.name || user.email}</b>
                        <small>{user.email}</small>
                      </div>
                    </td>
                    <td>
                      <div className="role-cell">
                        <Badge tone={user.role === "admin" ? "success" : "blue"}>
                          {user.role === "admin" ? "ADMIN" : "VOLUNTEER"}
                        </Badge>
                        <Select
                          aria-label={`Role for ${user.email}`}
                          value={user.role}
                          // Your own row is read-only: demoting yourself would
                          // leave this page open with a role the server has
                          // already taken away, until a reload.
                          disabled={roleBusy || user.id === currentUserId}
                          title={
                            user.id === currentUserId
                              ? "Another administrator has to change your own role."
                              : undefined
                          }
                          onChange={(event) =>
                            void changeRole(user, event.target.value === "admin" ? "admin" : "user")
                          }
                        >
                          <option value="user">Volunteer</option>
                          <option value="admin">Administrator</option>
                        </Select>
                      </div>
                    </td>
                    <td>
                      <Badge tone={user.is_active ? "success" : "warning"}>
                        {user.is_active ? "Active" : "Disabled"}
                      </Badge>
                    </td>
                    <td>{user.last_login_at ? formatStamp(user.last_login_at) : "Never"}</td>
                    <td>
                      <div className="row-actions">
                        <Button variant="secondary" onClick={() => toggleActive(user)}>
                          {user.is_active ? "Disable" : "Enable"}
                        </Button>
                        <Button
                          variant="ghost"
                          icon={<KeyRound size={15} />}
                          onClick={() => {
                            setPasswordFor(user.id);
                            setNewPassword("");
                          }}
                        >
                          New password
                        </Button>
                        <Button
                          variant="danger"
                          disabled={user.id === currentUserId}
                          title={
                            user.id === currentUserId
                              ? "You cannot remove your own account."
                              : "Remove this sign-in; their CVs stay."
                          }
                          onClick={() => {
                            setDeleteFor(user);
                            setDeleteConfirm("");
                            setError("");
                          }}
                        >
                          Delete
                        </Button>
                      </div>
                      {passwordFor === user.id && (
                        <div className="password-row">
                          <Input
                            type="password"
                            minLength={8}
                            value={newPassword}
                            onChange={(event) => setNewPassword(event.target.value)}
                            placeholder="New password (8+ characters)"
                          />
                          <Button
                            onClick={() => savePassword(user)}
                            disabled={newPassword.length < 8}
                          >
                            Save
                          </Button>
                          <Button variant="ghost" onClick={() => setPasswordFor(null)}>
                            Cancel
                          </Button>
                        </div>
                      )}
                      {deleteFor?.id === user.id && (
                        <div className="password-row">
                          <Input
                            value={deleteConfirm}
                            onChange={(event) => setDeleteConfirm(event.target.value)}
                            placeholder={`Type ${user.email} to confirm`}
                            aria-label={`Confirm removing ${user.email}`}
                          />
                          <Button
                            variant="secondary"
                            onClick={() => void removeAccount()}
                            disabled={
                              deleteConfirm.trim().toLowerCase() !== user.email.trim().toLowerCase()
                            }
                          >
                            Remove account
                          </Button>
                          <Button
                            variant="ghost"
                            onClick={() => {
                              setDeleteFor(null);
                              setDeleteConfirm("");
                            }}
                          >
                            Cancel
                          </Button>
                        </div>
                      )}
                    </td>
                  </tr>
                ))}
              {!loading && users.length === 0 && (
                <tr>
                  <td colSpan={5}>No accounts yet.</td>
                </tr>
              )}
            </tbody>
          </table>
        </div>
        {currentUserId && (
          <p className="users-foot">
            You are signed in as <b>{users.find((user) => user.id === currentUserId)?.email}</b>.
            Disabling or deleting your own account is blocked.
          </p>
        )}
      </Card>
    </div>
  );
}

function formatStamp(value: string): string {
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return value;
  return date.toLocaleString(undefined, {
    year: "numeric",
    month: "short",
    day: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
  });
}
