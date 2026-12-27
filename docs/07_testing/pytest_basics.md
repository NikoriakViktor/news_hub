---
title: "pytest для початківців: перший тест, assert, parametrize"
description: "Як писати тести на Python з pytest: перший тест, читання помилок, pytest.raises, approx, parametrize, маркери, запуск вибраних тестів."
---

# pytest для початківців: перший тест, assert, parametrize

**Коротко.** Створи файл `test_назва.py` з функцією `test_...`, усередині напиши `assert результат == очікуване` і запусти команду `pytest`. Якщо перевірка не пройде, pytest покаже обидва значення. Багато випадків однієї перевірки опиши таблицею через `@pytest.mark.parametrize`.

> **Що ти винесеш з цього розділу.** Спершу ти перевіриш функцію найпростішим способом: звичайним `assert` у звичайному скрипті, без жодних бібліотек. Побачиш, де такий спосіб болить: перше падіння зупиняє все, а які значення не зійшлися, не видно. Потім ті самі перевірки стануть тестами pytest. Ти навчишся читати звіт про падіння, перевіряти межі, винятки й дробові числа, описувати таблицю випадків через `parametrize`, позначати тести маркерами і вибирати, які з них запускати.
>
> Код: [`examples/testing`](https://github.com/NikoriakViktor/news_hub/tree/main/examples/testing) — застосунок `newsapp` і його тести. Тут — [`newsapp/text.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/testing/newsapp/text.py), [`tests/test_text.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/testing/tests/test_text.py) і [`demos/plain_checks.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/testing/demos/plain_checks.py). Час у звітах залежить від машини.
>
> **Як читати.** У розділі є питання «Подумай». Спершу дай відповідь сам, хоч навмання, і лише потім розгорни підказку.

## Історія: «0 хв читання» { #story }

Дмитро пише бекенд News Hub — агрегатора новин. Тарас робить до нього мобільний застосунок. На картці кожної новини Тарас показує «час читання»: скільки хвилин займе текст. Рахує його функція Дмитра `reading_time`: кількість слів ділимо на 200 слів за хвилину й **округлюємо вгору**. Одне слово — уже 1 хвилина, 201 слово — 2 хвилини.

Одного вечора Дмитро «трохи спростив» функцію: замість округлення вгору поставив звичайний `round`. Застосунок запустився. Стаття на 400 слів показала ті самі «2 хв». Зміна залишилась.

За тиждень Тарас пише: «У коротких новин на картці "0 хв читання". Це баг у тебе чи в мене?»

??? question "Подумай: Дмитро запускав застосунок і бачив правильні «2 хв». Чому він не помітив помилки?"
    Бо перевірив той випадок, у якому й так був упевнений: 400 слів. `round(400 / 200)` і округлення вгору дають те саме `2`. Помилка ховається біля **межі** округлення: одне слово дає `round(0.005) == 0`.

    І друге: ручну перевірку ніхто не повторює після кожної зміни. Сьогодні її зробили, а завтра хтось знову «спростить» код — і ніхто не перевірить.

## Спершу — простий Python { #plain-python }

Як перевірити функцію без жодних бібліотек? Записати перевірки кодом і запускати їх після кожної зміни. Для цього в Python є інструкція `assert`: `assert умова` нічого не робить, якщо умова істинна, і кидає виняток `AssertionError`, якщо хибна.

```python title="demos/plain_checks.py (фрагмент)"
def reading_time(text: str, wpm: int = 200) -> int:
    """Хвилини читання, округлені вгору."""
    if wpm <= 0:
        raise ValueError(f"wpm має бути додатним, а маємо {wpm}")
    return math.ceil(len(text.split()) / wpm)


def reading_time_round(text: str, wpm: int = 200) -> int:
    """«Спрощення»: round замість округлення вгору."""
    return round(len(text.split()) / wpm)


def words(n: int) -> str:
    return "слово " * n


def check(fn) -> None:
    assert fn(words(200)) == 1
    print("  200 слів  → 1 хв: ok")
    assert fn(words(400)) == 2
    print("  400 слів  → 2 хв: ok")
    assert fn(words(1)) == 1
    print("  1 слово   → 1 хв: ok")
    assert fn(words(201)) == 2
    print("  201 слово → 2 хв: ok")


fn = reading_time_round if "broken" in sys.argv else reading_time
print(f"перевіряю {fn.__name__}")
check(fn)
print("усі перевірки пройшли")
```

Правильна функція:

```text
$ python demos/plain_checks.py
перевіряю reading_time
  200 слів  → 1 хв: ok
  400 слів  → 2 хв: ok
  1 слово   → 1 хв: ok
  201 слово → 2 хв: ok
усі перевірки пройшли
```

??? question "Подумай: що надрукує той самий скрипт для «спрощеної» функції з `round`? Скільки рядків `ok` ти побачиш?"
    Два, а потім трасування:

    ```text
    $ python demos/plain_checks.py broken
    перевіряю reading_time_round
      200 слів  → 1 хв: ok
      400 слів  → 2 хв: ok
    Traceback (most recent call last):
      File ".../examples/testing/demos/plain_checks.py", line 39, in <module>
        check(fn)
      File ".../examples/testing/demos/plain_checks.py", line 31, in check
        assert fn(words(1)) == 1
               ^^^^^^^^^^^^^^^^^
    AssertionError
    ```

    Помилку зловлено: перевірка на одне слово впала. Це вже краще, ніж скарга від Тараса через тиждень.

??? question "Подумай: що в цьому виводі незручно? Знайди щонайменше три речі."
    1. **Не видно значень.** `AssertionError` каже, що `fn(words(1)) == 1` хибне, але не каже, що функція повернула. `0`? `-1`? `None`? Треба дописувати `print` або запускати налагоджувач.
    2. **Перше падіння зупиняє все.** Перевірка на 201 слово так і не виконалась. Вона теж впала б, але ми про це не знаємо. Виправиш одне — дізнаєшся про друге лише з наступного запуску.
    3. **Усе вручну.** Кожну перевірку треба викликати самому (`check(fn)`), друкувати «ok» самому, а щоб запустити лише одну — коментувати решту.

    А ще: десять файлів з перевірками — десять команд `python ...`, і жодного загального підсумку «скільки пройшло, скільки впало».

## Проблема { #problem }

Ручна перевірка не повторюється після кожної зміни, і перевіряє вона той випадок, у якому ми й так були впевнені. Перевірки на `assert` у скрипті вже повторюються, але болять у трьох місцях: не видно значень, перше падіння зупиняє решту, а збирати, запускати й підсумовувати перевірки доводиться вручну.

**Тест** — перевірка, записана кодом: її запускають після кожної зміни, за секунду, тисячу разів. Тести не доводять, що помилок немає (випадків нескінченно багато), але дають інше: **впевненість змінювати код**. Без них кожна правка лякає, код перестають чистити, і він гниє. Тест — це ще й жива документація: він показує, як викликати функцію і що вона обіцяє, а застарілий тест, на відміну від коментаря, падає. Помилку, що повернулася після виправлення, називають **регресією**; найцінніший тест — той, що з'явився разом із виправленням бага.

## Як це вирішує pytest { #solution }

**pytest** — бібліотека, яка бере на себе всю ручну роботу зі скрипта:

| Біль простого скрипта | Що робить pytest |
|---|---|
| треба викликати кожну перевірку самому | сам знаходить файли `test_*.py` і функції `test_*` у них |
| перше падіння зупиняє все | кожен тест — окремо: упав один — решта виконуються |
| `AssertionError` без значень | показує обидва значення і звідки вони взялися |
| немає підсумку | друкує `.` чи `F` для кожного тесту і підсумок: скільки пройшло, скільки впало |
| щоб запустити одну перевірку, коментуємо решту | вибір тестів з командного рядка: `-k`, `-m`, `--lf` |

Встановлення — `pip install pytest`, запуск — команда `pytest` у папці проєкту. Ані реєстрації тестів, ані `main()`: досить назвати файл і функцію за правилом. Перевірка — той самий звичайний `assert`, що й у скрипті.

## Перший тест: Arrange — Act — Assert { #first-test }

Функція, яку тестуємо, — та сама, що в скрипті, лише тепер вона живе в коді застосунку:

```python title="newsapp/text.py (фрагмент)"
def reading_time(text: str, wpm: int = WORDS_PER_MINUTE) -> int:
    """Хвилини читання, округлені вгору: 1 слово — 1 хв, 201 слово при 200 сл/хв — 2 хв, порожньо — 0."""
    if wpm <= 0:
        raise ValueError(f"wpm має бути додатним, а маємо {wpm}")
    return math.ceil(len(text.split()) / wpm)
```

Перша перевірка скрипта стає першим тестом. Різниця — лише в тому, що це окрема функція з іменем на `test_`:

```python title="tests/test_text.py (фрагмент)"
def words(n: int) -> str:
    return "слово " * n


def test_two_hundred_words_take_one_minute() -> None:
    # Arrange — підготувати дані
    text = words(200)
    # Act — виконати одну дію
    minutes = reading_time(text)
    # Assert — перевірити результат
    assert minutes == 1
```

Три частини тесту — **Arrange, Act, Assert** (AAA: «підготуй, виконай, перевір») — варто тримати навіть без коментарів: одна дія і перевірка її результату. Тест, що робить п'ять дій і перевіряє все одразу, при падінні не скаже, що саме зламалось.

```text
$ pytest -v tests/test_text.py
collecting ... collected 20 items / 1 deselected / 19 selected

tests/test_text.py::test_two_hundred_words_take_one_minute PASSED        [  5%]
tests/test_text.py::test_reading_time_table[empty] PASSED                [ 10%]
tests/test_text.py::test_reading_time_table[one-word] PASSED             [ 15%]
...
======================= 19 passed, 1 deselected in 0.08s =======================
```

`-v` (verbose, «докладно») друкує ім'я кожного тесту. `1 deselected` — тест з маркером `slow`, його вимикає `addopts` у `pytest.ini` ([нижче](#markers)). Тут і далі час у звітах залежить від машини.

??? question "Подумай: у файлі `tests/test_text.py` немає жодного виклику тестових функцій. Хто викликав `test_two_hundred_words_take_one_minute`?"
    pytest. Він імпортував файл `test_text.py`, знайшов у ньому функції з іменем на `test_` і викликав кожну. Якщо функція завершилась без винятку — тест пройшов (`PASSED`). Якщо кинула `AssertionError` чи інший виняток — упав (`FAILED`). Саме тому ім'я важливе: функцію `check_minutes` pytest не викличе.

## Читаємо падіння { #reading-failures }

Повернемо «спрощення» з історії: `round(len(text.split()) / wpm)` замість `math.ceil(...)` — і запустимо ті самі тести.

??? question "Подумай: у файлі є тести на 0, 1, 200, 201 і 400 слів. Які з них упадуть на `round`?"
    Порахуй `round(n / 200)` для кожного: `round(0) = 0` (правильно), `round(0.005) = 0` (а треба `1`), `round(1.0) = 1` (правильно), `round(1.005) = 1` (а треба `2`), `round(2.0) = 2` (правильно). Упадуть два: одне слово і 201 слово. Перевір себе за звітом нижче.

```text
$ pytest tests/test_text.py
tests/test_text.py ..F.F..............                                   [100%]

=================================== FAILURES ===================================
______________________ test_reading_time_table[one-word] _______________________

n = 1, minutes = 1

    @pytest.mark.parametrize(("n", "minutes"), [
    ...
    def test_reading_time_table(n: int, minutes: int) -> None:
>       assert reading_time(words(n)) == minutes
E       AssertionError: assert 0 == 1
E        +  where 0 = reading_time('слово ')
E        +    where 'слово ' = words(1)

tests/test_text.py:28: AssertionError
_____________________ test_reading_time_table[just-above] ______________________

n = 201, minutes = 2
...
E       AssertionError: assert 1 == 2
E        +  where 1 = reading_time('слово слово слово … слово ')
...
=========================== short test summary info ============================
FAILED tests/test_text.py::test_reading_time_table[one-word] - AssertionError...
FAILED tests/test_text.py::test_reading_time_table[just-above] - AssertionErr...
================== 2 failed, 17 passed, 1 deselected in 0.09s ==================
```

Прочитаймо звіт зверху вниз:

- `..F.F....` — рядок прогресу: `.` — тест пройшов, `F` — упав. Після першого `F` pytest **не зупинився**: усі 19 тестів виконано.
- `n = 1, minutes = 1` — значення параметрів саме цього випадку.
- `>` позначає рядок, де впало.
- `assert 0 == 1` і рядки `where` — pytest **розібрав** звичайний `assert`: показав обидва значення й звідки взялося `0` (`reading_time('слово ')`, а `'слово '` — це `words(1)`). Саме цього не вистачало в простому скрипті.
- Останній блок — короткий список: який тест і чому.

Головне: `test_two_hundred_words_take_one_minute` і випадок на 400 слів **пройшли** на зламаному коді — `round(1.0)` і `round(2.0)` дають ті самі числа. Баг зловили тести **на межах**: одне слово і 201 слово.

### Як pytest показує різницю { #assert-rewriting }

Звідки pytest знає проміжні значення, якщо `assert` — звичайна інструкція Python? Він **переписує** байт-код `assert` у тестових модулях і `conftest.py` під час імпорту: перед перевіркою запам'ятовує кожне проміжне значення. Для колекцій він показує саме відмінність. З [`demos/test_failures.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/testing/demos/test_failures.py) — навмисно червоних прикладів:

```text
$ pytest demos/test_failures.py
>       assert article == {"slug": "уряд-ухвалив-бюджет", "source": "rbc.ua", "minutes": 2}
E       AssertionError: assert {'slug': 'уря... 'minutes': 1} == {'slug': 'уря... 'minutes': 2}
E         Omitting 2 identical items, use -vv to show
E         Differing items:
E         {'minutes': 1} != {'minutes': 2}

>       assert [slugify(t) for t in ("Перша новина", "Друга новина")] == ["перша-новина", "друга"]
E       AssertionError: assert ['перша-новин...друга-новина'] == ['перша-новина', 'друга']
E         At index 1 diff: 'друга-новина' != 'друга'
```

У словнику з трьох ключів pytest сховав два однакові (`Omitting 2 identical items`) і показав лише відмінний. У списку — номер елемента, де почалася різниця.

Розбір працює лише для `assert` у файлах, які збирає pytest. `assert` у допоміжному модулі (`tests/helpers.py`), який тест імпортує, лишиться звичайним: `AssertionError` без значень — як у нашому простому скрипті. Такий модуль реєструють через `pytest.register_assert_rewrite("tests.helpers")` у `conftest.py`, або перевірки тримають у тестах і фікстурах.

!!! warning "`python -O` вимикає `assert`"
    З прапорцем `-O` Python викидає всі `assert`. Для тестів це не проблема (pytest так не запускають), а от у коді застосунку `assert` замість перевірки вхідних даних — помилка: у продакшені його може не бути.

### Як працює всередині { #mental-model }

Тепер, коли ти бачив і зелений, і червоний звіт, — шлях одного тесту, `test_reading_time_table[one-word]`, від команди `pytest` до рядка у звіті:

```mermaid
flowchart TD
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;

    subgraph S1 ["1. збирання"]
        direction LR
        A1["testpaths = tests<br>файли test_*.py"] --> A2["функції test_*<br>parametrize → 5 тестів"]
    end
    subgraph S2 ["2. відбір"]
        direction LR
        B1{"-k, -m, --lf<br>підходить?"} -- ні --> B2["deselected"]
    end
    subgraph S3 ["3. фікстури й виклик"]
        direction LR
        C1["n=1, minutes=1"] --> C2["reading_time('слово ')"]
    end
    subgraph S4 ["4. assert"]
        direction LR
        D1{"0 == 1?"} -- ні --> D2["AssertionError<br>з обома значеннями"]
        D1 -- так --> D3["PASSED"]
    end
    subgraph S5 ["5. звіт"]
        direction LR
        E1["F у рядку прогресу<br>FAILED … [one-word]"]
    end
    S1 --> S2
    B1 -- так --> S3
    S3 --> S4 --> S5

    class A1,A2,C1,C2 step
    class B1,D1 decision
    class B2 warning
    class D2,E1 error
    class D3 success
```

Правила, за якими pytest шукає й рахує тести:

| Що | Правило pytest |
|---|---|
| де шукати | `testpaths` у `pytest.ini`, інакше — від поточної папки |
| файли | `test_*.py` або `*_test.py` |
| тести | функції `test_*` і методи `test_*` у класах `Test*` (без `__init__`) |
| перевірка | звичайний `assert`; pytest переписує його, щоб показати значення |
| результат | `.` пройшов, `F` упав, `E` помилка у фікстурі, `s` пропущено, `x` очікувано впав |

## Межі, винятки, дробові числа { #boundaries }

Історія з `round` вчить головного: помилки живуть на **межах**. Межа — це значення, біля якого поведінка функції змінюється: нуль, порожньо, рівно на межі, на одиницю більше.

??? question "Подумай: які випадки варто перевірити для `reading_time`, якщо межа — 200 слів на хвилину?"
    Ось список, який ми перевіряємо:

    | Випадок | Чому важливий |
    |---|---|
    | 0 слів → 0 | найменше значення |
    | 1 слово → 1 | найменший непорожній текст: округлення вгору видно саме тут |
    | 200 → 1 | рівно на межі |
    | 201 → 2 | на одне слово більше |
    | `wpm=0` → `ValueError` | неможливе значення — виняток |
    | `wpm=1` → працює | найменше **дозволене** значення: межа з іншого боку |

Останній рядок легко пропустити. Його знайшло [мутаційне тестування](quality.md#mutation): тест перевіряв лише, що `wpm=0` падає, і не помічав, що `wpm=1` теж почало б падати.

### `pytest.raises` { #raises }

Як перевірити, що функція **кидає** виняток? Простий `assert` тут не допоможе: виняток обірве тест раніше, ніж до перевірки дійде черга. Для цього є контекстний менеджер `pytest.raises`: тест проходить, лише якщо всередині `with` виникне виняток потрібного типу.

```python title="tests/test_text.py (фрагмент)"
def test_wpm_must_be_positive() -> None:
    with pytest.raises(ValueError, match="додатним"):
        reading_time("текст", wpm=0)


def test_slugify_rejects_title_without_words() -> None:
    with pytest.raises(ValueError, match="немає слів") as error:
        slugify("?!…")
    assert "'?!…'" in str(error.value)          # у повідомленні — сам заголовок
```

- `match` — регулярний вираз, який **шукається** (`re.search`) у тексті винятку; спецсимволи (`.`, `(`, `?`) екранують `re.escape(...)`.
- `as error` — `ExceptionInfo`: `error.value` — сам виняток, `error.type` — клас.

??? question "Подумай: а що, як винятку не буде зовсім? Наприклад, `pytest.raises(ValueError)` навколо `reading_time("текст", wpm=1)`?"
    Тест упаде — бо обіцянка «тут буде виняток» не справдилась:

    ```text
    >       with pytest.raises(ValueError):
    E       Failed: DID NOT RAISE ValueError
    ```

У `with pytest.raises` має бути **один** рядок — той, що мусить кинути виняток. Інакше тест пройде, навіть якщо виняток кинув інший рядок:

```python title="demos/test_failures.py (фрагмент): зелений, але перевіряє не те"
def test_raises_around_two_lines_hides_the_bug() -> None:
    with pytest.raises(ValueError):
        slug = slugify("?!")                          # ← виняток тут
        reading_time(slug, wpm=0)                     # цей рядок не виконується
```

`slugify("?!")` кинув `ValueError` першим, і `with` на цьому закінчився. Рядок з `reading_time` не виконався — а тест зелений.

### Дробові числа: `pytest.approx` { #approx }

??? question "Подумай: чи пройде тест `assert 0.1 + 0.2 == 0.3`?"
    Ні:

    ```text
    E       assert (0.1 + 0.2) == 0.3
    ```

    Двійкове представлення не має точних `0.1` і `0.2`, тож `0.1 + 0.2` — це `0.30000000000000004`.

Дробові числа порівнюють з допуском:

```python
def test_words_per_second_is_approximate() -> None:
    assert WORDS_PER_MINUTE / 60 == pytest.approx(3.333, abs=0.001)
```

За замовчуванням `approx` бере відносний допуск `1e-6` (мільйонна частка значення); `abs=` задає абсолютний. Працює і для списків та словників чисел: `[0.1 + 0.2] == pytest.approx([0.3])`.

## `parametrize`: таблиця випадків { #parametrize }

Тепер у нас п'ять випадків для `reading_time`. П'ять майже однакових тестів, що відрізняються лише числами, — копіпаста. `@pytest.mark.parametrize` описує випадки **таблицею**, і кожен рядок стає окремим тестом:

```python title="tests/test_text.py (фрагмент)"
@pytest.mark.parametrize(("n", "minutes"), [
    (0, 0),          # порожній текст
    (1, 1),          # одне слово — вже хвилина
    (200, 1),        # рівно на межі
    (201, 2),        # на одне слово більше за межу
    (400, 2),
], ids=["empty", "one-word", "exactly-200", "just-above", "400"])
def test_reading_time_table(n: int, minutes: int) -> None:
    assert reading_time(words(n)) == minutes
```

- Перший аргумент — імена параметрів, другий — рядки таблиці. pytest викличе тест п'ять разів, щоразу підставляючи `n` і `minutes` з одного рядка.
- Падіння одного рядка не зупиняє решту: у звіті вище впали лише `[one-word]` і `[just-above]`. Це той самий біль «перше падіння зупиняє все», який ми бачили в простому скрипті, — тут його немає.
- Новий випадок — новий рядок таблиці, а не новий тест.
- `ids` — імена випадків. Без них pytest складає ім'я зі значень і **екранує** не-ASCII символи. Так виглядав той самий файл до того, як ми додали `ids` до таблиці `slugify`:

```text
tests/test_text.py::test_slugify[Уряд ухвалив …] PASSED
```

Такий тест незручно і прочитати, і вибрати через `-k`. Тож для кириличних даних `ids` — обов'язкові.

??? question "Подумай: над тестом два декоратори `parametrize` — один з трьома значеннями, другий з чотирма. Скільки тестів запустить pytest?"
    Дванадцять. Кілька декораторів `parametrize` над одним тестом дають декартів добуток — кожне значення першого з кожним значенням другого: 3 × 4 = 12 тестів.

Окремий випадок таблиці можна позначити маркером: `pytest.param(0, 0, marks=pytest.mark.xfail(reason="…"), id="…")`.

## Маркери { #markers }

`parametrize` — один з **маркерів**. Маркер — мітка на тесті, за якою його відбирають або змінюють його поведінку:

| Маркер | Що робить |
|---|---|
| `@pytest.mark.skip(reason=…)` | не запускати; у звіті `s` |
| `@pytest.mark.skipif(умова, reason=…)` | не запускати, якщо умова істинна (`sys.platform == "win32"`, немає Docker) |
| `@pytest.mark.xfail(reason=…, strict=True)` | очікувано падає (відомий баг); `strict=True` — якщо раптом пройде, це помилка |
| `@pytest.mark.parametrize` | таблиця випадків |
| `@pytest.mark.asyncio` | async-тест (плагін `pytest-asyncio`) |
| власні: `slow`, `postgres` | лише мітка; що вона означає — вирішує `pytest.ini` і `conftest.py` |

У прикладі є довгий тест — час читання тексту з двох мільйонів слів. Запускати його щоразу не хочеться, тож він має власну мітку:

```python title="tests/test_text.py (фрагмент)"
@pytest.mark.slow
def test_reading_time_of_a_huge_text() -> None:
    assert reading_time(words(2_000_000)) == 10_000
```

Що означає `slow`, вирішує файл налаштувань:

```ini title="pytest.ini"
[pytest]
testpaths = tests
pythonpath = .
markers =
    slow: довгі тести — лише pytest -m slow
    postgres: лише на PostgreSQL (TEST_DATABASE_URL), на SQLite — skip
addopts = --strict-markers -m "not slow"
asyncio_default_fixture_loop_scope = function
```

- `markers` реєструє власні маркери; `pytest --markers` покаже їх з описом.
- `addopts` додається до кожного запуску: `-m "not slow"` вимикає довгі тести, а явний `pytest -m slow` його перекриває (останній `-m` перемагає).
- `--strict-markers` робить одруківку помилкою.

??? question "Подумай: хтось написав `@pytest.mark.slwo` замість `slow`. Що буде без `--strict-markers`?"
    Лише попередження, і тест тихо не потрапить у `-m slow` — а з `-m "not slow"` за замовчуванням виконуватиметься щоразу. З `--strict-markers` одруківка зупиняє збирання:

    ```text
    $ pytest -q -o addopts="" demos/test_typo_marker.py
      demos/test_typo_marker.py:8: PytestUnknownMarkWarning: Unknown pytest.mark.slwo - is this a typo?  You can register custom marks to avoid this warning - for details, see https://docs.pytest.org/en/stable/how-to/mark.html
    1 passed, 1 warning in 0.13s

    $ pytest -q demos/test_typo_marker.py
    ERROR demos/test_typo_marker.py - Failed: 'slwo' not found in `markers` confi...
    !!!!!!!!!!!!!!!!!!!! Interrupted: 1 error during collection !!!!!!!!!!!!!!!!!!!!
    ```

    `-o addopts=""` у першій команді прибирає `addopts` з `pytest.ini`, а з ним і `--strict-markers`.

Маркер може не лише фільтрувати, а й керувати пропуском. `postgres` у [`tests/conftest.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/testing/tests/conftest.py) перетворюється на `skip` з причиною, якщо бази PostgreSQL немає:

```python title="tests/conftest.py (фрагмент)"
def pytest_collection_modifyitems(items: list[pytest.Item]) -> None:
    """@pytest.mark.postgres без PostgreSQL — skip з причиною, а не червоний тест."""
    if TEST_DATABASE_URL.startswith("sqlite"):
        skip = pytest.mark.skip(reason="потрібен PostgreSQL: задай TEST_DATABASE_URL")
        for item in items:
            if "postgres" in item.keywords:
                item.add_marker(skip)
```

`pytest_collection_modifyitems` — **хук**: функція з особливим іменем, яку pytest сам викликає після збирання тестів. Тут вона дописує маркер `skip` кожному тесту з міткою `postgres`.

```text
$ pytest -q -rs tests/test_db.py
......s                                                                  [100%]
=========================== short test summary info ============================
SKIPPED [1] tests/test_db.py:53: потрібен PostgreSQL: задай TEST_DATABASE_URL
6 passed, 1 skipped in 0.08s
```

`-rs` друкує причини пропусків. Пропущений тест — не зелений: у CI має бути хоча б один прогін, де він виконується.

## Вибір тестів і повторний запуск { #selection }

У простому скрипті, щоб запустити одну перевірку, ми коментували решту. У pytest це робить командний рядок:

| Команда | Що запускає |
|---|---|
| `pytest tests/test_text.py` | один файл |
| `pytest tests/test_text.py::test_shorten` | один тест (з усіма випадками) |
| `pytest "tests/test_text.py::test_shorten[cut]"` | один випадок `parametrize` |
| `pytest -k "slugify and not rejects"` | тести, в імені яких є `slugify`, але немає `rejects` |
| `pytest -m slow` | тести з маркером |
| `pytest -x` | зупинитися на першому падінні |
| `pytest --lf` | лише ті, що впали минулого разу (`--last-failed`) |
| `pytest --ff` | спершу ті, що впали, потім решта |
| `pytest --co -q` | лише показати, що буде зібрано (`--collect-only`) |
| `pytest --durations=5` | п'ять найповільніших |
| `pytest -s` | не перехоплювати `print` |

Ті самі команди на зламаному `reading_time`:

```text
$ pytest -q -x tests
FAILED tests/test_text.py::test_reading_time_table[one-word] - AssertionError...
!!!!!!!!!!!!!!!!!!!!!!!!!! stopping after 1 failures !!!!!!!!!!!!!!!!!!!!!!!!!!!
1 failed, 49 passed, 1 skipped, 1 deselected in 0.47s
$ pytest -q --lf
FAILED tests/test_text.py::test_reading_time_table[just-above] - AssertionErr...
2 failed in 0.09s
```

??? question "Подумай: `-x` зупинився на першому падінні — `[one-word]`. Чому ж `--lf` запустив два тести, а не один?"
    Бо pytest пам'ятає всі падіння з попередніх прогонів, доки тест не пройде. `[just-above]` упав ще в повному прогоні раніше, а прогін з `-x` до нього просто не дійшов. Тож `--lf` запустив обидва тести, що впали в попередніх прогонах.

Після виправлення `pytest -q --lf` запускає лише ці два: `2 passed in 0.06s`. Список падінь pytest зберігає в `.pytest_cache/` (вона в `.gitignore`). `-p no:cacheprovider` вимикає кеш зовсім — тоді `--lf` нічого не пам'ятає.

```text
$ pytest -q -k "slugify and not rejects"
4 passed, 66 deselected in 0.19s
```

`-k` шукає підрядок в імені тесту, разом з іменем модуля, класу й `ids` випадку; підтримує `and`, `or`, `not` і дужки.

## Тести в стилі `unittest` { #unittest }

pytest — не єдиний спосіб. У стандартній бібліотеці є `unittest`: тести як методи класу-нащадка `TestCase`, перевірки — методами `assert…`:

```python title="tests/test_unittest_style.py"
class ReadingTimeTest(unittest.TestCase):
    def setUp(self) -> None:                 # перед кожним тестом — як фікстура
        self.text = "слово " * 201

    def test_rounds_up(self) -> None:
        self.assertEqual(reading_time(self.text), 2)

    def test_wpm_must_be_positive(self) -> None:
        with self.assertRaises(ValueError):
            reading_time(self.text, wpm=-1)
```

| pytest | unittest |
|---|---|
| `assert a == b` | `self.assertEqual(a, b)` |
| `assert x` / `assert not x` | `self.assertTrue(x)` / `self.assertFalse(x)` |
| `assert a in b` | `self.assertIn(a, b)` |
| `pytest.raises(E, match=…)` | `self.assertRaises(E)`, `self.assertRaisesRegex(E, …)` |
| `pytest.approx` | `self.assertAlmostEqual(a, b, places=…)` |
| фікстура | `setUp` / `tearDown`, `setUpClass` |

??? question "Подумай: навіщо в `unittest` окремий метод для кожної перевірки — `assertEqual`, `assertIn`, — якщо в Python є `assert`?"
    Щоб показати значення при падінні. Звичайний `assert` без pytest дає голий `AssertionError` — це ми бачили в простому скрипті. `assertEqual(a, b)` знає обидва значення і друкує їх. pytest розв'язав ту саму задачу інакше: переписує сам `assert`, тож окремі методи не потрібні.

pytest запускає й такі тести, тож обирати не доводиться: цей стиль зустрінеш у старих проєктах і в Django (`django.test.TestCase` — нащадок `unittest.TestCase`). Фікстури pytest у методи `TestCase` не передаються. Для нового коду pytest зручніший: звичайний `assert`, фікстури за іменем, `parametrize`.

## Структура тестів { #layout }

```text
examples/testing/
├── pytest.ini              ← testpaths, pythonpath, markers, addopts
├── newsapp/                ← код застосунку
├── tests/
│   ├── __init__.py         ← tests — пакет: from tests.fakes import FakeMailer
│   ├── conftest.py         ← фікстури для всіх тестів папки
│   ├── fakes.py            ← допоміжний код (не test_*.py — pytest його не збирає)
│   └── test_*.py
└── demos/                  ← поза testpaths: запускається лише явно
```

- **`pythonpath = .`** у `pytest.ini` — `import newsapp` працює без `pip install -e .` і з будь-якої папки запуску.
- **`testpaths`** — що збирати, коли запускаєш просто `pytest`. Усе поза ним (`demos/`, скрипти) pytest не чіпає, але явний шлях `pytest demos/test_failures.py` працює.
- **Ім'я тестового модуля має бути унікальним**, якщо в папках немає `__init__.py`: два `test_api.py` у різних папках дадуть помилку збирання `import file mismatch`.
- Більші проєкти ділять `tests/` на шари — `unit/` і `integration/` — і ставлять маркер за назвою папки ([так зроблено в News Hub](#news-hub)).

## У News Hub { #news-hub }

- **Шари й маркери за папкою.** `tests/unit/` і `tests/integration/`, а маркер ставить хук `pytest_collection_modifyitems` з назви папки, — [крок 5, «Unit та integration тести»](../tutorials/05_api_testing/test_layers.md#marker-hook). `pytest -m unit` у [`steps/12_ci_cd`](https://github.com/NikoriakViktor/news_hub/tree/main/steps/12_ci_cd) запускає лише unit-шар із кількох сотень тестів; актуальні числа — у [контрольній точці кроку 12](../tutorials/12_ci_cd/checkpoint.md#check).
- **`addopts` вимикає дорогі тести.** У кроці 12 `addopts = -m "not llm and not docker"`: справжні виклики LLM ([крок 7](../tutorials/07_llm_api/index.md)) і збірка образу ([крок 10](../tutorials/10_docker/index.md)) не запускаються випадково. Звичайний прогін проходить сотні тестів і пропускає кілька позначених — їх запускають окремо: `pytest -m llm` і `pytest -m docker` ([контрольна точка кроку 12](../tutorials/12_ci_cd/checkpoint.md#check)).
- **`skipif` за оточенням.** Docker-тести мають `pytestmark = pytest.mark.skipif(not docker_available(), reason="немає Docker")` на весь модуль ([`tests/docker/test_image.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/12_ci_cd/tests/docker/test_image.py)).
- **`parametrize` з `ids`** — у тестах мережевих помилок: `ids=["403", "timeout", "connection-reset"]` ([крок 5, «Мок aiohttp»](../tutorials/05_api_testing/mock_network.md#network-errors)).
- **Порядок у CI**: спершу `pytest -m unit -q` (падають за секунди), потім `pytest -q` ([`.github/workflows/news_hub.yml`](https://github.com/NikoriakViktor/news_hub/blob/main/.github/workflows/news_hub.yml)).

На відміну від прикладу, `pytest.ini` News Hub не має `--strict-markers`: невідомий маркер там дасть лише попередження ([крок 5, «маркери оголошено в `pytest.ini`»](../tutorials/05_api_testing/test_layers.md#pytest-ini)).

## Типові помилки { #mistakes }

| Помилка | Наслідок | Як правильно |
|---|---|---|
| тест без `assert`: `reading_time(text) == 1` | порівняння обчислено й викинуто; тест зелений завжди | `assert reading_time(text) == 1` |
| кілька рядків у `with pytest.raises` | тест пройде, якщо виняток кинув не той рядок | у `with` — лише рядок, що має кинути |
| `pytest.raises(ValueError)` без `match` | пройде з будь-яким `ValueError`, навіть з чужого коду | `match="частина повідомлення"` |
| `==` для `float` | `0.1 + 0.2 == 0.3` — `False` | `pytest.approx` |
| перевірено лише «зручний» випадок | баг на межі не видно | 0, 1, рівно на межі, ±1, найменше дозволене |
| кирилиця в `parametrize` без `ids` | імена `Ур…`, незручно для `-k` | `ids=[...]` |
| маркер не зареєстровано | попередження; з `--strict-markers` — помилка збирання | `markers =` у `pytest.ini` |
| файл `tests_text.py` або `check_text.py` | pytest його не збирає, тести «зникли» | `test_*.py`; перевір `pytest --co -q` |
| клас `TestSomething` з `__init__` | pytest пропускає клас з попередженням | без `__init__`; підготовка — у фікстурах |
| `assert` у допоміжному модулі | `AssertionError` без значень | `pytest.register_assert_rewrite` або перевірка в тесті |

## Налагодження { #debugging }

- **Тест не запустився.** `pytest --co -q` показує, що зібрано. Немає в списку — перевір ім'я файлу й функції, `testpaths`, `-k`/`-m`/`addopts` (`deselected` у підсумку).
- **`ModuleNotFoundError: newsapp`.** Немає `pythonpath = .` у `pytest.ini`, або pytest запущено не з папки проєкту (`rootdir:` у шапці звіту каже, звідки він узяв налаштування).
- **Потрібні подробиці різниці.** `-vv` — повний diff без скорочень `...`; `-l` (`--showlocals`) — локальні змінні в трасуванні; `--tb=short` або `--tb=line` — коротше.
- **Зупинитися в місці падіння.** `pytest --pdb` відкриває налагоджувач на першому падінні; `breakpoint()` у тесті — там, де треба (`-s` не потрібен: pytest сам вимикає перехоплення виводу).
- **`print` не видно.** pytest перехоплює вивід і показує його лише для тестів, що впали; `-s` вимикає перехоплення.
- **Тест «то падає, то ні».** Запусти його окремо (`-k`), потім увесь файл, потім усе: якщо окремо зелений, а разом червоний — тести ділять стан ([фікстури, scope](fixtures.md#scope)).

## Перевір себе { #questions }

1. Що незручно в перевірках на `assert` у звичайному скрипті? Назви три речі.
2. Чому тест на 400 слів пройшов на зламаному `reading_time`, а тест на одне слово — ні?
3. Що показують рядки `where` у звіті про падіння?
4. Чому в `with pytest.raises(...)` має бути один рядок?
5. Навіщо `ids` у `parametrize`, якщо pytest і так дає імена випадкам?
6. Що станеться з `@pytest.mark.slwo` без `--strict-markers` і з ним?
7. Як запустити лише тести, що впали минулого разу? Де pytest це пам'ятає?
8. Чим випадок `wpm=1` важливий, якщо вже є тест на `wpm=0`?
9. Чи можна змішувати тести `unittest.TestCase` і pytest в одному проєкті?

??? success "Відповіді"

    1. Не видно значень (`AssertionError` без подробиць); перше падіння зупиняє решту перевірок; збирати, запускати й підсумовувати перевірки треба вручну.
    2. `round(2.0)` і `math.ceil(2.0)` однакові, а для одного слова `round(0.005)` дає `0`, `ceil` — `1`. Баг проявляється лише біля межі округлення.
    3. Звідки взялося значення: виклик функції з аргументами, що його повернув (`0 = reading_time('слово ')`).
    4. Інакше тест пройде, навіть якщо виняток кинув інший рядок — а той, що перевіряється, не виконався зовсім.
    5. Без `ids` pytest екранує кирилицю (`У…`), імена стають нечитабельними і незручними для `-k`.
    6. Без — попередження `PytestUnknownMarkWarning`, тест виконується, але не потрапляє в `-m slow`. З — помилка збирання.
    7. `pytest --lf`; список падінь — у `.pytest_cache/`.
    8. Це межа з іншого боку: найменше дозволене значення. Без цього тесту зміна `<= 0` на `<= 1` лишилася б непоміченою.
    9. Так: pytest запускає і `TestCase`. Але фікстури pytest у методи `TestCase` не передаються.

## Що далі { #next }

[pytest fixtures: приклади, scope, yield і conftest.py](fixtures.md) — звідки тест бере дані й ресурси і як за ним прибрати.

**Джерела:** pytest — [Get Started](https://docs.pytest.org/en/stable/getting-started.html), [How to write and report assertions](https://docs.pytest.org/en/stable/how-to/assert.html) (розділи «Assertions about expected exceptions», «Assertion introspection details»), [How to parametrize](https://docs.pytest.org/en/stable/how-to/parametrize.html), [How to mark test functions](https://docs.pytest.org/en/stable/how-to/mark.html), [How to use skip and xfail](https://docs.pytest.org/en/stable/how-to/skipping.html), [Good Integration Practices](https://docs.pytest.org/en/stable/explanation/goodpractices.html), [Usage and Invocations](https://docs.pytest.org/en/stable/how-to/usage.html), [`pytest.approx`](https://docs.pytest.org/en/stable/reference/reference.html#pytest-approx); Python — [`unittest`](https://docs.python.org/3/library/unittest.html); Django-книга — [pytest](https://nikoriak.dev/notes_chat_app/08_testing_and_quality/pytest_basics_full/), [основи тестування](https://nikoriak.dev/notes_chat_app/08_testing_and_quality/testing_foundations_full/).
