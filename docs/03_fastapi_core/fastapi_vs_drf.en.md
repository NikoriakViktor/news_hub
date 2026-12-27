---
title: "FastAPI vs Django REST Framework: One API Built Twice"
description: "FastAPI vs Django REST Framework on the same notes API: serializer and Pydantic, ViewSet and functions, 400 and 422, async, and which one to choose."
---

# FastAPI vs Django REST Framework: One API Built Twice

**In short.** If your data already lives in Django, add Django REST Framework to it: the same models, permissions and admin. For a separate API service without pages and an admin FastAPI is more convenient. A DRF serializer corresponds to a Pydantic model, a `ViewSet` to functions with decorators, and a validation error is `400` in DRF and `422` in FastAPI.

## The problem { #problem }

Someone who knows Django sees things in FastAPI that are familiar and unfamiliar at once: there are models, there is validation, there are endpoints, but there is no ORM, no admin, no `settings.py`, no serializers. What corresponds to what? And when should you choose which tool?

The fairest comparison is **the same API** on both: notes with the same fields, constraints and addresses.

## The mental model { #mental-model }

| | Django + DRF | FastAPI |
|---|---|---|
| What it is | a full web framework + a package for APIs | a microframework for APIs |
| Data description | a serializer (often from an ORM model) | a Pydantic model from type annotations |
| Handler | `ViewSet` / `APIView`, a router makes the addresses | a function with an `@app.get(...)` decorator |
| Validation error | `400`, errors by field | `422`, a `detail` list with `loc` |
| Database | built-in ORM + migrations | you choose: SQLAlchemy + Alembic ([Part V](../05_databases/README.md)) |
| Admin, login, sessions, forms | out of the box | none: separate packages or your own code |
| API documentation | the drf-spectacular package | `/docs` out of the box |
| Async | partial | async from the start |

## The same API: FastAPI { #fastapi }

[`examples/fastapi_vs_drf/fastapi_notes.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/fastapi_vs_drf/fastapi_notes.py). The data is in a dictionary in memory, so that we compare only the API:

```python title="fastapi_notes.py (abridged)"
class NoteIn(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    content: str = ""
    priority: int = Field(1, ge=1, le=4)
    is_pinned: bool = False


class NoteOut(NoteIn):
    id: int


@app.post("/api/notes/", status_code=201, response_model=NoteOut)
def create_note(body: NoteIn):
    note_id = max(NOTES, default=0) + 1
    NOTES[note_id] = {"id": note_id, **body.model_dump()}
    return NOTES[note_id]


@app.get("/api/notes/{note_id}/", response_model=NoteOut)
def get_note(note_id: int):
    if note_id not in NOTES:
        raise HTTPException(404, "Нотатку не знайдено.")
    return NOTES[note_id]


@app.patch("/api/notes/{note_id}/", response_model=NoteOut)
def patch_note(note_id: int, body: NotePatch):
    note = get_note(note_id)
    note.update(body.model_dump(exclude_unset=True))      # only the fields that were sent
    return note
```

From the folder `examples/fastapi_vs_drf`:

```python
from fastapi.testclient import TestClient
from fastapi_notes import app

fast = TestClient(app)
r = fast.post("/api/notes/", json={"title": "Вивчити FastAPI", "priority": 4})
print("створено  →", r.status_code, r.json())
bad = fast.post("/api/notes/", json={"title": "", "priority": 9})
print("помилки   →", bad.status_code, [(e["loc"][-1], e["msg"]) for e in bad.json()["detail"]])
print("pin       →", fast.post("/api/notes/1/pin/").json()["is_pinned"], "| немає →", fast.get("/api/notes/7/").status_code)
print("patch     →", fast.patch("/api/notes/1/", json={"priority": 2}).json())
print("delete    →", fast.delete("/api/notes/1/").status_code, fast.get("/api/notes/").json())
print("схема     →", sorted(app.openapi()["paths"]))
```

```text
створено  → 201 {'title': 'Вивчити FastAPI', 'content': '', 'priority': 4, 'is_pinned': False, 'id': 1}
помилки   → 422 [('title', 'String should have at least 1 character'), ('priority', 'Input should be less than or equal to 4')]
pin       → True | немає → 404
patch     → {'title': 'Вивчити FastAPI', 'content': '', 'priority': 2, 'is_pinned': True, 'id': 1}
delete    → 204 []
схема     → ['/api/notes/', '/api/notes/{note_id}/', '/api/notes/{note_id}/pin/']
```

In the output, `створено` means "created", `помилки` "errors", `немає` "missing", `схема` "schema"; the title `Вивчити FastAPI` is "Learn FastAPI". `model_dump(exclude_unset=True)` is the key to `PATCH`: only the fields the client really sent. `{"priority": 2}` changed the priority and did not reset `is_pinned`.

## The same API: DRF { #drf }

The Django version of the same API (the `hello_app` application): two serializers and a ViewSet on top of ready-made services and selectors.

```python title="hello_app/api.py (abridged)"
class NoteOutputSerializer(serializers.ModelSerializer):
    """What the client sees: an explicit list of fields, without user."""
    priority_label = serializers.CharField(source="get_priority_display", read_only=True)
    # notebook, tags: names instead of ids; the full description is in the file

    class Meta:
        model = Note
        fields = ["id", "title", "content", "priority", "priority_label", "is_pinned",
                  "notebook", "tags", "updated_at"]


class NoteInputSerializer(serializers.Serializer):
    """What the client may send. The server sets the owner, not the client."""
    title = serializers.CharField(max_length=200)
    content = serializers.CharField(required=False, allow_blank=True, default="")
    priority = serializers.ChoiceField(choices=Note.PRIORITY_CHOICES, default=Note.PRIORITY_LOW)
    is_pinned = serializers.BooleanField(required=False, default=False)


class NoteViewSet(viewsets.ViewSet):
    permission_classes = [permissions.IsAuthenticated]

    def _get_note(self, request, pk):
        try:
            return selectors.get_note_detail(request.user, pk)
        except Note.DoesNotExist:
            raise NotFound("Нотатку не знайдено.")

    def destroy(self, request, pk=None):
        services.delete_note(self._get_note(request, pk))
        return Response(status=status.HTTP_204_NO_CONTENT)

    @action(detail=True, methods=["post"])
    def pin(self, request, pk=None):
        note = services.toggle_pin_note(self._get_note(request, pk))
        return Response(NoteOutputSerializer(note).data)
```

For details about serializers and ViewSets, see the [Django book](https://nikoriak.dev/notes_chat_app/en/06_application_architecture/django_serializers_full/).

## What corresponds to what { #mapping }

| Task | DRF | FastAPI |
|---|---|---|
| what the client sends | `NoteInputSerializer` | `NoteIn` |
| what the client sees | `NoteOutputSerializer` (`fields = [...]`) | `NoteOut` + `response_model` |
| partial update | `partial=True` in the serializer | a separate `NotePatch` model + `exclude_unset=True` |
| "not found" | `raise NotFound(...)` | `raise HTTPException(404, ...)` |
| addresses | a router from the `list/create/retrieve/...` methods | a decorator on each function |
| an action on an object | `@action(detail=True)` | one more route `/api/notes/{note_id}/pin/` |
| who makes the request | `permission_classes`, `request.user` | a dependency (`Depends`), see [step 8](../tutorials/08_security/index.md) |
| API schema | `drf-spectacular` + `@extend_schema_view` | `/openapi.json` out of the box |
| validation error | `400` | `422` |

## FastAPI or DRF: how to choose { #how-to-choose }

```mermaid
flowchart TD
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;

    Q["a new backend"] --> A{"do you need HTML pages,<br>an admin, user login?"}
    A -->|yes| D["Django<br>+ DRF for the API"]
    A -->|no| B{"is there already a Django project<br>with this data?"}
    B -->|yes| D
    B -->|no| C{"a separate API service:<br>a parser, ML, a lot of I/O?"}
    C -->|yes| F["FastAPI"]
    C -->|"no, simple CRUD"| E["either one:<br>choose what the team knows"]

    class Q step
    class A,B,C decision
    class D,F success
    class E warning
```

News Hub is exactly the third case: a separate service that constantly goes out to the network (sites, an LLM, Telegram), without HTML pages or an admin. The notes from the Django book are the first: a site, an admin and an API on top of one database.

## Common mistakes { #mistakes }

| A habit from Django | What FastAPI does | The right way |
|---|---|---|
| expecting `400` on a validation error | `422` | clients and tests check `422` and `detail[].loc` |
| one model for everything, like a `ModelSerializer` with `fields = "__all__"` | internal fields leak into the response | separate `In`/`Out`, `response_model` |
| looking for `request.user` | there is none | the user is a dependency that reads the token |
| expecting migrations from `makemigrations` | there is no ORM | SQLAlchemy + `alembic revision --autogenerate` |

## Questions { #questions }

1. What in FastAPI corresponds to `NoteInputSerializer`, and what to `NoteOutputSerializer`?
2. How do you make a `PATCH` in FastAPI that does not reset the fields that were not sent?
3. Why is a validation error `400` in DRF but `422` in FastAPI, and what does it change for the client?
4. What would you choose for an API that only returns the prediction of an ML model, and why?

??? success "Answers"

    1. `NoteIn` is the input, `NoteOut` + `response_model` is the output.
    2. A model with all fields `Optional` (`NotePatch`) and `body.model_dump(exclude_unset=True)`.
    3. The frameworks have different conventions; the client has to check the code and the error format that the particular API returns: in FastAPI it is `422` and `detail` with a list of `loc`/`msg`.
    4. FastAPI: a separate API service without pages or an admin, with async and `/docs` out of the box.

## What's next { #next }

[Part III. Types and Pydantic](../02_typing_and_pydantic/README.md): in this part a Pydantic model only showed up in the request body. Next comes how it works, where it turns `"5"` into `5`, how it reads `.env`, and why data from a database, a parser or an LLM must be checked just like a request. Everything from this part on a real project: [Step 1. The First API with FastAPI](../tutorials/01_fastapi_basics/index.md).

**Sources:** [Django REST Framework](https://www.django-rest-framework.org/); [FastAPI — Body: Updates](https://fastapi.tiangolo.com/tutorial/body-updates/).
