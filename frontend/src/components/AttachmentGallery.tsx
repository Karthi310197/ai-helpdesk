import { useEffect, useState, type ChangeEvent } from "react";
import { api, type Attachment } from "../api";
import { ACCEPT, MAX_ATTACHMENTS, checkFiles, formatBytes } from "../attachments";

function Thumb({ ticketId, attachment }: { ticketId: number; attachment: Attachment }) {
  const [url, setUrl] = useState<string | null>(null);
  const [failed, setFailed] = useState(false);

  useEffect(() => {
    let cancelled = false;
    let objectUrl: string | null = null;
    api
      .attachmentBlob(ticketId, attachment.id)
      .then((blob) => {
        if (cancelled) return;
        objectUrl = URL.createObjectURL(blob);
        setUrl(objectUrl);
      })
      .catch(() => {
        if (!cancelled) setFailed(true);
      });
    return () => {
      cancelled = true;
      if (objectUrl) URL.revokeObjectURL(objectUrl);
    };
  }, [ticketId, attachment.id]);

  if (failed) return <div className="thumb muted">Could not load the image</div>;
  if (!url) return <div className="thumb muted">Loading…</div>;
  return (
    <a href={url} target="_blank" rel="noopener noreferrer" title="Open full size">
      <img
        className="thumb-img"
        src={url}
        alt={attachment.filename}
        width={attachment.width}
        height={attachment.height}
      />
    </a>
  );
}

export default function AttachmentGallery({
  ticketId,
  attachments,
  canUpload,
  currentUserId,
  isStaff,
  onChanged,
}: {
  ticketId: number;
  attachments: Attachment[];
  canUpload: boolean;
  currentUserId: number | null;
  isStaff: boolean;
  onChanged: () => void;
}) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function onPick(e: ChangeEvent<HTMLInputElement>) {
    const picked = Array.from(e.target.files ?? []);
    e.target.value = ""; // lets the same file be picked again
    if (picked.length === 0) return;
    const problem = checkFiles(picked, attachments.length);
    if (problem) {
      setError(problem);
      return;
    }
    setBusy(true);
    setError(null);
    const failures: string[] = [];
    for (const file of picked) {
      try {
        await api.uploadAttachment(ticketId, file);
      } catch (err) {
        failures.push(`${file.name}: ${err instanceof Error ? err.message : "upload failed"}`);
      }
    }
    setBusy(false);
    if (failures.length > 0) setError(failures.join(" · "));
    onChanged();
  }

  async function remove(attachment: Attachment) {
    if (!window.confirm(`Remove ${attachment.filename}?`)) return;
    setBusy(true);
    setError(null);
    try {
      await api.deleteAttachment(ticketId, attachment.id);
      onChanged();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not remove the image");
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="card">
      <h2>Screenshots</h2>
      {attachments.length === 0 && <p className="muted">No images attached.</p>}
      <div className="thumb-grid">
        {attachments.map((a) => (
          <figure key={a.id} className="thumb-item">
            <Thumb ticketId={ticketId} attachment={a} />
            <figcaption className="muted">
              {a.filename} · {formatBytes(a.size_bytes)} · {a.uploader.name}
              {(isStaff || a.uploader.id === currentUserId) && (
                <>
                  {" · "}
                  <button type="button" className="link" disabled={busy} onClick={() => void remove(a)}>
                    Remove
                  </button>
                </>
              )}
            </figcaption>
          </figure>
        ))}
      </div>
      {canUpload && attachments.length < MAX_ATTACHMENTS && (
        <label>
          Add screenshots (PNG, JPEG or WebP, up to 5 MB each)
          <input type="file" accept={ACCEPT} multiple disabled={busy} onChange={(e) => void onPick(e)} />
        </label>
      )}
      {busy && <p className="muted">Working…</p>}
      {error && <p className="error">{error}</p>}
    </div>
  );
}