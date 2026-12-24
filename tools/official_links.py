"""Every page of the book must send the reader to official documentation.

    python tools/official_links.py            # offline: each docs/**/*.md has at least one such link
    python tools/official_links.py --online   # also open every official address (about a minute)

Pages that are only navigation or legal text are listed in NO_DOCS with a reason.
"""

from __future__ import annotations

import re
import sys
import urllib.error
import urllib.request
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.parse import urldefrag, urlparse

DOCS = Path(__file__).resolve().parent.parent / "docs"

# Hosts run by the projects themselves: a blog post or Stack Overflow does not count.
OFFICIAL = {
    "fastapi.tiangolo.com", "fastapicloud.com", "starlette.dev", "uvicorn.dev", "gunicorn.org",
    "docs.pydantic.dev", "pydantic.dev", "docs.sqlalchemy.org", "alembic.sqlalchemy.org", "sqlmodel.tiangolo.com",
    "docs.python.org", "peps.python.org", "docs.djangoproject.com", "www.django-rest-framework.org",
    "www.postgresql.org", "www.sqlite.org", "redis.io", "docs.docker.com", "docs.github.com", "nginx.org",
    "docs.pytest.org", "coverage.readthedocs.io", "mypy.readthedocs.io", "docs.astral.sh",
    "www.python-httpx.org", "docs.aiohttp.org", "requests.readthedocs.io", "www.crummy.com",
    "docs.aiogram.dev", "core.telegram.org", "code.claude.com", "platform.claude.com",
    "ai.google.dev", "aistudio.google.com", "opentelemetry.io", "heyapi.dev",
    "developer.mozilla.org", "www.rfc-editor.org", "datatracker.ietf.org", "spec.openapis.org",
    "owasp.org", "cheatsheetseries.owasp.org", "genai.owasp.org",
}

NO_DOCS: dict[str, str] = {}

FENCE = re.compile(r"^[ \t]*(`{3,}|~{3,}).*?^[ \t]*\1[ \t]*$", re.M | re.S)
LINK = re.compile(r"\]\(<?(https?://[^\s)>]+)")


def official_links(page: Path) -> set[str]:
    text = FENCE.sub("", page.read_text(encoding="utf-8"))
    return {url for url in LINK.findall(text) if urlparse(url).hostname in OFFICIAL}


def problem(url: str) -> str | None:
    """None if the page opens; otherwise the reason. One retry: a single network hiccup is not a dead link."""
    request = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (link check)"})
    for attempt in (1, 2):
        try:
            with urllib.request.urlopen(request, timeout=15) as response:
                response.read(1)
                return None
        except urllib.error.HTTPError as error:
            reason = f"HTTP {error.code}"
            if error.code in (404, 410):
                return reason
        except OSError as error:
            reason = str(error)
    return reason


def main() -> int:
    pages: dict[str, list[str]] = defaultdict(list)
    missing = []
    for page in sorted(DOCS.rglob("*.md")):
        name = page.relative_to(DOCS).as_posix()
        if name.startswith("_") or name in NO_DOCS:
            continue
        links = official_links(page)
        if not links:
            missing.append(name)
        for url in links:
            pages[urldefrag(url).url].append(name)

    for name in missing:
        print(f"no official documentation link: {name}")
    print(f"{len(pages)} official addresses, {len(missing)} pages without any")
    if "--online" not in sys.argv:
        return bool(missing)

    with ThreadPoolExecutor(16) as pool:
        results = dict(zip(pages, pool.map(problem, pages)))
    dead = {url: reason for url, reason in results.items() if reason}
    for url, reason in dead.items():
        print(f"{reason}: {url}  ← {', '.join(pages[url][:3])}")
    print(f"{len(dead)} addresses do not open")
    return bool(missing or dead)


if __name__ == "__main__":
    raise SystemExit(main())
