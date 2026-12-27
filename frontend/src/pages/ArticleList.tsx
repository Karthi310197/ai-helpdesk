import { useEffect, useState, type FormEvent } from "react";
import { Link, Navigate } from "react-router-dom";
import { api, type ArticleSummary } from "../api";
import { useAuth } from "../auth-context";

export default function ArticleList() {
  const { isStaff } = useAuth();
  const [articles, setArticles] = useState<ArticleSummary[] | null>(null);
  const [searchText, setSearchText] = useState("");
  const [query, setQuery] = useState("");
  const [published, setPublished] = useState("");
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!isStaff) return;
    let cancelled = false;
    api
      .listArticles({ q: query, published })
      .then((result) => {
        if (cancelled) return;
        setArticles(result);
        setError(null);
      })
      .catch((err: unknown) => {
        if (!cancelled) setError(err instanceof Error ? err.message : "Could not load articles");
      });
    return () => {
      cancelled = true;
    };
  }, [query, published, isStaff]);

  if (!isStaff) return <Navigate to="/" replace />;

  function onSearch(e: FormEvent) {
    e.preventDefault();
    setQuery(searchText.trim());
  }

  return (
    <>
      <div className="row">
        <h1>Knowledge base</h1>
        <div className="spacer" />
        <Link to="/knowledge/new" className="button">
          New article
        </Link>
      </div>

      <form className="row" onSubmit={onSearch}>
        <input
          className="search"
          aria-label="Search articles"
          value={searchText}
          onChange={(e) => setSearchText(e.target.value)}
          placeholder="Search articles, e.g. vpn"
          maxLength={100}
        />
        <button type="submit" className="secondary">
          Search
        </button>
      </form>

      <label className="list-filter">
        Show
        <select value={published} onChange={(e) => setPublished(e.target.value)}>
          <option value="">All</option>
          <option value="true">Published</option>
          <option value="false">Drafts</option>
        </select>
      </label>

      {error && <p className="error">{error}</p>}
      {articles && articles.length === 0 && <p className="muted">No articles found.</p>}
      {articles && articles.length > 0 && (
        <div className="table-wrap">
          <table>
            <thead>
              <tr>
                <th>Article</th>
                <th>Category</th>
                <th>State</th>
              </tr>
            </thead>
            <tbody>
              {articles.map((a) => (
                <tr key={a.id}>
                  <td>
                    <Link to={`/knowledge/${a.id}`} className="ticket-title">
                      {a.title}
                    </Link>
                    <div className="ticket-sub">{a.tags.join(", ")}</div>
                  </td>
                  <td>{a.category}</td>
                  <td>
                    <span className={`badge ${a.published ? "state-resolved" : "state-pending"}`}>
                      {a.published ? "Published" : "Draft"}
                    </span>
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
