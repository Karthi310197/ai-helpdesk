import { useEffect, useState, type FormEvent } from "react";
import { useLocation, useNavigate } from "react-router-dom";
import {
  api,
  TICKET_TYPES,
  type CategoryNode,
  type Department,
  type TicketType,
} from "../api";

export default function NewTicket() {
  const navigate = useNavigate();
  const location = useLocation();
  const prefill = (location.state ?? {}) as { title?: string; description?: string };

  const [ticketType, setTicketType] = useState<TicketType>("incident");
  const [title, setTitle] = useState(prefill.title ?? "");
  const [description, setDescription] = useState(prefill.description ?? "");
  const [category, setCategory] = useState("");
  const [subcategory, setSubcategory] = useState("");
  const [departmentId, setDepartmentId] = useState("");
  const [name, setName] = useState("");
  const [email, setEmail] = useState("");
  const [phone, setPhone] = useState("");
  const [hours, setHours] = useState("");
  const [saveToProfile, setSaveToProfile] = useState(true);
  const [departments, setDepartments] = useState<Department[]>([]);
  const [tree, setTree] = useState<CategoryNode[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    let cancelled = false;
    Promise.all([api.departments(), api.categories(), api.profile()])
      .then(([deps, cats, profile]) => {
        if (cancelled) return;
        setDepartments(deps);
        setTree(cats);
        setName(profile.name);
        setEmail(profile.email);
        setPhone(profile.phone ?? "");
        setHours(profile.contact_hours ?? "");
        setDepartmentId(profile.department_id === null ? "" : String(profile.department_id));
      })
      .catch(() => {
        if (!cancelled) setError("Could not load your saved details. You can still fill in the form.");
      });
    return () => {
      cancelled = true;
    };
  }, []);

  const subcategories = tree.find((c) => c.slug === category)?.children ?? [];

  async function onSubmit(e: FormEvent) {
    e.preventDefault();
    setError(null);
    setBusy(true);
    try {
      const ticket = await api.createTicket({
        title: title.trim(),
        description: description.trim(),
        ticket_type: ticketType,
        category: category || undefined,
        subcategory: subcategory || undefined,
        department_id: departmentId ? Number(departmentId) : undefined,
        contact_name: name.trim() || undefined,
        contact_email: email.trim() || undefined,
        contact_phone: phone.trim() || undefined,
        contact_hours: hours.trim() || undefined,
        save_to_profile: saveToProfile,
      });
      navigate(`/tickets/${ticket.id}`);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not create ticket");
    } finally {
      setBusy(false);
    }
  }

  return (
    <form className="card" onSubmit={onSubmit}>
      <h1>New ticket</h1>

      <label>
        What kind of ticket is this?
        <select value={ticketType} onChange={(e) => setTicketType(e.target.value as TicketType)}>
          {TICKET_TYPES.map((t) => (
            <option key={t.value} value={t.value}>
              {t.label}
            </option>
          ))}
        </select>
      </label>
      <label>
        Title
        <input
          value={title}
          onChange={(e) => setTitle(e.target.value)}
          required
          minLength={3}
          maxLength={200}
          placeholder="e.g. Outlook will not open"
        />
      </label>
      <label>
        Describe the problem or request
        <textarea
          value={description}
          onChange={(e) => setDescription(e.target.value)}
          required
          rows={7}
          maxLength={10000}
          placeholder="What happened? Any error messages? What have you tried?"
        />
      </label>

      <h2>Classification</h2>
      <div className="grid-2">
        <label>
          Category
          <select
            value={category}
            onChange={(e) => {
              setCategory(e.target.value);
              setSubcategory("");
            }}
          >
            <option value="">Not sure, let support decide</option>
            {tree.map((c) => (
              <option key={c.slug} value={c.slug}>
                {c.name}
              </option>
            ))}
          </select>
        </label>
        <label>
          Subcategory
          <select
            value={subcategory}
            disabled={category === ""}
            onChange={(e) => setSubcategory(e.target.value)}
          >
            <option value="">{category === "" ? "Choose a category first" : "Not sure"}</option>
            {subcategories.map((s) => (
              <option key={s.slug} value={s.slug}>
                {s.name}
              </option>
            ))}
          </select>
        </label>
      </div>

      <h2>Your contact details</h2>
      <p className="muted">
        Support uses these to reach you. Notifications are sent to your account email.
      </p>
      <div className="grid-2">
        <label>
          Name
          <input value={name} onChange={(e) => setName(e.target.value)} maxLength={100} />
        </label>
        <label>
          Contact email
          <input type="email" value={email} onChange={(e) => setEmail(e.target.value)} />
        </label>
        <label>
          Contact phone number
          <input
            type="tel"
            value={phone}
            onChange={(e) => setPhone(e.target.value)}
            required
            placeholder="e.g. 021 555 0100"
          />
        </label>
        <label>
          Available time to contact
          <input
            value={hours}
            onChange={(e) => setHours(e.target.value)}
            required
            maxLength={100}
            placeholder="e.g. Weekdays 9am to 12pm"
          />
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
      <label className="checkbox">
        <input
          type="checkbox"
          checked={saveToProfile}
          onChange={(e) => setSaveToProfile(e.target.checked)}
        />
        Remember these details for my next ticket
      </label>

      {error && <p className="error">{error}</p>}
      <button type="submit" disabled={busy}>
        {busy ? "Submitting…" : "Submit ticket"}
      </button>
    </form>
  );
}