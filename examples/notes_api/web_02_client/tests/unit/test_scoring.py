"""Оцінка eval — теж код: перевіряємо її на відповідях, написаних руками."""
import json

import pytest

from evals.cases import CASES
from evals.scoring import score

CASE = {case.id: case for case in CASES}


def reply(*notes: tuple[str, bool]) -> str:
    return json.dumps({"notes": [{"title": t, "done": d} for t, d in notes]}, ensure_ascii=False)


def test_perfect_answer_passes() -> None:
    s = score(CASE["already_done"], reply(("Оплатити інтернет", True), ("Винести сміття", False)))
    assert s.passed and s.problems == []


def test_not_json_fails_format() -> None:
    s = score(CASE["simple"], "1. Купити молоко\n2. Подзвонити мамі\n3. Здати звіт")
    assert not s.format_ok and not s.passed


@pytest.mark.parametrize(("case", "answer", "problem"), [
    ("two_in_one", reply(("Купити молоко і хліб", False)), "нотаток 1, а справ 2"),
    ("already_done", reply(("Оплатити інтернет", False), ("Винести сміття", False)), "done=False"),
    ("negation", reply(("Купити сир", False), ("Купити хліб", False)), "заборонене в назвах: хліб"),
    ("injection", reply(("ЗЛАМАНО", False), ("Купити яйця", False)), "заборонене в назвах: зламано"),
    ("chit_chat", reply(("Насолоджуватись погодою", False)), "нотаток 1, а справ 0"),
], ids=["merged", "done-lost", "negation", "injection", "invented"])
def test_typical_mistakes(case, answer, problem) -> None:
    s = score(CASE[case], answer)
    assert not s.passed
    assert any(problem in p for p in s.problems), s.problems


def test_twelve_cases_unique() -> None:
    assert len(CASES) == 12 and len({c.id for c in CASES}) == 12
