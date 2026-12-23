"""Disambiguate short navigation labels and check the actual published HTML."""
from collections import Counter
from html import escape, unescape
from pathlib import Path
import re
import sys
from urllib.parse import urljoin, urldefrag, unquote
import xml.etree.ElementTree as ET

BASE = "https://nikoriak.dev/news_hub/"


def heading(html):
    titles = re.findall(r"<h1\b[^>]*>(.*?)</h1>", html, re.S)
    if len(titles) != 1:
        raise ValueError(f"Expected one h1, got {len(titles)}")
    return unescape(re.sub("<[^>]+>", "", titles[0].split('<a class="headerlink"')[0])).strip()


def check(site):
    urls = [node.text for node in ET.parse(site / "sitemap.xml").iterfind(".//{*}loc")]
    pages = {}
    for url in urls:
        if not url.startswith(BASE) or url in pages:
            raise ValueError(f"Unexpected sitemap URL {url}")
        path = site / url.removeprefix(BASE) / "index.html"
        pages[url] = path.read_text()
    titles = {url: re.search("<title>(.*?)</title>", page)[1] for url, page in pages.items()}
    counts = Counter(titles.values())
    seen, descriptions = set(), set()
    links = 0
    for url, page in pages.items():
        title = titles[url]
        name = heading(page)
        if counts[title] > 1 or url == BASE:
            if url == BASE:
                name = "FastAPI українською — від першого запиту до розгортання News Hub"
            elif url.endswith("/checkpoint/"):
                name = "Самоперевірка · " + heading(pages[urljoin(url, "../")])
            elif url.endswith("/trust_boundary/"):
                name += " · " + ("перевірка новин у парсері" if "/tutorials/" in url else "типи та Pydantic")
            title = escape(name if url == BASE else name + " — FastAPI | News Hub")
            page = re.sub("<title>.*?</title>", lambda _: f"<title>{title}</title>", page)
        page = re.sub(r'(<meta (?:name|property)="(?:og|twitter):title" content=")[^"]*"',
                      lambda m: m[1] + title + '"', page)
        if page != pages[url]:
            (site / url.removeprefix(BASE) / "index.html").write_text(page)
        desc = re.search(r'<meta name="description" content="([^"]+)"', page)
        if not desc or desc[1] in descriptions or title in seen:
            raise ValueError(f"Missing or repeated metadata at {url}")
        descriptions.add(desc[1])
        seen.add(title)
        if re.findall(r'<link rel="canonical" href="([^"]+)"', page) != [url]:
            raise ValueError(f"Canonical mismatch at {url}")
        article = page.partition("<article")[2].partition("</article>")[0]
        for ref in re.findall(r'<a [^>]*href="([^"]+)"', article):
            target, anchor = urldefrag(urljoin(url, unescape(ref)))
            if not target.startswith(BASE):
                continue
            path = site / unquote(target.removeprefix(BASE).split("?")[0])
            if target not in pages and not path.is_file():
                raise ValueError(f"Missing target {url} -> {ref}")
            if anchor and target in pages and f'id="{unquote(anchor)}"' not in pages[target]:
                raise ValueError(f"Missing anchor {url} -> {ref}")
            links += 1
    print(f"Checked {len(seen)} titles, descriptions, canonicals and {links} internal links")


if __name__ == "__main__":
    check(Path(sys.argv[1]))
