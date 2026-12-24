"""Оцінити записані відповіді (evals/results/*.jsonl) і зібрати таблицю. Модель не викликає — безкоштовно.

    python -m evals.report             # таблиця в консоль і в evals/results/summary.md
"""
import json
from pathlib import Path

from notes_app.prompts import VARIANTS

from .cases import CASES
from .run_eval import RESULTS
from .scoring import score

PRICE_IN, PRICE_OUT = 4.00, 20.00          # $ за 1 млн токенів, claude-opus-5-5


def load(name: str) -> list[dict]:
    path = RESULTS / f"{name}.jsonl"
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line] if path.exists() else []


def summarize() -> list[dict]:
    cases = {case.id: case for case in CASES}
    rows = []
    for name, variant in VARIANTS.items():
        records = load(name)
        if not records:
            continue
        scores = [score(cases[r["case"]], r.get("text", "")) for r in records]
        tokens_in = sum(r.get("input_tokens", 0) for r in records)
        tokens_out = sum(r.get("output_tokens", 0) for r in records)
        rows.append({
            "variant": name, "idea": variant.idea,
            "passed": sum(s.passed for s in scores), "total": len(scores),
            "format_errors": sum(not s.format_ok for s in scores),
            "failed": {s.case: s.problems for s in scores if not s.passed},
            "avg_in": tokens_in // len(records), "avg_out": tokens_out // len(records),
            "avg_seconds": round(sum(r.get("seconds", 0) for r in records) / len(records), 1),
            "cost": round((tokens_in * PRICE_IN + tokens_out * PRICE_OUT) / 1_000_000, 4),
        })
    return rows


def table(rows: list[dict]) -> str:
    out = ["| Варіант | Пройдено | Не той формат | Токенів вхід / вихід (сер.) | Секунд (сер.) | $ за 12 | Не пройшли |",
           "|---|---|---|---|---|---|---|"]
    for row in rows:
        failed = ", ".join(row["failed"]) or "—"
        out.append(f"| `{row['variant']}` | {row['passed']}/{row['total']} | {row['format_errors']} | "
                   f"{row['avg_in']} / {row['avg_out']} | {row['avg_seconds']} | {row['cost']} | {failed} |")
    return "\n".join(out)


if __name__ == "__main__":
    rows = summarize()
    text = table(rows)
    details = "\n".join(f"\n### {row['variant']}\n" + "\n".join(f"- `{case}`: {'; '.join(problems)}"
                                                              for case, problems in row["failed"].items())
                        for row in rows if row["failed"])
    (RESULTS / "summary.md").write_text(f"# Варіанти промпту на {len(CASES)} випадках\n\n{text}\n\n## Що не так\n{details}\n",
                                        encoding="utf-8")
    print(text)
