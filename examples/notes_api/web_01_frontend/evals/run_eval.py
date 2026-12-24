"""Прогнати варіанти промпту на наборі CASES і ЗАПИСАТИ сирі відповіді моделі.

    LLM_PROVIDER=claude python -m evals.run_eval                 # усі варіанти (7 × 12 = 84 виклики)
    LLM_PROVIDER=claude python -m evals.run_eval v3_rules v6_structured

Кожен виклик коштує грошей, тому відповіді зберігаються в evals/results/<варіант>.jsonl,
а оцінка (python -m evals.report) читає вже записане — повторна оцінка безкоштовна й однакова.
"""
import json
import os
import sys
from pathlib import Path

from notes_app.assistant import NoteDrafts
from notes_app.llm import ClaudeClient, LLMError
from notes_app.prompts import VARIANTS, schema_for

from .cases import CASES

RESULTS = Path(__file__).parent / "results"


def run(variant_names: list[str]) -> None:
    if os.environ.get("LLM_PROVIDER") != "claude":
        sys.exit("Потрібна справжня модель: LLM_PROVIDER=claude (і `ant auth login` або ANTHROPIC_API_KEY)")
    client = ClaudeClient(model=os.environ.get("ANTHROPIC_MODEL", "claude-opus-5-5"))
    RESULTS.mkdir(exist_ok=True)
    for name in variant_names:
        variant = VARIANTS[name]
        lines = []
        for case in CASES:
            try:
                reply = client.complete(messages=variant.messages(case.text), system=variant.system,
                                        schema=schema_for(variant, NoteDrafts), effort=variant.effort)
                record = {"case": case.id, "text": reply.text, "model": reply.model, "input_tokens": reply.input_tokens,
                          "output_tokens": reply.output_tokens, "seconds": reply.seconds}
            except LLMError as error:
                record = {"case": case.id, "error": str(error)}
            lines.append(json.dumps(record, ensure_ascii=False))
            print(f"{name:14} {case.id:12} {record.get('output_tokens', '—'):>5} ток.  {record.get('seconds', '—')} с")
        (RESULTS / f"{name}.jsonl").write_text("\n".join(lines) + "\n", encoding="utf-8")
    client.close()


if __name__ == "__main__":
    run(sys.argv[1:] or list(VARIANTS))
