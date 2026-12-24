"""Сторінка в браузері: app.frontend() віддає dist/, але API завжди має перевагу."""
import re
from pathlib import Path

BROWSER = {"Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8"}   # так просить адресний рядок
PAGE = "<title>Мої нотатки</title>"


def test_home_and_script(client) -> None:
    assert PAGE in client.get("/", headers=BROWSER).text
    script = client.get("/assets/app.js")
    assert script.status_code == 200
    assert "javascript" in script.headers["content-type"]


def test_page_address_survives_refresh(client) -> None:
    """Файла my/4 немає: перехід браузера отримує index.html, а програма — чесний 404."""
    page = client.get("/my/4", headers=BROWSER)
    assert (page.status_code, PAGE in page.text) == (200, True)
    assert client.get("/my/4", headers={"Accept": "application/json"}).status_code == 404


def test_api_wins_over_page(client, olena) -> None:
    """/notes/1 — адреса API. Навіть браузер отримує там JSON, а не сторінку."""
    assert client.get("/notes/1", headers=BROWSER).json() == {"detail": "Not authenticated"}
    assert client.get("/notes/1", headers={**BROWSER, **olena}).json()["title"] == "Купити молоко"


def test_missing_file_is_404(client) -> None:
    assert client.get("/assets/none.js", headers={"Accept": "*/*"}).status_code == 404


def test_typo_in_browser_is_page_with_200(client) -> None:
    """Ціна запасної сторінки: одрук в адресі, відкритій у браузері, — не 404. Сама сторінка каже «такої немає»."""
    assert client.get("/note", headers=BROWSER).status_code == 200
    assert client.get("/note").status_code == 404
    assert client.post("/note", headers=BROWSER).status_code == 404


def test_middleware_covers_page(client) -> None:
    assert client.get("/", headers=BROWSER).headers["X-Process-Time"].endswith("ms")


def test_page_is_not_in_openapi(client) -> None:
    assert not [path for path in client.get("/openapi.json").json()["paths"] if path == "/" or path.startswith("/my")]


def test_html_links_are_absolute_and_exist() -> None:
    """src="assets/app.js" без / на сторінці /my/4 означав би /my/assets/app.js."""
    links = re.findall(r'src="([^"]+)"', Path("dist/index.html").read_text(encoding="utf-8"))
    assert links == ["/assets/app.js"]
    assert all(Path("dist", link.lstrip("/")).is_file() for link in links)


def test_script_never_builds_html_from_notes() -> None:
    """innerHTML виконав би розмітку з назви нотатки; textContent показує її як текст."""
    script = Path("dist/assets/app.js").read_text(encoding="utf-8")
    assert not re.search(r"\.innerHTML|insertAdjacentHTML|document\.write", script)
