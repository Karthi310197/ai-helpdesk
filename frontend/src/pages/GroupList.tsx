import { useEffect, useState, type FormEvent } from "react";
import { Navigate } from "react-router-dom";
import { api, type Group, type User } from "../api";
import { useAuth } from "../auth-context";

export default function GroupList() {
  const { user } = useAuth();
  const isAdmin = user?.role === "admin";
  const [groups, setGroups] = useState<Group[] | null>(null);
  const [staff, setStaff] = useState<User[]>([]);
  const [version, setVersion] = useState(0); // bump to reload the list
  const [editing, setEditing] = useState<number | "new" | null>(null);
  const [name, setName] = useState("");
  const [description, setDescription] = useState("");
  const [members, setMembers] = useState<number[]>([]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!isAdmin) return;
    let cancelled = false;
    Promise.all([api.listGroups(), api.listUsers()])
      .then(([groupList, users]) => {
        if (cancelled) return;
        setGroups(groupList);
        setStaff(users.filter((u) => u.role !== "user"));
      })
      .catch((err: unknown) => {
        if (!cancelled) setError(err instanceof Error ? err.message : "Could not load groups");
      });
    return () => {
      cancelled = true;
    };
  }, [version, isAdmin]);

  if (!isAdmin) return <Navigate to="/" replace />;

  function edit(group: Group | null) {
    setEditing(group ? group.id : "new");
    setName(group?.name ?? "");
    setDescription(group?.description ?? "");
    setMembers(group?.members.map((m) => m.id) ?? []);
    setError(null);
  }

  async function run(action: () => Promise<unknown>) {
    setBusy(true);
    setError(null);
    try {
      await action();
      setEditing(null);
      setVersion((v) => v + 1);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Something went wrong");
    } finally {
      setBusy(false);
    }
  }

  function save(e: FormEvent) {
    e.preventDefault();
    const input = { name, description, member_ids: members };
    void run(() =>
      editing === "new" || editing === null
        ? api.createGroup(input)
        : api.updateGroup(editing, input),
    );
  }

  function remove(group: Group) {
    if (window.confirm(`Delete ${group.name}? Its tickets stay, without a group.`)) {
      void run(() => api.deleteGroup(group.id));
    }
  }

  return (
    <>
      <div className="row">
        <h1>Assignment groups</h1>
        <div className="spacer" />
        <button onClick={() => (editing === null ? edit(null) : setEditing(null))}>
          {editing === null ? "New group" : "Cancel"}
        </button>
      </div>

      {editing !== null && (
        <form className="card" onSubmit={save}>
          <div className="grid-2">
            <label>
              Name
              <input value={name} onChange={(e) => setName(e.target.value)} required minLength={2} maxLength={80} />
            </label>
            <label>
              Description
              <input value={description} onChange={(e) => setDescription(e.target.value)} maxLength={200} />
            </label>
          </div>
          <fieldset className="checks">
            <legend>Members</legend>
            {staff.map((u) => (
              <label key={u.id}>
                <input
                  type="checkbox"
                  checked={members.includes(u.id)}
                  onChange={(e) =>
                    setMembers((current) =>
                      e.target.checked ? [...current, u.id] : current.filter((id) => id !== u.id),
                    )
                  }
                />
                {u.name} ({u.role})
              </label>
            ))}
          </fieldset>
          <button type="submit" disabled={busy}>
            Save group
          </button>
        </form>
      )}

      {error && <p className="error">{error}</p>}
      {groups && groups.length === 0 && (
        <p className="muted">No groups yet. Create one, such as Network or Desktop.</p>
      )}
      {groups && groups.length > 0 && (
        <div className="table-wrap">
          <table>
            <thead>
              <tr>
                <th>Group</th>
                <th>Members</th>
                <th>Actions</th>
              </tr>
            </thead>
            <tbody>
              {groups.map((g) => (
                <tr key={g.id}>
                  <td>
                    <span className="ticket-title">{g.name}</span>
                    {g.description && <div className="ticket-sub">{g.description}</div>}
                  </td>
                  <td>{g.members.map((m) => m.name).join(", ") || <span className="muted">None</span>}</td>
                  <td>
                    <div className="row-actions">
                      <button className="secondary" disabled={busy} onClick={() => edit(g)}>
                        Edit
                      </button>
                      <button className="secondary" disabled={busy} onClick={() => remove(g)}>
                        Delete
                      </button>
                    </div>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </>
  );
}
