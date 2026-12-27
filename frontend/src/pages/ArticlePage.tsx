import { useEffect, useState, type FormEvent } from "react";
import { Link, Navigate, useLocation, useNavigate, useParams } from "react-router-dom";
import { api, type Article, type ArticleInput, type CategoryNode } from "../api";
import { useAuth } from "../auth-context";

const EMPTY: ArticleInput = { title: "", category: "", symptoms: "", steps: "", tags: [] };

export default function ArticlePage() {
  const { id } = useParams();
  const articleId = id ? Number(id) : null;
  // "Create article" on a resolved ticket passes the starting text
  const draft = useLocation().state as ArticleInput | null;
  return <ArticleForm key={articleId ?? "new"} articleId={articleId} draft={draft} />;
}

function ArticleForm({ articleId, draft }: { articleId: number | null; draft: ArticleInput | null }) {
  const { isStaff, user } = useAuth();
  const isAdmin = user?.role === "admin";
  const navigate = useNavigate();
  const [article, setArticle] = useState<Article | null>(null);
  const [form, setForm] = useState<ArticleInput>(draft ?? EMPTY);
  const [tags, setTags] = useState((draft?.tags ?? []).join(", "));
  const [categories, setCategories] = useState<CategoryNode[]>([]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  function show(result: Article) {
    setArticle(result);
    setForm(result);
    setTags(result.tags.join(", "));
  }

  useEffect(() => {
    if (!isStaff) return;
    api.categories().then(setCategories).catch(() => undefined);
    if (articleId === null) return;
    let cancelled = false;
    api
      .getArticle(articleId)
      .then((result) => {
        if (!cancelled) show(result);
      })
      .catch((err: unknown) => {
        if (!cancelled) setError(err instanceof Error ? err.message : "Could not load the article");
      });
    return () => {
      cancelled = true;
    };
  }, [articleId, isStaff]);

  if (!isStaff) return <Navigate to="/" replace />;

  const readOnly = article?.published === true && !isAdmin;

  function set(field: "title" | "category" | "symptoms" | "steps", value: string) {
    setForm((current) => ({ ...current, [field]: value }));
  }

  async function run(action: () => Promise<void>) {
    setBusy(true);
    setError(null);
    setNotice(null);
    try {
      await action();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Something went wrong");
    } finally {
      setBusy(false);
    }
  }

  function save(e: FormEvent) {
    e.preventDefault();
    const input: ArticleInput = {
      title: form.title,
      category: form.category,
      symptoms: form.symptoms,
      steps: form.steps,
      tags: tags.split(","),
    };
    void run(async () => {
      if (articleId === null) {
        const created = await api.createArticle({
          ...input,
          source_ticket_id: draft?.source_ticket_id,
        });
        navigate(`/knowledge/${created.id}`, { replace: true });
      } else {
        show(await api.updateArticle(articleId, input));
        setNotice("Saved.");
      }
    });
  }

  function publish(published: boolean) {
    void run(async () => {
      show(await api.setArticlePublished(articleId!, published));
      setNotice(published ? "Published. Users can now be shown this article." : "Back to draft.");
    });
  }

  function remove() {
    if (!window.confirm("Delete this article for good?")) return;
    void run(async () => {
      await api.deleteArticle(articleId!);
      navigate("/knowledge");
    });
  }

  return (
    <div className="form-page">
      <p>
        <Link to="/knowledge">← Knowledge base</Link>
      </p>
      <form className="card" onSubmit={save}>
        <div className="row">
          <h1>{articleId === null ? "New article" : "Article"}</h1>
          <div className="spacer" />
          {article && (
            <span className={`badge ${article.published ? "state-resolved" : "state-pending"}`}>
              {article.published ? "Published" : "Draft"}
            </span>
          )}
        </div>
        {draft && articleId === null && (
          <p className="muted">
            Copied from a ticket. Remove names, phone numbers and other personal details, and write
            the steps so a user can follow them.
          </p>
        )}
        {readOnly && <p className="muted">Only an admin can change a published article.</p>}
        {article?.source_ticket_id && (
          <p className="muted">
            Written from <Link to={`/tickets/${article.source_ticket_id}`}>this ticket</Link>.
          </p>
        )}
        <fieldset className="plain" disabled={readOnly || busy}>
          <label>
            Title
            <input value={form.title} onChange={(e) => set("title", e.target.value)} required minLength={5} maxLength={200} />
          </label>
          <div className="grid-2">
            <label>
              Category
              <select value={form.category} onChange={(e) => set("category", e.target.value)} required>
                <option value="">Choose a category</option>
                {form.category && !categories.some((c) => c.slug === form.category) && (
                  <option value={form.category}>{form.category}</option>
                )}
                {categories.map((c) => (
                  <option key={c.slug} value={c.slug}>
                    {c.name}
                  </option>
                ))}
              </select>
            </label>
            <label>
              Tags, separated by commas
              <input value={tags} onChange={(e) => setTags(e.target.value)} placeholder="vpn, remote work" />
            </label>
          </div>
          <label>
            Symptoms: the problem as a user would describe it
            <textarea value={form.symptoms} onChange={(e) => set("symptoms", e.target.value)} required minLength={10} maxLength={3000} rows={4} />
          </label>
          <label>
            Steps to fix it
            <textarea value={form.steps} onChange={(e) => set("steps", e.target.value)} required minLength={10} maxLength={10000} rows={10} />
          </label>
        </fieldset>

        {error && <p className="error">{error}</p>}
        {notice && <p className="muted" role="status">{notice}</p>}

        <div className="row-actions">
          {!readOnly && (
            <button type="submit" disabled={busy}>
              {articleId === null ? "Save draft" : "Save changes"}
            </button>
          )}
          {isAdmin && article && (
            <>
              <button type="button" className="secondary" disabled={busy} onClick={() => publish(!article.published)}>
                {article.published ? "Unpublish" : "Publish"}
              </button>
              <button type="button" className="secondary" disabled={busy} onClick={remove}>
                Delete
              </button>
            </>
          )}
        </div>
        {article && !article.published && (
          <p className="muted">
            {isAdmin
              ? "Publish uses the saved text, so save your changes first."
              : "An admin publishes drafts."}
          </p>
        )}
      </form>
    </div>
  );
}
