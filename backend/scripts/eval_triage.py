"""Measure triage accuracy on a labeled CSV.

Run inside the api container (it can reach Ollama):
    docker compose exec api python -m scripts.eval_triage --provider mock
    docker compose exec api python -m scripts.eval_triage --provider ollama
    docker compose exec api python -m scripts.eval_triage --provider ollama --model qwen2.5:3b
Options: --limit N   only run the first N rows
"""

import argparse
import csv
import sys
from pathlib import Path

from app.core.config import settings
from app.services.llm_client import LLMUnavailable, active_model, llm_enabled
from app.services.triage_service import PRIORITIES, triage_ticket

DATA_FILE = Path(__file__).resolve().parent.parent / "data" / "triage_eval.csv"


def pct(part: int, total: int) -> str:
    return f"{100 * part / total:.1f}% ({part}/{total})" if total else "n/a"


def main() -> None:
    parser = argparse.ArgumentParser(description="Evaluate ticket triage accuracy")
    parser.add_argument("--provider", choices=["mock", "ollama"], help="override LLM_PROVIDER")
    parser.add_argument("--model", help="override OLLAMA_MODEL (it must already be pulled)")
    parser.add_argument("--limit", type=int, default=0, help="only run the first N rows")
    args = parser.parse_args()

    if args.provider:
        settings.llm_provider = args.provider
    if args.model:
        settings.ollama_model = args.model
    if not llm_enabled():
        sys.exit("No provider is active. Use --provider mock or --provider ollama.")

    with DATA_FILE.open(newline="", encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    if args.limit:
        rows = rows[: args.limit]

    results = []
    errors = 0
    for i, row in enumerate(rows, start=1):
        try:
            prediction = triage_ticket(row["title"], row["description"])
        except LLMUnavailable as exc:
            errors += 1
            print(f"[{i}] ERROR: {exc}")
            continue
        results.append((row, prediction))

    total = len(rows)
    n = len(results)
    if n == 0:
        sys.exit("No successful predictions.")

    category_ok = sum(p.category == r["category"] for r, p in results)
    priority_ok = sum(p.priority == r["priority"] for r, p in results)
    priority_near = sum(
        abs(PRIORITIES.index(p.priority) - PRIORITIES.index(r["priority"])) <= 1 for r, p in results
    )

    print(f"\nModel: {active_model()}")
    print(f"Valid outputs: {pct(n, total)}  (failures count as wrong below)")
    print(
        f"Category accuracy:         {pct(category_ok, total)}   [valid only: {pct(category_ok, n)}]"
    )
    print(
        f"Priority accuracy (exact): {pct(priority_ok, total)}   [valid only: {pct(priority_ok, n)}]"
    )
    print(
        f"Priority within one level: {pct(priority_near, total)}   [valid only: {pct(priority_near, n)}]"
    )

    threshold = settings.triage_min_confidence
    confident = [(r, p) for r, p in results if p.confidence >= threshold]
    confident_ok = sum(p.category == r["category"] for r, p in confident)
    print(f"\nAt confidence >= {threshold}:")
    print(f"  Auto-applied to {pct(len(confident), n)} of tickets")
    print(f"  Category accuracy on those: {pct(confident_ok, len(confident))}")

    mismatches = [
        (r, p) for r, p in results if p.category != r["category"] or p.priority != r["priority"]
    ]
    if mismatches:
        print("\nMismatches (expected -> predicted):")
        for r, p in mismatches:
            print(
                f"  {r['title'][:38]:<38} "
                f"{r['category']}/{r['priority']} -> {p.category}/{p.priority} "
                f"(conf {p.confidence:.2f})"
            )


if __name__ == "__main__":
    main()
