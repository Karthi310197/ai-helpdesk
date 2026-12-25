import { useState, type FormEvent } from "react";
import { useNavigate } from "react-router-dom";
import { api, type HelpAnswer } from "../api";

export default function SelfService() {
  const navigate = useNavigate();
  const [question, setQuestion] = useState("");
  const [asked, setAsked] = useState("");
  const [result, setResult] = useState<HelpAnswer | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [solved, setSolved] = useState(false);

  async function onSubmit(e: FormEvent) {
    e.preventDefault();
    const text = question.trim();
    if (text.length < 3) return;
    setBusy(true);
    setError(null);
    setResult(null);
    setSolved(false);
    try {
      setResult(await api.askHelp(text));
      setAsked(text);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Something went wrong");
    } finally {
      setBusy(false);
    }
  }

  function createTicket() {
    const tried = result?.articles.map((a) => a.title) ?? [];
    const note = tried.length > 0 ? `\n\nGuides already tried: ${tried.join(", ")}` : "";
    navigate("/tickets/new", {
      state: { title: asked.slice(0, 80), description: asked + note },
    });
  }

  async function sendFeedback(helped: boolean) {
    const top = result?.articles[0];
    if (top) {
      try {
        await api.sendHelpFeedback(top.id, helped);
      } catch {
        // feedback is best-effort and should never block the user
      }
    }
    if (helped) setSolved(true);
    else createTicket();
  }

  return (
    <div className="form-page">
      <form className="card help-search" onSubmit={onSubmit}>
        <h1>How can we help?</h1>
        <p className="muted">Describe your problem and we will look for a fix before you open a ticket.</p>
        <textarea
          aria-label="Describe your problem"
          value={question}
          onChange={(e) => setQuestion(e.target.value)}
          rows={4}
          maxLength={1000}
          placeholder="e.g. My VPN keeps timing out when I work from home"
        />
        <button type="submit" disabled={busy || question.trim().length < 3}>
          {busy ? "Searching…" : "Find a fix"}
        </button>
      </form>

      {error && <p className="error">{error}</p>}

      {result && result.matched && (
        <div className="card ai-card">
          <h2>Suggested fix</h2>
          <p className="pre">{result.answer}</p>
          <div className="sources">
            <p className="muted">Based on these guides:</p>
            {result.articles.map((a) => (
              <details key={a.id}>
                <summary>
                  {a.title} <span className="muted">({Math.round(a.similarity * 100)}% match)</span>
                </summary>
                <p className="pre">{a.steps}</p>
              </details>
            ))}
          </div>
          {solved ? (
            <p>Glad that helped!</p>
          ) : (
            <div className="row">
              <strong>Did this solve it?</strong>
              <button onClick={() => void sendFeedback(true)}>Yes, solved</button>
              <button className="secondary" onClick={() => void sendFeedback(false)}>
                No, I still need help
              </button>
            </div>
          )}
        </div>
      )}

      {result && !result.matched && (
        <div className="card">
          <p>{result.message}</p>
          <button onClick={createTicket}>Create a ticket</button>
        </div>
      )}
    </div>
  );
}