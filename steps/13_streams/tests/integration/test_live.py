"""Крок 9: живе оновлення стрічки — WebSocket /ws/news. Збір → канал Redis (pub/sub) → усі клієнти."""
import pytest
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from news_hub.api import app


def scrape(client: TestClient) -> None:
    assert client.post("/api/scrape", json={"source": "snapshot"}).status_code == 200


def test_clients_receive_new_news_after_scrape(client: TestClient) -> None:
    with client.websocket_connect("/ws/news") as first, client.websocket_connect("/ws/news") as second:
        assert first.receive_json()["type"] == "hello" and second.receive_json() == {"type": "hello", "clients": 2}
        scrape(client)
        for socket in (first, second):
            message = socket.receive_json()
            assert message["type"] == "news" and len(message["items"]) > 100
            # опис у стрічці (lead, brief) — і в живих картках Mini App
            assert set(message["items"][0]) == {"id", "title", "url", "source", "lang", "event_id", "lead", "brief"}


def test_disconnect_does_not_break_broadcast(client: TestClient) -> None:
    with client.websocket_connect("/ws/news") as stays:
        stays.receive_json()
        with client.websocket_connect("/ws/news") as leaves:
            leaves.receive_json()
        scrape(client)                                                      # один клієнт уже пішов
        assert stays.receive_json()["type"] == "news"
    assert app.state.live.active == set()


def test_nothing_new_nothing_sent(client: TestClient) -> None:
    with client.websocket_connect("/ws/news") as socket:
        socket.receive_json()
        scrape(client)
        assert socket.receive_json()["type"] == "news"
        scrape(client)                                                      # ті самі новини — не нові, нічого не йде
        socket.send_text("ping")                                            # що надсилає клієнт — ігнорується
        client.post("/api/scrape", json={"pages": ["https://www.rbc.ua/ukr/news/"]})   # fake_scraper → 1 нова
        message = socket.receive_json()                                     # наступне — саме вона, не повтор
        assert message["type"] == "news" and [item["url"] for item in message["items"]] == [
            "https://www.rbc.ua/ukr/news/budget-1.html"]


@pytest.mark.parametrize("origin", ["https://evil.example", "http://testserver.evil.example"])
def test_foreign_origin_is_rejected(client: TestClient, origin: str) -> None:
    with pytest.raises(WebSocketDisconnect) as error:
        with client.websocket_connect("/ws/news", headers={"Origin": origin}):
            pass
    assert error.value.code == 1008


def test_same_host_and_allowlisted_origins(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    with client.websocket_connect("/ws/news", headers={"Origin": "http://testserver"}) as socket:
        assert socket.receive_json()["type"] == "hello"
    monkeypatch.setattr(app.state, "live_origins", frozenset({"https://web.telegram.org"}))
    with client.websocket_connect("/ws/news", headers={"Origin": "https://web.telegram.org"}) as socket:
        assert socket.receive_json()["type"] == "hello"


def test_connection_cap(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(app.state.live, "max_connections", 1)
    with client.websocket_connect("/ws/news") as socket:
        socket.receive_json()
        with pytest.raises(WebSocketDisconnect) as error:
            with client.websocket_connect("/ws/news"):
                pass
        assert error.value.code == 1013
