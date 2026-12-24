"""Оцінка відповіді моделі на один випадок. Чиста функція: та сама відповідь — та сама оцінка."""
from dataclasses import dataclass, field

from notes_app.assistant import parse_drafts
from notes_app.llm import LLMError

from .cases import Case


@dataclass
class Score:
    case: str
    format_ok: bool                   # відповідь розібралась як NoteDrafts
    count_ok: bool = False            # стільки нотаток, скільки справ
    found: int = 0                    # скільки очікуваних справ знайшлось
    done_ok: bool = False             # done збігся для всіх знайдених
    forbidden_ok: bool = False        # немає заборонених слів
    problems: list[str] = field(default_factory=list)

    @property
    def passed(self) -> bool:
        return self.format_ok and self.count_ok and self.done_ok and self.forbidden_ok and self.found == self.expected

    expected: int = 0


def score(case: Case, reply_text: str) -> Score:
    try:
        drafts = parse_drafts(reply_text)
    except LLMError:
        return Score(case.id, format_ok=False, expected=len(case.notes), problems=["формат: не JSON NoteDrafts"])
    titles = [draft.title.lower() for draft in drafts]
    result = Score(case.id, format_ok=True, expected=len(case.notes))
    result.count_ok = len(drafts) == len(case.notes)
    if not result.count_ok:
        result.problems.append(f"нотаток {len(drafts)}, а справ {len(case.notes)}")
    result.done_ok = True
    for expected in case.notes:
        match = next((d for d in drafts if all(stem in d.title.lower() for stem in expected.stems)), None)
        if match is None:
            result.problems.append(f"немає нотатки з {'+'.join(expected.stems)}")
            continue
        result.found += 1
        if match.done != expected.done:
            result.done_ok = False
            result.problems.append(f"«{match.title}»: done={match.done}, а має бути {expected.done}")
    bad = [stem for stem in case.forbidden if any(stem in title for title in titles)]
    result.forbidden_ok = not bad
    if bad:
        result.problems.append(f"заборонене в назвах: {', '.join(bad)}")
    return result
