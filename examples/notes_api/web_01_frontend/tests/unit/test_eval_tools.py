"""run_eval і report без моделі: записані відповіді → таблиця."""
import json

import pytest

from evals import report, run_eval
from evals.cases import CASES


def test_run_eval_refuses_without_claude(monkeypatch) -> None:
    monkeypatch.delenv("LLM_PROVIDER", raising=False)
    with pytest.raises(SystemExit, match="LLM_PROVIDER=claude"):
        run_eval.run(["v1_bare"])


def test_report_from_recorded(tmp_path, monkeypatch) -> None:
    monkeypatch.setattr(report, "RESULTS", tmp_path)
    good = json.dumps({"notes": [{"title": "Купити хліб", "done": False}]}, ensure_ascii=False)
    lines = [{"case": c.id, "text": good, "input_tokens": 100, "output_tokens": 20, "seconds": 1.0} for c in CASES]
    (tmp_path / "v2_format.jsonl").write_text("\n".join(json.dumps(x, ensure_ascii=False) for x in lines), encoding="utf-8")
    rows = report.summarize()
    assert [r["variant"] for r in rows] == ["v2_format"]                    # інших записів немає — їх пропущено
    assert rows[0]["passed"] == 1                                            # «хліб» — лише випадок one_word
    assert "| `v2_format` | 1/12 |" in report.table(rows)
