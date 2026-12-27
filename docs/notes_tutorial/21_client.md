---
title: "FastAPI: як згенерувати TypeScript-клієнт з OpenAPI"
description: "Як із OpenAPI-схеми FastAPI створити TypeScript-клієнт для фронтенду, щоб перейменоване поле одразу давало помилку, і як перевіряти контракт API тестом."
---

# FastAPI: як згенерувати TypeScript-клієнт з OpenAPI { #client }

**Коротко.** FastAPI сам описує API у файлі `/openapi.json`. Збережи його в git і згенеруй з нього TypeScript-клієнт: тоді перейменоване поле дасть помилку під час збірки сторінки, а не тихо зникне в користувача. Короткий тест порівнює збережену схему з поточною.

> Маршрут [«Zero to Hero: нотатки»](index.md) · розділ 21 з 24 · [← 20. Фронтенд: сторінка і CORS](20_frontend.md) · [22. FastAPI Cloud: деплой →](22_cloud.md)
> Код: [`web_02_client`](https://github.com/NikoriakViktor/news_hub/tree/main/examples/notes_api/web_02_client); головне: [`openapi.json`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/notes_api/web_02_client/openapi.json), [`export_openapi.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/notes_api/web_02_client/export_openapi.py), [`frontend/src/app.ts`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/notes_api/web_02_client/frontend/src/app.ts), [`tests/integration/test_contract.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/notes_api/web_02_client/tests/integration/test_contract.py).
> Теорія: [Документація FastAPI: Swagger /docs і OpenAPI](../03_fastapi_core/openapi.md).

> **Що ти винесеш з цього розділу.** Ти побачиш помилку, про яку не каже ніхто: усі тести зелені, сервер відповідає `200`, у консолі браузера порожньо, а в людини зникли галочки. Потім ти перетвориш `/openapi.json` з довідки на **контракт**: покладеш його в git, згенеруєш з нього клієнт для сторінки, і стара назва поля перестане компілюватися. Наприкінці один короткий тест не дасть контракту змінитися непомітно.

## Де ми зараз { #where }

Після [розділу 20](20_frontend.md) в API двоє клієнтів: мобільний застосунок Тараса і сторінка для Олени. Обидва написані руками. Кожен автор колись подивився в `/docs`, запам'ятав назви полів і вписав їх у свій код.

## Історія: «Чому все знову не зроблене?» { #story }

П'ятниця. Дмитро прибирає в `schemas.py`. Йому давно муляє поле `done`: у Django він назвав би його `is_done`, щоб одразу було видно, що це «так» або «ні». Зміна — один рядок:

```python
    done: bool = Field(serialization_alias="is_done", description="чи виконано", examples=[False])
```

`serialization_alias` змінює ім'я лише у відповіді: у коді поле лишається `done`, а клієнт отримує `is_done`.

`pytest` показує одну помилку, `test_crud`: він порівнює відповідь зі старим ім'ям. Дмитро виправляє назву і в тесті.

```text
119 passed, 2 skipped in 51.04s
```

Зелено. Він запускає нову версію і йде пити чай. Увечері дзвонить Олена:

— Дмитре, я цілий тиждень усе викреслювала. А тепер жодної галочки! Подзвонити мамі — не зроблено. І я ставлю галочку, а вона зникає.

Одразу за нею пише Тарас: «У мене в застосунку всі справи стали невиконані. Ти щось міняв?»

Дмитро відкриває сторінку. Три нотатки, галочок немає. Повідомлення про помилку немає. Консоль браузера порожня. У журналі сервера самі `200`.

```text
[{"id":1,"title":"Купити молоко","is_done":false,"content":""},{"id":2,"title":"Вивчити FastAPI","is_done":false,"content":""},{"id":3,"title":"Подзвонити мамі","is_done":true,"content":""}]
```

Третя нотатка виконана: дані цілі. Він питає в консолі браузера третю нотатку, що в ній у `done` і що в `is_done`:

```text
undefined
true
```

Ось і все. Сторінка читає `note.done`, такого поля більше немає, і JavaScript не свариться: він каже `undefined`. А `checked = undefined` означає «галочки немає».

??? question "Подумай: тести Дмитра були зелені. Вони погані?"
    Ні. `test_crud` чесно впав і показав, що відповідь змінилася. Але виправити тест і код в одному коміті — справа хвилини, і після цього тести знову підтверджують: сервер робить те, що написав Дмитро. Чи цього чекають **інші**, вони не знають. Про сторінку й застосунок Тараса в них жодного слова.

Дмитро повертає `done`, вибачається перед обома й сідає думати. Помилка прикра, але гірше інше: **ніхто не сказав про неї**. Дізналися від мами.

## Спроба: домовитися { #naive }

— Давай так, — пропонує Тарас. — Перед кожною зміною ти мені пишеш.

— А якщо забуду?

— Тоді запиши всі поля в документ, і я звірятиму.

Документ про поля вже є, і його ніхто не забуває оновити: FastAPI складає `/openapi.json` сам, з коду ([розділ 5](05_rules_docs.md)). Після перейменування там теж стояло б `is_done`. Але його ніхто не читав. Опис, який треба не забути прочитати, — той самий, що опис, який треба не забути написати.

Отже, читати його має програма.

## Ідея: креслення розетки { #idea }

Завод робить розетки, інший завод — вилки. Вони не дзвонять одне одному. У них є **креслення**: два отвори, такий-то діаметр, така-то відстань.

- **Креслення** — `openapi.json`: адреси, поля, типи.
- **Завод розеток** — API Дмитра.
- **Заводи вилок** — сторінка й застосунок Тараса. Вилку роблять **за кресленням**, а не на око.
- **Контролер** на заводі розеток — тест: готова розетка не така, як на кресленні, — партію не випускають.

Пересунути отвір можна. Але спершу треба змінити креслення, а це бачать усі. І стара вилка в нову розетку не влізе ще на заводі, а не вдома в людини.

```mermaid
flowchart TD
    subgraph one["1. Код API"]
        direction LR
        schema["schemas.py<br>Note.done"] --> exp["export_openapi.py"]
    end
    subgraph two["2. Контракт у git"]
        direction LR
        contract["openapi.json"] --> check{"тест:<br>збігається?"}
        check -->|ні| red["pytest червоний"]
    end
    subgraph three["3. Клієнт"]
        direction LR
        gen["src/client<br>згенеровано"] --> tsc{"app.ts знає<br>ці поля?"}
        tsc -->|так| dist["dist/assets/app.js"]
        tsc -->|ні| fail["не компілюється"]
    end
    one --> two --> three
    class schema,exp,contract,gen step;
    class check,tsc decision;
    class dist success;
    class red,fail error;
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
```

## Крок 1. Контракт — файл у git { #contract }

`/openapi.json` існує, лише поки працює сервер, і старої версії в нього не спитаєш. Дмитро зберігає його у файл:

```python title="web_02_client/export_openapi.py (фрагмент)"
CONTRACT = Path("openapi.json")

if __name__ == "__main__":
    CONTRACT.write_text(json.dumps(app.openapi(), ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")
    print(f"{CONTRACT}: {len(app.openapi()['paths'])} адрес")
```

```text
$ python export_openapi.py
openapi.json: 8 адрес
```

`app.openapi()` повертає той самий словник, що й адреса `/openapi.json`; запускати сервер не треба. `indent=2` потрібен не для краси: коли кожне поле стоїть в окремому рядку, `git diff` показує саме його.

## Крок 2. Людські назви методів { #operation-id }

У контракті кожна операція має ім'я, `operationId`. З нього генератор зробить назву функції. FastAPI складає його з імені функції, адреси й методу, щоб імена напевно не повторювалися:

```text
get    /notes             list_notes_notes_get
post   /notes             create_note_notes_post
get    /notes/{note_id}   get_note_notes__note_id__get
```

Клієнт вийшов би з функціями `listNotesNotesGet` і `getNoteNotesNoteIdGet`. Правильно, але читати це ніхто не захоче. У Дмитра імена функцій і так не повторюються, тож він бере лише їх:

```python title="web_02_client/notes_app/main.py (фрагмент)"
def operation_id(route: APIRoute) -> str:
    """Ім'я операції в openapi.json — ім'я функції. З нього генератор робить назву методу: list_notes → listNotes."""
    return route.name


app = FastAPI(
    ...
    generate_unique_id_function=operation_id,
)
```

Тепер `list_notes`, `create_note`, `get_note`. За унікальність відтепер відповідає Дмитро, і про це нагадує тест `test_operation_ids_are_unique_function_names`.

??? note "Глибше: приклад з офіційної сторінки і ендпоінт без тегу"
    [Офіційний приклад](https://fastapi.tiangolo.com/uk/advanced/generate-clients/#custom-generate-unique-id-function) додає до імені перший тег: `f"{route.tags[0]}-{route.name}"`. Це зручно, коли функції в різних роутерах звуться однаково. Але він розраховує, що тег є в кожного ендпоінта. Ми перевірили на застосунку з одним `/health` без тегу — він не запустився:

    ```text
        return f"{route.tags[0]}-{route.name}"
                  ~~~~~~~~~~^^^
    IndexError: list index out of range
    ```

    Якщо береш цей варіант, дай тег кожному ендпоінту.

## Крок 3. Клієнт за кресленням { #generate }

Дмитро створює папку `frontend/`: тут сторінка тепер **пишеться**, а в `dist/` складається готовою.

```text
web_02_client/
├── openapi.json                  контракт
├── export_openapi.py             записати контракт
├── frontend/
│   ├── package.json              інструменти й команди: client, build
│   ├── tsconfig.json
│   └── src/
│       ├── app.ts                сторінка, пишемо руками
│       └── client/               клієнт, згенеровано; руками не правимо
└── dist/assets/app.js            тепер його збирає npm run build
```

Клієнт з контракту робить [Hey API](https://heyapi.dev/), його радить і документація FastAPI:

```bash
cd frontend
npm install
npx @hey-api/openapi-ts -i ../openapi.json -o src/client
```

```text
@hey-api/openapi-ts v0.99.0

[Job 1] ~ Generating...
[Job 1]   [1] ../openapi.json
[Job 1] ✓ ./src/client · 4 files · 241ms
```

(Прогін був у контейнері `node:22-slim`; потрібен Node 22.18 або новіший. Команду без Node на комп'ютері подано в [README кроку](https://github.com/NikoriakViktor/news_hub/blob/main/examples/notes_api/web_02_client/README.md).) Довгу команду записано в `package.json`, далі вистачить `npm run client`.

З'явився опис нотатки, якого Дмитро не писав:

```typescript title="web_02_client/frontend/src/client/types.gen.ts (фрагмент, без коментарів)"
export type Note = {
    id: number;
    title: string;
    done: boolean;
    content: string;
};
```

Це **TypeScript** — JavaScript з типами. Про нього досить думати як про анотації в Python разом з `mypy`: типи перевіряє окрема програма до запуску, а сам браузер їх не бачить. Тому файл `.ts` треба перевірити і зібрати у звичайний `.js`:

```json title="web_02_client/frontend/package.json (фрагмент)"
"client": "openapi-ts -i ../openapi.json -o src/client",
"build": "tsc --noEmit && esbuild src/app.ts --bundle --format=esm --outfile=../dist/assets/app.js"
```

`tsc` перевіряє типи; `&&` означає «і лише якщо все гаразд»; `esbuild` складає `app.ts` разом з клієнтом в один файл.

Сторінка майже та сама. Змінилися запити: замість адрес рядками — функції.

=== "Було: `app.js`"

    ```javascript
    const notes = await call("/notes");
    ...
    sendJson("PATCH", `/notes/${note.id}`, { done: done.checked })
    ```

=== "Стало: `app.ts`"

    ```typescript
    const notes = await take(listNotes());
    ...
    take(updateNote({ path: { note_id: note.id }, body: { done: done.checked } }))
    ```

`take` — наша маленька функція: повертає дані, а помилку перетворює на текст для людини, як робив `call`. Токен клієнт додає сам, бо в контракті написано, які операції його вимагають:

```typescript title="web_02_client/frontend/src/app.ts (фрагмент)"
client.setConfig({ auth: () => sessionStorage.getItem(TOKEN) ?? undefined });
```

```text
$ npm run build
  ../dist/assets/app.js  25.9kb
⚡ Done in 13ms
```

Ту саму прогулянку сторінкою з [розділу 20](20_frontend.md#result) ми повторили в справжньому браузері: вхід, список, нотатка, оновлення, `429`. Для Олени не змінилося нічого.

??? question "Подумай: згенерований клієнт комітити чи додати в `.gitignore`, як усе, що можна зробити заново?"
    Обидва варіанти живі. Ми комітимо, бо він малий (17 файлів, близько 75 КБ) і дає дві речі: `git diff` показує, як зміна API дійшла до клієнта, а зібрати сторінку можна без кроку генерації. Ціна — у файлах не можна нічого правити руками: наступний `npm run client` усе перезапише. Папку `node_modules/` не комітимо ніколи: її відновлює `npm install`.

??? note "Глибше: чому версії в `package.json` записано точно"
    У документації команда коротка: `npx @hey-api/openapi-ts …`, без `npm install`. Ми спробували її в порожній папці з версією 0.99.0, і вона впала:

    ```text
    TypeError: Cannot read properties of undefined (reading 'AnyKeyword')
    ```

    Генератор працює з пакетом `typescript`, а `npx` узяв до нього найновіший, сьомий, з яким ця версія генератора ще не сумісна. З `typescript` 6.0.3 усе гаразд. Тому в `package.json` стоять точні версії (`0.99.0`, `6.0.3`, `0.28.2`), а `package-lock.json` фіксує решту.

    Блок `overrides` там само — з іншої причини: `npm audit` знайшов відомі вразливості в трьох пакетах, від яких залежить генератор, і ми попросили їхні виправлені версії. Після цього — `found 0 vulnerabilities`.

## Крок 4. Та сама п'ятниця ще раз { #rename-again }

Дмитро повторює своє перейменування навмисно: `serialization_alias="is_done"`, оновити контракт, оновити клієнт, зібрати.

```bash
python export_openapi.py
cd frontend
npm run client
npm run build
```

```text
> tsc --noEmit && esbuild src/app.ts --bundle --format=esm --outfile=../dist/assets/app.js

src/app.ts(31,25): error TS2339: Property 'done' does not exist on type 'Note'.
```

Рядок 31 — `done.checked = note.done`. Те саме місце, через яке зникли галочки. Тоді воно сказало `undefined` мамі, тепер каже «такого поля немає» Дмитрові. Збирання зупинилося, у `dist` лишилася стара робоча сторінка.

??? question "Подумай: чи допоміг би TypeScript без згенерованого клієнта, якби Дмитро описав `type Note` руками?"
    Ні. У ручному описі лишилося б `done: boolean`, і компілятор підтвердив би: усе гаразд. Типи перевіряють код за описом. Щоб це мало сенс, опис мусить приходити від сервера, а не з пам'яті.

## Крок 5. Тест, який не дає забути { #contract-test }

Лишилася дірка. Усе вище спрацює, якщо Дмитро **згадає** запустити `export_openapi.py`. А він уже раз забув. Тому останнє слово — за тестом:

```python title="web_02_client/tests/integration/test_contract.py (фрагмент)"
def test_contract_is_up_to_date(app) -> None:
    saved = json.loads(Path("openapi.json").read_text(encoding="utf-8"))
    assert app.openapi() == saved, HINT
```

Знову перейменування, знову виправлений `test_crud`, але цього разу контракт «забули»:

```text
E       AssertionError: API змінилося, а openapi.json — ні. Якщо зміна навмисна: python export_openapi.py, потім cd frontend && npm run client && npm run build. І попередь тих, хто користується API.
...
1 failed, 120 passed, 2 skipped in 101.30s (0:01:41)
```

А якщо оновити файл, зміна потрапляє в `git diff` поруч з кодом:

```diff
-          "done": {
+          "is_done": {
             "type": "boolean",
-            "title": "Done",
+            "title": "Is Done",
...
         "required": [
           "id",
           "title",
-          "done",
+          "is_done",
           "content"
         ],
```

Тепер не помітити її важко. Мінус біля поля в `openapi.json` означає одне: у когось щось перестане працювати.

## То як перейменувати? { #safe-rename }

Дмитро показує Тарасові цей `diff`.

— Сторінку я виправлю за хвилину, — каже Дмитро. — Вона в мене на сервері, наступне оновлення — і в Олени вже нова.

— А мій застосунок стоїть у людей на телефонах, — каже Тарас. — Вони оновлять його за місяць. Або ніколи.

Тому поле не перейменовують. Поруч з'являється нове, а старе ще живе й позначене як застаріле:

```python
    done: bool = Field(description="чи виконано", examples=[False], deprecated=True)
    ...

    @computed_field(description="чи виконано")
    @property
    def is_done(self) -> bool:
        return self.done
```

Ми зробили це в копії проєкту: у контракті з'явилося `is_done`, біля `done` — `"deprecated": true`, у клієнті над ним — `@deprecated`, а сторінка зібралася без жодної зміни. **Додати поле — безпечно, прибрати чи перейменувати — ні.**

У самому кроці Дмитро не зробив нічого з цього: лишив `done`. Гарніша назва не варта того, щоб місяць носити дві.

> **Контрольна точка.** `pytest --cov -q` у `web_02_client` — 121 тест пройшов, 2 пропущено (чекають справжнього Redis), покриття 100 %. Node для тестів і запуску не потрібен: зібрана сторінка лежить у `dist/`.

## Що змінилося { #diff }

```text
web_02_client (порівняно з web_01_frontend):
  + openapi.json, export_openapi.py         контракт і скрипт, що його записує
  notes_app/main.py                         + operation_id, generate_unique_id_function
  + frontend/                               package.json, tsconfig.json, src/app.ts, src/client/ (згенеровано)
  dist/assets/app.js                        тепер збирає npm run build
  .gitignore                                + node_modules/
  + tests/integration/test_contract.py      2 тести
```

Відповіді API не змінилися жодним полем.

## Django-версія { #django }

Сам Django контракту не має. У DRF його дає окремий пакет [drf-spectacular](https://drf-spectacular.readthedocs.io/en/latest/readme.html). Далі все однаково: генераторові байдуже, хто написав опис.

| | FastAPI | Django + DRF |
|---|---|---|
| звідки контракт | вбудовано: `app.openapi()` | пакет `drf-spectacular` |
| записати у файл | свій скрипт на кілька рядків | `python manage.py spectacular --file schema.yml` |
| звідки типи відповіді | анотація `-> Note` | серіалізатор view; де його не видно — `@extend_schema` |
| ім'я операції | `generate_unique_id_function` | `@extend_schema(operation_id=...)` |
| клієнт | той самий `openapi-ts` | той самий `openapi-ts` |

Команди Django-стовпця взято з документації пакета, у цій книзі ми їх не запускали.

## Чого це не вирішує { #limits }

- **Не оновлює чужі застосунки.** Контракт попереджає автора, а не телефон, на якому стоїть стара версія.
- **Не бачить змісту.** Якщо `done` почне означати «прочитано», контракт не зміниться: поле те саме, тип той самий. Зміст стережуть звичайні тести.
- **Не змушує перегенерувати клієнт.** Тест порівнює застосунок і `openapi.json`, але не `openapi.json` і `src/client`. Перше завдання нижче — саме про це.
- **Може почервоніти без твоєї зміни.** Опис складає FastAPI, і нова його версія може складати трохи інакше. Тоді переглянь `git diff openapi.json`, і якщо поля на місці, запиши файл наново.

## Що спробувати { #try }

1. Виконай `npm run client`, а тоді `git status`. Нових змін немає? Отже, клієнт відповідає контракту. Зміни щось у `src/client/types.gen.ts` руками й повтори.
2. Прибери поле `content` з `Note` і пройди весь шлях до `npm run build`. Який рядок `app.ts` не компілюється?
3. Додай у `NoteStats` поле `percent`. Який тест почервонів і чи довелося міняти `app.ts`?
4. Тарас пише не на TypeScript. Знайди свою мову в списку [OpenAPI Generator](https://openapi-generator.tech/docs/generators): з того самого `openapi.json` клієнт можна зробити і для неї.

## Перевір себе { #questions }

??? question "Чому після перейменування поля сторінка не показала жодної помилки?"
    Запит вдався (`200`), JSON правильний, а читання поля, якого немає, у JavaScript — не помилка: виходить `undefined`. Порожня галочка виглядає точнісінько як «не зроблено».

??? question "Чим `openapi.json` у git кращий за адресу `/openapi.json`?"
    Адреса показує лише те, що є зараз. Файл пам'ятає, що було, тож зміну видно в `git diff`, з нею можна порівняти застосунок у тесті, а клієнт згенерувати без запущеного сервера.

??? question "Тест контракту червоний. Дмитро, не читаючи, запускає `export_openapi.py`, і все зелене. Навіщо тоді тест?"
    Щоб зміна не пройшла **непомітно**. Заборонити її він не може. Але тепер вона лежить у коміті окремими рядками, і той, хто переглядає код, побачить мінус біля чужого поля. Рішення лишається за людиною.

??? question "Чому `generate_unique_id_function` повертає лише ім'я функції і яка в цього ціна?"
    Щоб методи клієнта звалися `listNotes`, а не `listNotesNotesGet`. Ціна: якщо в двох роутерах з'являться функції з однаковим ім'ям, ідентифікатори збіжаться. Раніше від цього захищав FastAPI, тепер — наш тест.

??? question "Яка зміна зламає клієнтів: нове поле у відповіді, нове необов'язкове поле в запиті, нове обов'язкове поле в запиті?"
    Лише остання. Зайве поле у відповіді старий клієнт не помітить, про необов'язкове в запиті не знає і не мусить. А обов'язкового він не надішле — і отримає `422`.

## Що далі { #next }

**Точка росту.** Сторінка й API тепер говорять однією мовою, а Олена знову бачить свої галочки. Але все це живе на ноутбуці Дмитра, а Тарас уже просить посилання для знайомих. Як за дві команди отримати адресу в інтернеті і що перевірити до них — у [розділі 22](22_cloud.md).

**Офіційна документація:** [Генерація SDK](https://fastapi.tiangolo.com/uk/advanced/generate-clients/) — клієнт з OpenAPI, Hey API, назви методів і `generate_unique_id_function`; [operationId у налаштуваннях ендпоінта](https://fastapi.tiangolo.com/uk/advanced/path-operation-advanced-configuration/#openapi-operationid) — як задати ім'я одній операції; [Розширення OpenAPI](https://fastapi.tiangolo.com/uk/how-to/extending-openapi/) — звідки береться `app.openapi()`; [Hey API](https://heyapi.dev/) — налаштування генератора; [Pydantic: псевдоніми](https://docs.pydantic.dev/latest/concepts/alias/) — `serialization_alias`.
