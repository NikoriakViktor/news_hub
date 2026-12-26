"""Give every built chapter a short unique <title> and schema.org markup (TechArticle, BreadcrumbList).

Runs after page_descriptions.py, because the markup repeats the page's final description.

Title: "<page> - <name of the book>" is longer than search results show, so the book's name is dropped and TOPIC
is added when the page does not mention it. A very short or repeated title gives way to the page's heading.
Breadcrumbs: the folders above the page that have an index page of their own, named by its heading.

Usage:  python tools/chapter_markup.py site
"""

from __future__ import annotations

import json
import re
import sys
from collections import Counter
from html import escape, unescape
from pathlib import Path

TOPIC = "FastAPI"
LONGEST, SHORT = 65, 25
TITLE = re.compile(r"<title>(.*?)</title>", re.S)
H1 = re.compile(r"<h1\b[^>]*>(.*?)</h1>", re.S)
CANONICAL = re.compile(r'<link rel="canonical" href="([^"]*)"')
DESCRIPTION = re.compile(r'<meta name="description" content="([^"]*)"')
SITE_NAME = re.compile(r'<meta property="og:site_name" content="([^"]*)"')
IMAGE = re.compile(r'<meta property="og:image" content="([^"]*)"')
SOCIAL = re.compile(r'(<meta (?:property|name)="(?:og|twitter):title" content=")[^"]*(")')
DATA = re.compile(r'<script[^>]*type="application/ld\+json"[^>]*>(.*?)</script>', re.S)
NOINDEX = re.compile(r'<meta[^>]*name="robots"[^>]*noindex')
AUTHOR = "https://nikoriak.dev/about/"


def text(fragment: str) -> str:
    fragment = fragment.split('<a class="headerlink"')[0]
    return " ".join(unescape(re.sub(r"<[^>]+>", "", fragment)).replace("¶", " ").split())


def first(pattern: re.Pattern, page: str) -> str:
    match = pattern.search(page)
    return text(match[1]) if match else ""


def book_of(home: str) -> dict:
    """The schema.org Book that the template puts on the home page."""
    return next(data for block in DATA.findall(home) if (data := json.loads(block)).get("@type") == "Book")


def with_topic(title: str) -> str:
    return title if TOPIC.lower() in title.lower() or len(title) > LONGEST - len(TOPIC) else f"{title} — {TOPIC}"


def titles_of(pages: dict[Path, str], homes: set[Path]) -> dict[Path, str]:
    result = {}
    for path, page in pages.items():
        own = first(TITLE, page).removesuffix(" - " + first(SITE_NAME, page))
        heading = first(H1, page)
        if path not in homes and len(own) <= SHORT and len(own) < len(heading) <= LONGEST:
            own = heading
        result[path] = own
    for better in (lambda p: first(H1, pages[p]),
                   lambda p: f"{first(H1, pages[p])} · {first(H1, pages.get(p.parent.parent / 'index.html', ''))}".strip(" ·")):
        counts = Counter(result.values())
        for path, title in result.items():
            if counts[title] > 1 and path not in homes:
                result[path] = better(path)
    return {path: title if path in homes else with_topic(title) for path, title in result.items()}


def crumbs_of(path: Path, pages: dict[Path, str], home: Path, book: str) -> dict:
    chain = [folder / "index.html" for folder in path.parent.parents
             if folder != home.parent and folder.is_relative_to(home.parent) and folder / "index.html" in pages]
    names = [(home, book), *((p, first(H1, pages[p])) for p in reversed(chain)), (path, first(H1, pages[path]))]
    return {"@type": "BreadcrumbList", "itemListElement": [
        {"@type": "ListItem", "position": n, "name": name, "item": first(CANONICAL, pages[p])}
        for n, (p, name) in enumerate(names, 1)]}


def main(site: Path) -> None:
    # Only pages for search engines made by the book's template: standalone diagrams and notebooks' attachments have no such tag.
    pages = {p: page for p in sorted(site.rglob("*.html"))
             if 'property="og:site_name"' in (page := p.read_text(encoding="utf-8")) and H1.search(page)
             and CANONICAL.search(page) and not NOINDEX.search(page) and p.name != "404.html" and "interactive" not in p.relative_to(site).parts}
    homes = {p for p in (site / "index.html", site / "en/index.html") if p in pages}
    books = {p: book_of(pages[p]) for p in homes}
    titles = {}                               # unique within a language: an English page may share its original's title
    for english in (False, True):
        titles |= titles_of({p: page for p, page in pages.items()
                             if (p.relative_to(site).parts[0] == "en") == english}, homes)
    marked = 0
    for path, page in pages.items():
        english = path.relative_to(site).parts[0] == "en"
        home = site / "en/index.html" if english else site / "index.html"
        head, body = page.split("</head>", 1)
        if 'id="book-seo"' not in head:          # tools/english_seo.py has already set the titles and the article
            title = escape(titles[path], quote=True)
            head = TITLE.sub(lambda _: f"<title>{title}</title>", head, count=1)
            head = SOCIAL.sub(lambda m: m[1] + title + m[2], head)
        if path not in homes:
            url, graph = first(CANONICAL, page), [crumbs_of(path, pages, home, books[home]["name"])]
            if 'id="book-seo"' not in head:
                name = first(H1, page)
                graph.insert(0, {
                    "@type": ["TechArticle", "Chapter"], "@id": url + "#chapter", "headline": name, "name": name,
                    "description": first(DESCRIPTION, page), "url": url, "mainEntityOfPage": url,
                    "image": first(IMAGE, page), "inLanguage": "en" if english else "uk", "isAccessibleForFree": True,
                    "license": "https://creativecommons.org/licenses/by/4.0/",
                    "isPartOf": {"@id": books[home]["@id"]},
                    "author": {"@type": "Person", "@id": AUTHOR + "#person", "url": AUTHOR,
                               "name": "Viktor Nikoriak" if english else "Віктор Нікоряк"}})
            data = json.dumps({"@context": "https://schema.org", "@graph": graph}, ensure_ascii=False)
            head += '<script type="application/ld+json">' + data.replace("<", r"\u003c") + "</script>\n"
            marked += 1
        path.write_text(head + "</head>" + body, encoding="utf-8")
    count = Counter((p.relative_to(site).parts[0] == "en", first(TITLE, p.read_text(encoding="utf-8"))) for p in pages)
    repeated = [title for (_, title), n in count.items() if n > 1]
    print(f"chapter_markup: {marked} chapters marked; repeated titles: {repeated or 'none'}")


if __name__ == "__main__":
    main(Path(sys.argv[1] if len(sys.argv) > 1 else "site"))
