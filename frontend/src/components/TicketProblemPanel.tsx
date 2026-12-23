import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { api, PROBLEM_STATUS_LABELS, type ProblemRef } from "../api";

export default function TicketProblemPanel({
  ticketId,
  number,
  title,
}: {
  ticketId: number;
  number: string;
  title: string;
}) {
  const [problem, setProblem] = useState<ProblemRef | null>(null);
  const [loaded, setLoaded] = useState(false);

  useEffect(() => {
    let cancelled = false;
    api
      .problemForTicket(ticketId)
      .then((result) => {
        if (cancelled) return;
        setProblem(result);
        setLoaded(true);
      })
      .catch(() => undefined);
    return () => {
      cancelled = true;
    };
  }, [ticketId]);

  if (!loaded) return null;
  return (
    <div className="card">
      <h2>Problem</h2>
      {problem ? (
        <>
          <p>
            <Link to={`/problems/${problem.id}`}>{problem.number}</Link> {problem.title}{" "}
            <span className="muted">({PROBLEM_STATUS_LABELS[problem.status]})</span>
          </p>
          {problem.workaround && <p className="pre">Workaround: {problem.workaround}</p>}
        </>
      ) : (
        <Link to="/problems" state={{ incident: number, title }}>
          Create a problem from this incident
        </Link>
      )}
    </div>
  );
}