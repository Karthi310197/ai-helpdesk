import { useEffect, useState, type FormEvent } from "react";
import { Navigate } from "react-router-dom";
import { api, type Account, type Role } from "../api";
import { useAuth } from "../auth-context";

const ROLE_LABELS: Record<Role, string> = { user: "User", agent: "Agent", admin: "Admin" };

function RoleOptions() {
  return Object.entries(ROLE_LABELS).map(([value, label]) => (
    <option key={value} value={value}>
      {label}
    </option>
  ));
}

export default function UserList() {
  const { user } = useAuth();
  const isAdmin = user?.role === "admin";
  const [accounts, setAccounts] = useState<Account[] | null>(null);
  const [version, setVersion] = useState(0); // bump to reload the list
  const [search, setSearch] = useState("");
  const [open, setOpen] = useState(false);
  const [name, setName] = useState("");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [role, setRole] = useState<Role>("user");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  useEffect(() => {
    if (!isAdmin) return;
    let cancelled = false;
    api
      .listAccounts()
      .then((result) => {
        if (!cancelled) setAccounts(result);
      })
      .catch((err: unknown) => {
        if (!cancelled) setError(err instanceof Error ? err.message : "Could not load users");
      });
    return () => {
      cancelled = true;
    };
  }, [version, isAdmin]);

  if (!isAdmin) return <Navigate to="/" replace />;

  async function run(action: () => Promise<string>): Promise<boolean> {
    setBusy(true);
    setError(null);
    setNotice(null);
    try {
      setNotice(await action());
      return true;
    } catch (err) {
      setError(err instanceof Error ? err.message : "Something went wrong");
      return false;
    } finally {
      setVersion((v) => v + 1);
      setBusy(false);
    }
  }

  async function create(e: FormEvent) {
    e.preventDefault();
    const ok = await run(async () => {
      await api.createAccount({ name, email, password, role });
      return `Account created for ${email}.`;
    });
    if (!ok) return;
    setName("");
    setEmail("");
    setPassword("");
    setRole("user");
    setOpen(false);
  }

  function change(account: Account, changes: { role?: Role; is_active?: boolean; password?: string }) {
    void run(async () => {
      const result = await api.updateAccount(account.id, changes);
      const moved = result.unassigned_tickets;
      const extra = moved ? ` ${moved} open ticket(s) went back to the queue.` : "";
      return `Updated ${account.name}.${extra}`;
    });
  }

  function resetPassword(account: Account) {
    const next = window.prompt(`New password for ${account.name} (at least 8 characters)`);
    if (next) change(account, { password: next });
  }

  const needle = search.trim().toLowerCase();
  const shown = accounts?.filter((a) => `${a.name} ${a.email}`.toLowerCase().includes(needle));

  return (
    <>
      <div className="row">
        <h1>Users</h1>
        <div className="spacer" />
        <button onClick={() => setOpen((v) => !v)}>{open ? "Cancel" : "Add user"}</button>
      </div>

      {open && (
        <form className="card" onSubmit={create}>
          <div className="grid-2">
            <label>
              Name
              <input value={name} onChange={(e) => setName(e.target.value)} required maxLength={100} />
            </label>
            <label>
              Email
              <input type="email" value={email} onChange={(e) => setEmail(e.target.value)} required />
            </label>
            <label>
              Temporary password
              <input
                type="password"
                autoComplete="new-password"
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                required
                minLength={8}
                maxLength={72}
              />
            </label>
            <label>
              Role
              <select value={role} onChange={(e) => setRole(e.target.value as Role)}>
                <RoleOptions />
              </select>
            </label>
          </div>
          <button type="submit" disabled={busy}>
            Create account
          </button>
        </form>
      )}

      <label className="list-filter">
        Search
        <input value={search} onChange={(e) => setSearch(e.target.value)} placeholder="Name or email" />
      </label>

      {error && <p className="error">{error}</p>}
      {notice && <p className="muted" role="status">{notice}</p>}
      {shown && shown.length === 0 && <p className="muted">No users found.</p>}
      {shown && shown.length > 0 && (
        <div className="table-wrap">
          <table>
            <thead>
              <tr>
                <th>User</th>
                <th>Role</th>
                <th>Account</th>
                <th>Actions</th>
              </tr>
            </thead>
            <tbody>
              {shown.map((a) => {
                const self = a.id === user?.id;
                return (
                  <tr key={a.id}>
                    <td>
                      <span className="ticket-title">{a.name}</span>
                      <div className="ticket-sub">{a.email}</div>
                    </td>
                    <td>
                      <select
                        aria-label={`Role of ${a.name}`}
                        value={a.role}
                        disabled={busy || self}
                        onChange={(e) => change(a, { role: e.target.value as Role })}
                      >
                        <RoleOptions />
                      </select>
                    </td>
                    <td>
                      <span className={`badge ${a.is_active ? "state-resolved" : "state-closed"}`}>
                        {a.is_active ? "Active" : "Disabled"}
                      </span>
                    </td>
                    <td>
                      <div className="row-actions">
                        <button className="secondary" disabled={busy} onClick={() => resetPassword(a)}>
                          Reset password
                        </button>
                        {!self && (
                          <button
                            className="secondary"
                            disabled={busy}
                            onClick={() => change(a, { is_active: !a.is_active })}
                          >
                            {a.is_active ? "Disable" : "Enable"}
                          </button>
                        )}
                      </div>
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      )}
    </>
  );
}
