---
title: "FastAPI: Generate a TypeScript Client from OpenAPI"
description: "How to generate a TypeScript client from a FastAPI OpenAPI schema so that a renamed field gives an error at once, and how to check the API contract in a test."
---

# FastAPI: Generate a TypeScript Client from OpenAPI { #client }

**In short.** FastAPI describes the API itself in `/openapi.json`. Keep that file in git and generate a TypeScript client from it: then a renamed field gives an error when the page is built instead of silently disappearing for the user. A short test compares the saved schema with the current one.

> Route ["Zero to Hero: Notes"](index.md) · chapter 21 of 24 · [← 20. Frontend: a Page and CORS](20_frontend.md) · [22. FastAPI Cloud: Deployment →](22_cloud.md)
> Code: [`web_02_client`](https://github.com/NikoriakViktor/news_hub/tree/main/examples/notes_api/web_02_client); the main files: [`openapi.json`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/notes_api/web_02_client/openapi.json), [`export_openapi.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/notes_api/web_02_client/export_openapi.py), [`frontend/src/app.ts`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/notes_api/web_02_client/frontend/src/app.ts), [`tests/integration/test_contract.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/notes_api/web_02_client/tests/integration/test_contract.py).
> Theory: [OpenAPI: an API description from the code](../03_fastapi_core/openapi.md).

> **What you will take away from this chapter.** You will see a bug that nobody tells you about: all tests are green, the server answers `200`, the browser console is empty, and a person's checkmarks are gone. Then you will turn `/openapi.json` from reference material into a **contract**: you will put it into git, generate a client for the page from it, and the old field name will stop compiling. At the end, one short test will keep the contract from changing unnoticed.

## Where we are { #where }

After [chapter 20](20_frontend.md) the API has two clients: Taras's mobile app and the page for Olena. Both are written by hand. Each author once looked at `/docs`, remembered the field names and typed them into their own code.

## Story: "Why is everything not done again?" { #story }

Friday. Dmytro tidies up `schemas.py`. The `done` field has bothered him for a long time: in Django he would have called it `is_done`, so that you see at once it is a yes or a no. The change is one line:

```python
    done: bool = Field(serialization_alias="is_done", description="чи виконано", examples=[False])
```

`serialization_alias` changes the name only in the response: in the code the field is still `done`, and the client receives `is_done`. (The description `чи виконано` means "whether it is done".)

`pytest` shows one failure, `test_crud`: it compares the response with the old name. Dmytro fixes the name in the test too.

```text
119 passed, 2 skipped in 51.04s
```

Green. He starts the new version and goes to have some tea. In the evening Olena calls:

"Dmytro, I've been crossing things off all week. And now there's not a single tick! 'Call mum' is not done. And when I tick a box, the tick disappears."

Right after that Taras writes: "All the tasks in my app have become not done. Did you change something?"

Dmytro opens the page. Three notes, no ticks. No error message. The browser console is empty. The server log shows nothing but `200`.

```text
[{"id":1,"title":"Купити молоко","is_done":false,"content":""},{"id":2,"title":"Вивчити FastAPI","is_done":false,"content":""},{"id":3,"title":"Подзвонити мамі","is_done":true,"content":""}]
```

The third note is done: the data is intact. In the browser console he asks the third note what it has in `done` and what in `is_done`:

```text
undefined
true
```

That is all. The page reads `note.done`, there is no such field anymore, and JavaScript does not complain: it says `undefined`. And `checked = undefined` means "no tick".

??? question "Think: Dmytro's tests were green. Are they bad tests?"
    No. `test_crud` failed honestly and showed that the response had changed. But fixing the test and the code in one commit takes a minute, and after that the tests confirm again: the server does what Dmytro wrote. Whether **others** expect that, they do not know. They do not say a word about the page or Taras's app.

Dmytro brings `done` back, apologizes to both and sits down to think. The bug is annoying, but something else is worse: **nobody told him about it**. He found out from his mum.

## Attempt: agree with each other { #naive }

"Let's do it this way," Taras suggests. "You write to me before every change."

"And if I forget?"

"Then write all the fields down in a document, and I'll check against it."

A document about the fields already exists, and nobody forgets to update it: FastAPI builds `/openapi.json` by itself, from the code ([chapter 5](05_rules_docs.md)). After the rename it would also say `is_done`. But nobody read it. A description you have to remember to read is no better than a description you have to remember to write.

So a program has to read it.

## Idea: the drawing of a socket { #idea }

One factory makes sockets, another makes plugs. They do not phone each other. They have a **drawing**: two holes, this diameter, this distance.

- The **drawing** is `openapi.json`: addresses, fields, types.
- The **socket factory** is Dmytro's API.
- The **plug factories** are the page and Taras's app. A plug is made **from the drawing**, not by eye.
- The **inspector** at the socket factory is a test: if the finished socket does not match the drawing, the batch is not released.

A hole can be moved. But first you have to change the drawing, and everyone sees that. And an old plug will fail to fit the new socket while still at the factory, not in someone's home.

```mermaid
flowchart TD
    subgraph one["1. API code"]
        direction LR
        schema["schemas.py<br>Note.done"] --> exp["export_openapi.py"]
    end
    subgraph two["2. Contract in git"]
        direction LR
        contract["openapi.json"] --> check{"test:<br>do they match?"}
        check -->|no| red["pytest is red"]
    end
    subgraph three["3. Client"]
        direction LR
        gen["src/client<br>generated"] --> tsc{"app.ts knows<br>these fields?"}
        tsc -->|yes| dist["dist/assets/app.js"]
        tsc -->|no| fail["does not compile"]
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

## Step 1. The contract is a file in git { #contract }

`/openapi.json` exists only while the server is running, and you cannot ask it for the old version. Dmytro saves it to a file:

```python title="web_02_client/export_openapi.py (fragment)"
CONTRACT = Path("openapi.json")

if __name__ == "__main__":
    CONTRACT.write_text(json.dumps(app.openapi(), ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")
    print(f"{CONTRACT}: {len(app.openapi()['paths'])} адрес")
```

```text
$ python export_openapi.py
openapi.json: 8 адрес
```

(`адрес` means "addresses".) `app.openapi()` returns the same dictionary as the `/openapi.json` address; there is no need to start the server. `indent=2` is not there for looks: when every field is on its own line, `git diff` shows exactly that line.

## Step 2. Human names for the methods { #operation-id }

In the contract every operation has a name, `operationId`. The generator makes a function name from it. FastAPI builds it from the function name, the address and the method, so that the names are sure not to repeat:

```text
get    /notes             list_notes_notes_get
post   /notes             create_note_notes_post
get    /notes/{note_id}   get_note_notes__note_id__get
```

The client would come out with the functions `listNotesNotesGet` and `getNoteNotesNoteIdGet`. Correct, but nobody would want to read that. Dmytro's function names do not repeat anyway, so he takes only them:

```python title="web_02_client/notes_app/main.py (fragment)"
def operation_id(route: APIRoute) -> str:
    """The operation name in openapi.json is the function name. The generator builds the method name from it: list_notes → listNotes."""
    return route.name


app = FastAPI(
    ...
    generate_unique_id_function=operation_id,
)
```

Now it is `list_notes`, `create_note`, `get_note`. From now on Dmytro is responsible for uniqueness, and the test `test_operation_ids_are_unique_function_names` reminds him of that.

??? note "Deeper: the example from the official page and an endpoint without a tag"
    [The official example](https://fastapi.tiangolo.com/advanced/generate-clients/#custom-generate-unique-id-function) adds the first tag to the name: `f"{route.tags[0]}-{route.name}"`. This is handy when functions in different routers have the same names. But it expects every endpoint to have a tag. We checked it on an application with one `/health` without a tag, and it did not start:

    ```text
        return f"{route.tags[0]}-{route.name}"
                  ~~~~~~~~~~^^^
    IndexError: list index out of range
    ```

    If you take this option, give every endpoint a tag.

## Step 3. A client made from the drawing { #generate }

Dmytro creates a `frontend/` folder: the page is now **written** here, and the finished one is put into `dist/`.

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

The notes in the tree say, from top to bottom: the contract; the script that writes the contract; the tools and commands (`client`, `build`); the page, written by hand; the client, generated, not edited by hand; and the file that `npm run build` now produces.

The client is made from the contract by [Hey API](https://heyapi.dev/), which the FastAPI documentation also recommends:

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

(The run was in a `node:22-slim` container; you need Node 22.18 or newer. A command for a computer without Node is in [the step's README](https://github.com/NikoriakViktor/news_hub/blob/main/examples/notes_api/web_02_client/README.md).) The long command is written down in `package.json`, so from now on `npm run client` is enough.

A description of a note appeared that Dmytro did not write:

```typescript title="web_02_client/frontend/src/client/types.gen.ts (fragment, without comments)"
export type Note = {
    id: number;
    title: string;
    done: boolean;
    content: string;
};
```

This is **TypeScript**, JavaScript with types. It is enough to think of it like annotations in Python together with `mypy`: a separate program checks the types before running, and the browser itself does not see them. So a `.ts` file has to be checked and built into ordinary `.js`:

```json title="web_02_client/frontend/package.json (fragment)"
"client": "openapi-ts -i ../openapi.json -o src/client",
"build": "tsc --noEmit && esbuild src/app.ts --bundle --format=esm --outfile=../dist/assets/app.js"
```

`tsc` checks the types; `&&` means "and only if everything is fine"; `esbuild` puts `app.ts` together with the client into one file.

The page is almost the same. The requests changed: functions instead of addresses as strings.

=== "Before: `app.js`"

    ```javascript
    const notes = await call("/notes");
    ...
    sendJson("PATCH", `/notes/${note.id}`, { done: done.checked })
    ```

=== "After: `app.ts`"

    ```typescript
    const notes = await take(listNotes());
    ...
    take(updateNote({ path: { note_id: note.id }, body: { done: done.checked } }))
    ```

`take` is our own small function: it returns the data and turns an error into text for a person, as `call` did. The client adds the token by itself, because the contract says which operations require it:

```typescript title="web_02_client/frontend/src/app.ts (fragment)"
client.setConfig({ auth: () => sessionStorage.getItem(TOKEN) ?? undefined });
```

```text
$ npm run build
  ../dist/assets/app.js  25.9kb
⚡ Done in 13ms
```

We repeated the same walk through the page from [chapter 20](20_frontend.md#result) in a real browser: login, the list, a note, a reload, `429`. For Olena nothing changed.

??? question "Think: should the generated client be committed or added to `.gitignore`, like everything that can be made again?"
    Both options are alive. We commit it, because it is small (17 files, about 75 KB) and gives two things: `git diff` shows how an API change reached the client, and the page can be built without the generation step. The price: you must not edit anything in these files by hand, because the next `npm run client` overwrites it all. The `node_modules/` folder we never commit: `npm install` restores it.

??? note "Deeper: why the versions in `package.json` are written exactly"
    In the documentation the command is short: `npx @hey-api/openapi-ts …`, without `npm install`. We tried it in an empty folder with version 0.99.0, and it failed:

    ```text
    TypeError: Cannot read properties of undefined (reading 'AnyKeyword')
    ```

    The generator works with the `typescript` package, and `npx` took the newest one for it, the seventh, which this version of the generator is not yet compatible with. With `typescript` 6.0.3 everything is fine. That is why `package.json` has exact versions (`0.99.0`, `6.0.3`, `0.28.2`), and `package-lock.json` pins the rest.

    The `overrides` block in the same file is there for another reason: `npm audit` found known vulnerabilities in three packages the generator depends on, and we asked for their fixed versions. After that it says `found 0 vulnerabilities`.

## Step 4. The same Friday once more { #rename-again }

Dmytro repeats his rename on purpose: `serialization_alias="is_done"`, update the contract, update the client, build.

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

Line 31 is `done.checked = note.done`. The very place because of which the ticks disappeared. Back then it said `undefined` to his mum; now it says "there is no such field" to Dmytro. The build stopped, and the old working page stayed in `dist`.

??? question "Think: would TypeScript have helped without a generated client, if Dmytro had described `type Note` by hand?"
    No. The hand-written description would still say `done: boolean`, and the compiler would confirm that everything is fine. Types check the code against a description. For that to make sense, the description has to come from the server, not from memory.

## Step 5. A test that does not let you forget { #contract-test }

One hole is left. Everything above works if Dmytro **remembers** to run `export_openapi.py`. And he has already forgotten once. So the last word belongs to a test:

```python title="web_02_client/tests/integration/test_contract.py (fragment)"
def test_contract_is_up_to_date(app) -> None:
    saved = json.loads(Path("openapi.json").read_text(encoding="utf-8"))
    assert app.openapi() == saved, HINT
```

The rename again, `test_crud` fixed again, but this time the contract was "forgotten":

```text
E       AssertionError: API змінилося, а openapi.json — ні. Якщо зміна навмисна: python export_openapi.py, потім cd frontend && npm run client && npm run build. І попередь тих, хто користується API.
...
1 failed, 120 passed, 2 skipped in 101.30s (0:01:41)
```

The `AssertionError` message says: "The API has changed, but openapi.json has not. If the change is on purpose: python export_openapi.py, then cd frontend && npm run client && npm run build. And warn those who use the API."

And if you update the file, the change shows up in `git diff` next to the code:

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

Now it is hard to miss. A minus next to a field in `openapi.json` means one thing: something will stop working for someone.

## So how do you rename it? { #safe-rename }

Dmytro shows this `diff` to Taras.

"I'll fix the page in a minute," says Dmytro. "It's on my server: the next update, and Olena has the new one."

"And my app is installed on people's phones," says Taras. "They'll update it in a month. Or never."

So the field is not renamed. A new one appears next to it, and the old one lives on, marked as deprecated:

```python
    done: bool = Field(description="чи виконано", examples=[False], deprecated=True)
    ...

    @computed_field(description="чи виконано")
    @property
    def is_done(self) -> bool:
        return self.done
```

We did this in a copy of the project: `is_done` appeared in the contract, `done` got `"deprecated": true`, the client got `@deprecated` above it, and the page built without a single change. **Adding a field is safe; removing or renaming one is not.**

In the step itself Dmytro did none of this: he kept `done`. A nicer name is not worth carrying two for a month.

> **Checkpoint.** `pytest --cov -q` in `web_02_client`: 121 tests passed, 2 skipped (they need a real Redis), 100% coverage. You do not need Node for the tests or for running: the built page is in `dist/`.

## What changed { #diff }

```text
web_02_client (порівняно з web_01_frontend):
  + openapi.json, export_openapi.py         контракт і скрипт, що його записує
  notes_app/main.py                         + operation_id, generate_unique_id_function
  + frontend/                               package.json, tsconfig.json, src/app.ts, src/client/ (згенеровано)
  dist/assets/app.js                        тепер збирає npm run build
  .gitignore                                + node_modules/
  + tests/integration/test_contract.py      2 тести
```

Compared with `web_01_frontend`: the contract and the script that writes it, `operation_id` in `main.py`, the `frontend/` folder, `app.js` now built by `npm run build`, `node_modules/` in `.gitignore` and 2 tests. Not a single field of the API responses changed.

## The Django version { #django }

Django itself has no contract. In DRF a separate package provides it, [drf-spectacular](https://drf-spectacular.readthedocs.io/en/latest/readme.html). After that everything is the same: the generator does not care who wrote the description.

| | FastAPI | Django + DRF |
|---|---|---|
| where the contract comes from | built in: `app.openapi()` | the `drf-spectacular` package |
| writing it to a file | your own script of a few lines | `python manage.py spectacular --file schema.yml` |
| where response types come from | the `-> Note` annotation | the view's serializer; where it cannot be seen, `@extend_schema` |
| operation name | `generate_unique_id_function` | `@extend_schema(operation_id=...)` |
| client | the same `openapi-ts` | the same `openapi-ts` |

The commands in the Django column are taken from the package's documentation; we did not run them in this book.

## What this does not solve { #limits }

- **It does not update other people's apps.** The contract warns the author, not a phone with an old version on it.
- **It does not see meaning.** If `done` starts to mean "read", the contract does not change: the same field, the same type. Meaning is guarded by ordinary tests.
- **It does not force you to regenerate the client.** The test compares the application and `openapi.json`, but not `openapi.json` and `src/client`. The first task below is about exactly that.
- **It can turn red without any change of yours.** FastAPI builds the description, and a new version of it may build it a little differently. Then look at `git diff openapi.json`, and if the fields are in place, write the file again.

## What to try { #try }

1. Run `npm run client`, then `git status`. No new changes? Then the client matches the contract. Change something in `src/client/types.gen.ts` by hand and repeat.
2. Remove the `content` field from `Note` and go the whole way to `npm run build`. Which line of `app.ts` does not compile?
3. Add a `percent` field to `NoteStats`. Which test turned red, and did you have to change `app.ts`?
4. Taras does not write in TypeScript. Find your language in the [OpenAPI Generator](https://openapi-generator.tech/docs/generators) list: a client for it can be made from the same `openapi.json`.

## Check yourself { #questions }

??? question "Why did the page show no error after the field was renamed?"
    The request succeeded (`200`), the JSON is correct, and reading a field that does not exist is not an error in JavaScript: you get `undefined`. An empty checkbox looks exactly like "not done".

??? question "Why is `openapi.json` in git better than the `/openapi.json` address?"
    The address shows only what there is now. The file remembers what there was, so the change is visible in `git diff`, the application can be compared with it in a test, and the client can be generated without a running server.

??? question "The contract test is red. Dmytro runs `export_openapi.py` without reading, and everything is green. What is the test for then?"
    So that a change does not get through **unnoticed**. It cannot forbid the change. But now it sits in the commit as separate lines, and whoever reviews the code will see a minus next to someone else's field. The decision stays with a person.

??? question "Why does `generate_unique_id_function` return only the function name, and what is the price?"
    So that the client methods are called `listNotes`, not `listNotesNotesGet`. The price: if two routers get functions with the same name, the identifiers collide. Before, FastAPI protected you from that; now our test does.

??? question "Which change breaks clients: a new field in the response, a new optional field in the request, a new required field in the request?"
    Only the last one. An old client will not notice an extra field in the response; it does not know about an optional field in the request and does not have to. But it will not send a required one, and it gets `422`.

## What's next { #next }

**Growth point.** The page and the API now speak the same language, and Olena sees her ticks again. But all of this lives on Dmytro's laptop, and Taras is already asking for a link for his friends. How to get an address on the internet with two commands, and what to check before that, is in [chapter 22](22_cloud.md).

**Official documentation:** [Generating SDKs](https://fastapi.tiangolo.com/advanced/generate-clients/) — a client from OpenAPI, Hey API, method names and `generate_unique_id_function`; [operationId in path operation configuration](https://fastapi.tiangolo.com/advanced/path-operation-advanced-configuration/#openapi-operationid) — how to name one operation; [Extending OpenAPI](https://fastapi.tiangolo.com/how-to/extending-openapi/) — where `app.openapi()` comes from; [Hey API](https://heyapi.dev/) — generator settings; [Pydantic: aliases](https://docs.pydantic.dev/latest/concepts/alias/) — `serialization_alias`.
