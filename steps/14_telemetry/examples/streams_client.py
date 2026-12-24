"""Клієнт Тараса: читає потоки News Hub і показує, на якій секунді що прийшло.

    python examples/streams_client.py export|summary|job <токен> [адреса]
"""
import json
import sys
import time
from collections.abc import Iterator

import httpx


def sse(lines: Iterator[str]) -> Iterator[tuple[str, str | None, dict[str, object]]]:
    """Server-Sent Events → (event, id, data). Порожній рядок закінчує подію, рядок з «:» — коментар (ping)."""
    event, event_id, data = "message", None, []
    for line in lines:
        if not line:
            if data:
                yield event, event_id, json.loads("\n".join(data))
            event, data = "message", []
        elif not line.startswith(":"):
            name, _, value = line.partition(":")
            value = value.removeprefix(" ")
            if name == "event":
                event = value
            elif name == "id":
                event_id = value
            elif name == "data":
                data.append(value)


def main(what: str, token: str, url: str = "http://127.0.0.1:8000") -> None:
    began = time.perf_counter()

    def say(text: str) -> None:
        print(f"{time.perf_counter() - began:6.2f} с  {text}", flush=True)

    with httpx.Client(base_url=url, headers={"Authorization": f"Bearer {token}"}, timeout=20) as http:
        if what == "export":
            finished = False
            with http.stream("GET", "/api/news/export") as answer:
                say(f"{answer.status_code} {answer.headers['content-type']}")
                for number, line in enumerate(answer.iter_lines(), 1):
                    row = json.loads(line)
                    finished = "end" in row
                    if number == 1 or finished:
                        say(line[:110])
            say("усе" if finished else "ОБІРВАНО: рядка end немає")
        elif what == "summary":
            with http.stream("POST", "/api/analytics/summary/stream") as answer:
                say(f"{answer.status_code} {answer.headers['content-type']}")
                for event, _, data in sse(answer.iter_lines()):
                    say(f"{event}: {json.dumps(data, ensure_ascii=False)}")
        else:
            job = http.post("/api/analyze/jobs", json={"limit": 5}).json()
            with http.stream("GET", f"/api/jobs/{job['job_id']}/events") as answer:
                for event, event_id, data in sse(answer.iter_lines()):
                    say(f"{event} id={event_id}: {data['news_analyzed']} з {data['news_found']}")


if __name__ == "__main__":
    main(*sys.argv[1:])
