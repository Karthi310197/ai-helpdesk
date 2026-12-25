import { useEffect, useState, type FormEvent } from "react";
import { api, type Department } from "../api";

export default function ProfilePage() {
  const [name, setName] = useState("");
  const [email, setEmail] = useState("");
  const [phone, setPhone] = useState("");
  const [hours, setHours] = useState("");
  const [departmentId, setDepartmentId] = useState("");
  const [departments, setDepartments] = useState<Department[]>([]);
  const [message, setMessage] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    let cancelled = false;
    Promise.all([api.profile(), api.departments()])
      .then(([profile, deps]) => {
        if (cancelled) return;
        setName(profile.name);
        setEmail(profile.email);
        setPhone(profile.phone ?? "");
        setHours(profile.contact_hours ?? "");
        setDepartmentId(profile.department_id === null ? "" : String(profile.department_id));
        setDepartments(deps);
      })
      .catch((err: unknown) => {
        if (!cancelled) setError(err instanceof Error ? err.message : "Could not load your profile");
      });
    return () => {
      cancelled = true;
    };
  }, []);

  async function onSubmit(e: FormEvent) {
    e.preventDefault();
    setError(null);
    setMessage(null);
    setBusy(true);
    try {
      await api.updateProfile({
        name: name.trim() || undefined,
        phone: phone.trim() || null,
        contact_hours: hours.trim() || null,
        department_id: departmentId ? Number(departmentId) : null,
      });
      setMessage("Saved.");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not save");
    } finally {
      setBusy(false);
    }
  }

  return (
    <form className="form-page" onSubmit={onSubmit}>
      <h1>My profile</h1>
      <div className="card">
      <p className="muted">These details pre-fill new tickets. Account email: {email}</p>
      <div className="grid-2">
        <label>
          Name
          <input value={name} onChange={(e) => setName(e.target.value)} required maxLength={100} />
        </label>
        <label>
          Contact phone number
          <input type="tel" value={phone} onChange={(e) => setPhone(e.target.value)} />
        </label>
        <label>
          Available time to contact
          <input value={hours} onChange={(e) => setHours(e.target.value)} maxLength={100} />
        </label>
        <label>
          Department
          <select value={departmentId} onChange={(e) => setDepartmentId(e.target.value)}>
            <option value="">Not specified</option>
            {departments.map((d) => (
              <option key={d.id} value={d.id}>
                {d.name}
              </option>
            ))}
          </select>
        </label>
      </div>
      {error && <p className="error">{error}</p>}
      {message && <p className="success" role="status">{message}</p>}
      <div className="form-actions">
        <button type="submit" disabled={busy}>
          {busy ? "Saving…" : "Save changes"}
        </button>
      </div>
      </div>
    </form>
  );
}