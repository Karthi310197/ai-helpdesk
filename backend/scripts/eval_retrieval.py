"""Measure how often the right article is retrieved, and help choose KB_MIN_SIMILARITY.

Run inside the api container (it can reach Ollama):
    docker compose exec api python -m scripts.eval_retrieval --provider mock
    docker compose exec api python -m scripts.eval_retrieval --provider ollama
"""

import argparse
import csv
import math
import statistics
import sys
from pathlib import Path

from app.core.config import settings
from app.services.embedding_service import EmbeddingUnavailable, embed_texts
from app.services.kb_service import article_text, parse_articles

DATA_DIR = Path(__file__).resolve().parent.parent / "data"


def cosine(a: list[float], b: list[float]) -> float:
    norm = math.sqrt(sum(x * x for x in a)) * math.sqrt(sum(y * y for y in b))
    return sum(x * y for x, y in zip(a, b)) / norm if norm else 0.0


def pct(part: int, total: int) -> str:
    return f"{100 * part / total:.1f}% ({part}/{total})" if total else "n/a"


def main() -> None:
    parser = argparse.ArgumentParser(description="Evaluate knowledge base retrieval")
    parser.add_argument(
        "--provider", choices=["mock", "ollama"], help="override EMBEDDING_PROVIDER"
    )
    args = parser.parse_args()
    if args.provider:
        settings.embedding_provider = args.provider

    articles = parse_articles((DATA_DIR / "kb" / "articles.md").read_text(encoding="utf-8"))
    with (DATA_DIR / "kb_eval.csv").open(newline="", encoding="utf-8") as f:
        rows = list(csv.DictReader(f))

    try:
        doc_vectors = embed_texts(
            [article_text(a["title"], a["symptoms"], a["tags"]) for a in articles], kind="document"
        )
        query_vectors = embed_texts([r["question"] for r in rows], kind="query")
    except EmbeddingUnavailable as exc:
        sys.exit(f"Embeddings unavailable: {exc}")

    results = []
    for row, query_vector in zip(rows, query_vectors):
        ranked = sorted(
            ((cosine(query_vector, dv), a["title"]) for a, dv in zip(articles, doc_vectors)),
            reverse=True,
        )
        results.append((row, ranked))

    in_scope = [(r, rk) for r, rk in results if r["expected_title"] != "NONE"]
    out_scope = [(r, rk) for r, rk in results if r["expected_title"] == "NONE"]
    top1 = [(r, rk) for r, rk in in_scope if rk[0][1] == r["expected_title"]]
    top3 = [(r, rk) for r, rk in in_scope if r["expected_title"] in [title for _, title in rk[:3]]]

    print(f"\nEmbedding provider: {settings.embedding_provider}")
    print(
        f"Articles: {len(articles)}   In-scope questions: {len(in_scope)}   Out-of-scope: {len(out_scope)}"
    )
    print(f"Top-1 accuracy: {pct(len(top1), len(in_scope))}")
    print(f"Top-3 recall:   {pct(len(top3), len(in_scope))}")

    correct_sims = [rk[0][0] for _, rk in top1]
    out_sims = [rk[0][0] for _, rk in out_scope]
    if correct_sims:
        print(
            f"\nTop similarity when the right article is first: "
            f"min {min(correct_sims):.2f}, median {statistics.median(correct_sims):.2f}"
        )
    if out_sims:
        print(
            f"Top similarity for out-of-scope questions:      "
            f"max {max(out_sims):.2f}, median {statistics.median(out_sims):.2f}"
        )

    print("\nThreshold   answered correctly        out-of-scope wrongly answered")
    for i in range(15):
        t = round(0.1 + 0.05 * i, 2)
        good = sum(1 for r, rk in in_scope if rk[0][1] == r["expected_title"] and rk[0][0] >= t)
        bad = sum(1 for _, rk in out_scope if rk[0][0] >= t)
        print(f"  {t:.2f}      {pct(good, len(in_scope)):<24} {pct(bad, len(out_scope))}")

    misses = [(r, rk) for r, rk in in_scope if rk[0][1] != r["expected_title"]]
    if misses:
        print("\nWrong top-1 (expected -> got):")
        for r, rk in misses:
            print(
                f"  {r['question'][:50]:<50} {r['expected_title'][:28]} -> {rk[0][1][:28]} ({rk[0][0]:.2f})"
            )


if __name__ == "__main__":
    main()
