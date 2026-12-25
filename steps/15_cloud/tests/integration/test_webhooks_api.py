"""Крок 8: POST /api/webhooks/scrape — зовнішній планувальник запускає збір, підписуючи запит HMAC."""
import json
import os
import runpy
import time
import uuid

import pytest
from fastapi.testclient import TestClient

from news_hub.api import app
from news_hub.webhooks import DELIVERY_HEADER, SIGNATURE_HEADER, TIMESTAMP_HEADER, sign

SECRET = os.environ["WEBHOOK_SECRET"].encode()      # з conftest.py
BODY = json.dumps({"source": "snapshot"}).encode()


def signed(body: bytes = BODY, secret: bytes = SECRET, timestamp: int | None = None,
           delivery: str | None = None) -> dict[str, str]:
    timestamp = int(time.time()) if timestamp is None else timestamp
    delivery = delivery or uuid.uuid4().hex
    return {SIGNATURE_HEADER: sign(secret, timestamp, delivery, body), TIMESTAMP_HEADER: str(timestamp),
            DELIVERY_HEADER: delivery, "Content-Type": "application/json"}


def test_signed_request_starts_job_without_jwt(anon: TestClient) -> None:
    response = anon.post("/api/webhooks/scrape", content=BODY, headers=signed())
    assert response.status_code == 202, response.text
    assert (response.json()["kind"], response.json()["source"]) == ("scrape", "snapshot")
    assert anon.get("/api/news/count").json() == {"count": 168}          # фоновий збір знімка відбувся


@pytest.mark.parametrize(("case", "body", "headers"), [
    ("без підпису", BODY, {"Content-Type": "application/json"}),
    ("чужий секрет", BODY, signed(secret=b"z" * 40)),
    ("тіло змінено після підпису", b'{"source": "live"}', signed()),
    ("запит годинної давнини", BODY, signed(timestamp=int(time.time()) - 3600)),
])
def test_rejected_is_401(anon: TestClient, case: str, body: bytes, headers: dict[str, str]) -> None:
    response = anon.post("/api/webhooks/scrape", content=body, headers=headers)
    assert response.status_code == 401, case
    assert anon.get("/api/news/count").json() == {"count": 0}


def test_exact_replay_returns_same_job(anon: TestClient) -> None:
    headers = signed()
    first = anon.post("/api/webhooks/scrape", content=BODY, headers=headers)
    again = anon.post("/api/webhooks/scrape", content=BODY, headers=headers)
    assert (first.status_code, again.status_code) == (202, 200)
    assert again.json()["job_id"] == first.json()["job_id"]


def test_resent_delivery_with_new_signature_does_not_scrape_twice(anon: TestClient) -> None:
    """Раніше ключем повтору був підпис: повтор з новим часом мав новий підпис і запускав збір удруге."""
    delivery = uuid.uuid4().hex
    first = anon.post("/api/webhooks/scrape", content=BODY,
                      headers=signed(delivery=delivery, timestamp=int(time.time()) - 30))
    again = anon.post("/api/webhooks/scrape", content=BODY, headers=signed(delivery=delivery))
    assert (first.status_code, again.status_code) == (202, 200)
    assert again.json()["job_id"] == first.json()["job_id"]
    other = anon.post("/api/webhooks/scrape", content=BODY, headers=signed())       # нова доставка — нове завдання
    assert other.status_code == 202 and other.json()["job_id"] != first.json()["job_id"]


def test_signature_is_checked_before_json(anon: TestClient) -> None:
    """Непідписане сміття — 401, а не 422: чужий запит не доходить навіть до розбору JSON."""
    assert anon.post("/api/webhooks/scrape", content=b"{not json").status_code == 401
    garbage = b"{not json"
    assert anon.post("/api/webhooks/scrape", content=garbage, headers=signed(garbage)).status_code == 422


def test_disabled_without_secret(anon: TestClient) -> None:
    saved, app.state.webhook_secret = app.state.webhook_secret, None
    try:
        assert anon.post("/api/webhooks/scrape", content=BODY, headers=signed()).status_code == 503
    finally:
        app.state.webhook_secret = saved


# ---------------------------------------------------------------------------
# Крок 15: POST /api/webhooks/tick — розклад за запитом зовні
# ---------------------------------------------------------------------------

class Good:
    calls = 0

    async def __call__(self) -> None:
        self.calls += 1


class Bad:
    async def __call__(self) -> None:
        raise RuntimeError("впала")


@pytest.fixture
def good(anon: TestClient) -> Good:
    task = Good()
    app.state.schedule = [Bad(), task]          # lifespan наступного тесту збере розклад заново
    return task


def test_tick_runs_every_task_before_answering(anon: TestClient, good: Good) -> None:
    response = anon.post("/api/webhooks/tick", content=b"", headers=signed(b""))
    assert (response.status_code, response.json()) == (200, {"tasks": {"Bad": False, "Good": True}})
    assert good.calls == 1                       # робота зроблена всередині запиту


def test_tick_refuses_strangers_and_repeats(anon: TestClient, good: Good) -> None:
    assert anon.post("/api/webhooks/tick").status_code == 401
    assert anon.post("/api/webhooks/tick", content=b"", headers=signed(b"", secret=b"z" * 40)).status_code == 401
    headers = signed(b"")
    statuses = [anon.post("/api/webhooks/tick", content=b"", headers=headers).status_code for _ in range(2)]
    assert statuses == [200, 409] and good.calls == 1


def test_tick_script_sends_what_the_server_accepts(anon: TestClient, good: Good) -> None:
    """scripts/tick.py рахує підпис сам, без імпорту news_hub: перевіряємо, що вони не розійшлися."""
    tick = runpy.run_path("scripts/tick.py")
    request = tick["signed_request"]("http://testserver/", SECRET.decode())
    response = anon.request(request.get_method(), request.full_url, content=request.data, headers=dict(request.header_items()))
    assert response.status_code == 200 and "urllib" not in request.get_header("User-agent").lower()
