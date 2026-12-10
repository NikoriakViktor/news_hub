"""API нотаток: CRUD, Location, чужий чат → 404, ключ → 401/403, валідація → 422."""
import httpx
import pytest

from api import app
from conftest import KEY


async def test_crud(client: httpx.AsyncClient) -> None:
    created = await client.post("/api/notes", json={"chat_id": 1001, "text": "  купити молоко  "})
    assert created.status_code == 201
    note = created.json()
    assert note["text"] == "купити молоко"                 # пробіли по краях прибрано
    assert created.headers["location"] == f"/api/notes/{note['id']}"

    await client.post("/api/notes", json={"chat_id": 1001, "text": "друга"})
    listed = await client.get("/api/notes", params={"chat_id": 1001})
    assert [n["text"] for n in listed.json()] == ["друга", "купити молоко"]   # спершу найновіші
    assert len((await client.get("/api/notes", params={"chat_id": 1001, "limit": 1})).json()) == 1

    patched = await client.patch(f"/api/notes/{note['id']}", params={"chat_id": 1001}, json={"text": "кефір"})
    assert patched.status_code == 200 and patched.json()["text"] == "кефір"

    deleted = await client.delete(f"/api/notes/{note['id']}", params={"chat_id": 1001})
    assert deleted.status_code == 204 and deleted.content == b""
    assert [n["text"] for n in (await client.get("/api/notes", params={"chat_id": 1001})).json()] == ["друга"]


async def test_other_chat_gets_404(client: httpx.AsyncClient) -> None:
    note = (await client.post("/api/notes", json={"chat_id": 1001, "text": "моє"})).json()
    assert (await client.get("/api/notes", params={"chat_id": 2002})).json() == []
    for request in (client.patch(f"/api/notes/{note['id']}", params={"chat_id": 2002}, json={"text": "ха"}),
                    client.delete(f"/api/notes/{note['id']}", params={"chat_id": 2002})):
        response = await request
        assert response.status_code == 404
    missing = await client.delete("/api/notes/999", params={"chat_id": 1001})
    assert missing.status_code == 404
    assert (await client.get("/api/notes", params={"chat_id": 1001})).json()[0]["text"] == "моє"


@pytest.mark.parametrize(("headers", "status"), [({}, 401), ({"X-API-Key": "wrong"}, 403)])
async def test_key_required(api_app: None, headers: dict[str, str], status: int) -> None:
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://notes",
                                 headers=headers) as http:
        for response in (await http.get("/api/notes", params={"chat_id": 1}),
                         await http.post("/api/notes", json={"chat_id": 1, "text": "x"}),
                         await http.delete("/api/notes/1", params={"chat_id": 1})):
            assert response.status_code == status


async def test_empty_server_key_rejects_everyone(api_app: None, monkeypatch: pytest.MonkeyPatch) -> None:
    """NOTES_API_KEY не задано — API не відкривається для всіх, а відмовляє всім."""
    monkeypatch.setattr(app.state, "api_key", "")
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://notes",
                                 headers={"X-API-Key": KEY}) as http:
        assert (await http.get("/api/notes", params={"chat_id": 1})).status_code == 403


@pytest.mark.parametrize("body", [{"chat_id": 1, "text": ""}, {"chat_id": 1, "text": "   "},
                                  {"chat_id": 1, "text": "x" * 1001}, {"text": "без чату"}])
async def test_validation_422(client: httpx.AsyncClient, body: dict[str, object]) -> None:
    assert (await client.post("/api/notes", json=body)).status_code == 422


async def test_query_validation_422(client: httpx.AsyncClient) -> None:
    assert (await client.get("/api/notes")).status_code == 422                     # без chat_id
    assert (await client.get("/api/notes", params={"chat_id": 1, "limit": 0})).status_code == 422
    assert (await client.patch("/api/notes/1", params={"chat_id": 1}, json={})).status_code == 422


def test_openapi_documents_every_endpoint() -> None:
    paths = app.openapi()["paths"]
    operations = [op for path in paths.values() for op in path.values()]
    assert set(paths) == {"/api/notes", "/api/notes/{note_id}"} and len(operations) == 4
    assert all(op.get("summary") and op.get("description") for op in operations)
    assert "Location" in paths["/api/notes"]["post"]["description"]
