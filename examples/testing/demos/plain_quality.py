"""Покриття і мутант вручну, без бібліотек. Сторінка «Якість тестів», розділ «Спершу — простий Python».

python demos/plain_quality.py
"""
import math
import sys

# --- 1. Покриття рядків: sys.settrace записує кожен виконаний рядок -------------------------

SOURCE = '''\
def page_count(total, size):
    pages = total // size
    if total % size:
        pages += 1
    return pages
'''
namespace: dict = {}  # type: ignore[type-arg]
exec(compile(SOURCE, "pages", "exec"), namespace)
executed: set[int] = set()
arcs: list[tuple[int, int]] = []          # переходи «рядок → наступний рядок»


def tracer(frame, event, arg):  # type: ignore[no-untyped-def]
    if frame.f_code.co_filename == "pages" and event == "line":
        if executed:
            arcs.append((max(executed) if not arcs else arcs[-1][1], frame.f_lineno))
        executed.add(frame.f_lineno)
    return tracer


sys.settrace(tracer)
assert namespace["page_count"](25, 10) == 3             # єдина перевірка
sys.settrace(None)

print("1. покриття рядків page_count після page_count(25, 10)")
for number, line in enumerate(SOURCE.splitlines(), start=1):
    mark = "оголошення" if number == 1 else "виконано" if number in executed else "НЕ виконано"
    print(f"   {number}  {mark:12} {line}")
print("   переходи:", ", ".join(f"{a}->{b}" for a, b in arcs))
print("   перехід 3->5 (остачі немає, if не виконався) був:", (3, 5) in arcs)


# --- 2. Мутант вручну: міняємо <= 0 на <= 1 і запускаємо ті самі перевірки -------------------

def reading_time(text: str, wpm: int = 200) -> int:
    if wpm <= 0:
        raise ValueError("wpm має бути додатним")
    return math.ceil(len(text.split()) / wpm)


def mutant(text: str, wpm: int = 200) -> int:
    if wpm <= 1:                                           # ← мутація
        raise ValueError("wpm має бути додатним")
    return math.ceil(len(text.split()) / wpm)


def checks(fn, with_wpm_one: bool) -> str:  # type: ignore[no-untyped-def]
    try:
        assert fn("слово " * 200) == 1
        try:
            fn("текст", wpm=0)
            return "впала: wpm=0 без помилки"
        except ValueError:
            pass
        if with_wpm_one:
            assert fn("слово " * 3, wpm=1) == 3
        return "усі пройшли"
    except (AssertionError, ValueError) as error:
        return f"впала: {type(error).__name__}"


print("2. ті самі перевірки на оригіналі й на мутанті")
for with_one in (False, True):
    title = "з перевіркою wpm=1" if with_one else "без перевірки wpm=1"
    print(f"   {title}:")
    print(f"     оригінал → {checks(reading_time, with_one)}")
    result = checks(mutant, with_one)
    print(f"     мутант   → {result}  ({'вбито' if result.startswith('впала') else 'ВИЖИВ'})")
