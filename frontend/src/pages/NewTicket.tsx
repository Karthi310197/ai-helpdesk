import { useEffect, useState, type ChangeEvent, type DragEvent, type FormEvent } from "react";
import { useLocation, useNavigate } from "react-router-dom";
import {
  api,
  TICKET_TYPES,
  type CategoryNode,
  type Department,
  type TicketType,
} from "../api";
import { ACCEPT, MAX_ATTACHMENTS, checkFiles, formatBytes } from "../attachments";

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
  const [files, setFiles] = useState<File[]>([]);
  const [fileError, setFileError] = useState<string | null>(null);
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

  function onPickFiles(e: ChangeEvent<HTMLInputElement>) {
    const picked = Array.from(e.target.files ?? []);
    e.target.value = ""; // lets the same file be picked again
    addFiles(picked);
  }

  function onDropFiles(e: DragEvent) {
    e.preventDefault(); // otherwise the browser opens the image
    addFiles(Array.from(e.dataTransfer.files));
  }

  function addFiles(picked: File[]) {
    if (picked.length === 0) return;
    const problem = checkFiles(picked, files.length);
    if (problem) {
      setFileError(problem);
      return;
    }
    setFileError(null);
    setFiles((current) => [...current, ...picked]);
  }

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
      // The ticket exists now, so the images are attached one by one
      const failures: string[] = [];
      for (const file of files) {
        try {
          await api.uploadAttachment(ticket.id, file);
        } catch (err) {
          failures.push(`${file.name}: ${err instanceof Error ? err.message : "upload failed"}`);
        }
      }
      navigate(`/tickets/${ticket.id}`, {
        state:
          failures.length > 0
            ? { notice: `Your ticket was created, but some images were not attached: ${failures.join(" · ")}` }
            : undefined,
      });
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not create ticket");
      setBusy(false);
    }
  }

  return (
    <form className="form-page" onSubmit={onSubmit}>
      <h1>New ticket</h1>

      <section className="card">
      <h2>What do you need?</h2>
      <fieldset className="choices">
        <legend className="sr-only">What kind of ticket is this?</legend>
        {TICKET_TYPES.map((t) => (
          <label key={t.value} className={ticketType === t.value ? "choice active" : "choice"}>
            <input
              type="radio"
              name="ticket-type"
              value={t.value}
              checked={ticketType === t.value}
              onChange={() => setTicketType(t.value)}
            />
            {t.label}
          </label>
        ))}
      </fieldset>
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

      {files.length < MAX_ATTACHMENTS && (
        <label
          className="dropzone"
          onDragOver={(e) => e.preventDefault()}
          onDrop={onDropFiles}
        >
          <strong>Add screenshots (optional)</strong>
          <span className="muted">
            Drop images here or click to browse. PNG, JPEG or WebP, up to 5 MB each, at most{" "}
            {MAX_ATTACHMENTS}. Please hide passwords and personal details first.
          </span>
          <input type="file" accept={ACCEPT} multiple onChange={onPickFiles} />
        </label>
      )}
      {fileError && <p className="error">{fileError}</p>}
      {files.length > 0 && (
        <ul className="history">
          {files.map((file, index) => (
            <li key={`${file.name}-${index}`}>
              {file.name} <span className="muted">({formatBytes(file.size)})</span>{" "}
              <button
                type="button"
                className="link"
                onClick={() => setFiles((current) => current.filter((_, i) => i !== index))}
              >
                Remove
              </button>
            </li>
          ))}
        </ul>
      )}

      </section>

      <section className="card">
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

      </section>

      <section className="card">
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

      </section>

      {error && <p className="error">{error}</p>}
      <div className="form-actions">
        <button type="submit" disabled={busy}>
          {busy ? "Submitting…" : "Submit ticket"}
        </button>
      </div>
    </form>
  );
}