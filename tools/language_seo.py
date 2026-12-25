"""Publish reciprocal sitemap hreflang for the bilingual FastAPI book.

Zensical's language-switcher JS treats HTML <link rel="alternate" hreflang>
as roots of whole sites and requests a sitemap beneath each one. Those links
are not chapter alternates. Use Google's sitemap method instead, while
retaining the ordinary chapter-to-chapter links in the visible language menu.

Untranslated English fallback pages remain accessible to readers, but their
canonical is the Ukrainian original and they are excluded from the English
sitemap. Do not claim an English alternate unless there is an English source.

Animated diagrams (interactive/x.html) belong to chapters and hold a dozen words
each: they stay open to readers, but are noindex and in neither sitemap.
"""
from __future__ import annotations

import gzip
import re
import sys
from html import escape
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import unquote, urlsplit
from xml.etree import ElementTree as ET

SITEMAP = "http://www.sitemaps.org/schemas/sitemap/0.9"
XHTML = "http://www.w3.org/1999/xhtml"
SM = "{" + SITEMAP + "}"
ALT = "{" + XHTML + "}link"
ET.register_namespace("", SITEMAP)
ET.register_namespace("xhtml", XHTML)

HEAD = re.compile(r"(<head\b[^>]*>)(.*?)(</head\s*>)", re.I | re.S)
LINK = re.compile(r"<link\b[^>]*>", re.I)
# Paths from the root of the book. Do not close them in robots.txt: Google must read a page to see its noindex.
SERVICE = re.compile(r"(?:en/)?interactive/(?!index\.html$)[^/]+\.html$")
ROBOTS = '<meta name="robots" content="noindex, follow">'
ANY_ROBOTS = re.compile(r'<meta\b[^>]*\bname="robots"[^>]*>\s*', re.I)


class LinkAttrs(HTMLParser):
    def __init__(self, tag: str):
        super().__init__(convert_charrefs=True)
        self.attrs: dict[str, str] = {}
        self.feed(tag)

    def handle_starttag(self, tag, attrs):
        if tag == "link":
            self.attrs = {key: value or "" for key, value in attrs}


def attrs(tag: str) -> dict[str, str]:
    return LinkAttrs(tag).attrs


def page_path(site: Path, base: str, url: str) -> Path:
    if not url.startswith(base):
        raise ValueError(f"URL outside the book: {url}")
    raw = url[len(base):]
    parsed = urlsplit(raw)
    if parsed.scheme or parsed.netloc or parsed.query or parsed.fragment:
        raise ValueError(f"Not a static book URL: {url}")
    rel = Path(unquote(parsed.path))
    if rel.is_absolute() or ".." in rel.parts:
        raise ValueError(f"Unsafe page URL: {url}")
    return site / rel / "index.html" if not raw or raw.endswith("/") else site / rel


def rewrite_head(path: Path, expected: str | None = None, canonical: str | None = None) -> None:
    """Remove only SEO language alternates, leaving other link tags/menu markup."""
    html = path.read_text(encoding="utf-8")
    head = HEAD.search(html)
    if not head:
        if expected is not None:
            raise ValueError(f"Missing head in sitemap page: {path}")
        return
    seen: list[str] = []

    def rewrite_link(match: re.Match) -> str:
        a = attrs(match.group())
        rel = a.get("rel", "").lower().split()
        if "alternate" in rel and "hreflang" in a:
            return ""
        if "canonical" in rel:
            seen.append(a.get("href", ""))
            if canonical is not None:
                return f'<link rel="canonical" href="{escape(canonical, quote=True)}">'
        return match.group()

    inner = LINK.sub(rewrite_link, head.group(2))
    if expected is not None and (len(seen) != 1 or seen[0] not in {expected, canonical}):
        raise ValueError(f"Unexpected canonical in {path}: {seen}; expected {expected}")
    changed = html[:head.start(2)] + inner + html[head.end(2):]
    if changed != html:
        path.write_text(changed, encoding="utf-8")


def withhold_service_pages(site: Path, base: str, entries: dict[str, ET.Element]) -> int:
    """Mark every service page noindex and take its URL out of the sitemap entries; return the page count."""
    for url in [url for url in entries if SERVICE.match(url.removeprefix(base))]:
        del entries[url]
    marked = 0
    for path in site.rglob("*.html"):
        if not SERVICE.match(path.relative_to(site).as_posix()):
            continue
        html = path.read_text(encoding="utf-8")
        head = HEAD.search(html)
        if not head:
            raise ValueError(f"Missing head in service page: {path}")
        inner = ANY_ROBOTS.sub("", head.group(2)) + ROBOTS + "\n"
        path.write_text(html[:head.start(2)] + inner + html[head.end(2):], encoding="utf-8")
        marked += 1
    return marked


def untranslated_routes(docs: Path, uk_urls: set[str], base: str) -> set[str]:
    """Resolve untranslated source pages to their built UK URL.

    Most Markdown files have a directory URL; index/README also may become
    the containing directory. Refuse ambiguous mappings rather than assigning
    a false language pair (for example if a builder renames a README collision).
    """
    routes: set[str] = set()
    for source in sorted(docs.rglob("*.md")):
        if source.relative_to(docs).parts[0] == "_internal":      # exclude_docs in mkdocs.yml: not published
            continue
        if source.name.endswith(".en.md"):
            original = source.with_name(source.name.removesuffix(".en.md") + ".md")
            if not original.is_file():
                raise ValueError(f"English source lacks Ukrainian original: {source}")
            continue
        if source.with_name(source.stem + ".en.md").is_file():
            continue
        relative = source.relative_to(docs).with_suffix("")
        stem = relative.as_posix()
        candidates = {base + stem + "/", base + stem + ".html"}
        if source.stem.lower() in {"index", "readme"}:
            parent = relative.parent
            candidates.add(base if parent == Path(".") else base + parent.as_posix() + "/")
        matches = candidates & uk_urls
        if len(matches) != 1:
            raise ValueError(f"Cannot uniquely map untranslated source {source}: {sorted(matches)}")
        routes.update(matches)
    return routes


def read_entries(site: Path, base: str) -> dict[str, ET.Element]:
    """Accept separate URL sets or MkDocs' combined multilingual URL set."""
    entries: dict[str, ET.Element] = {}
    for path in (site / "sitemap.xml", site / "en/sitemap.xml"):
        if not path.exists() and path.parent != site:
            continue
        root = ET.parse(path).getroot()
        if root.tag != SM + "urlset":
            raise ValueError(f"Expected a sitemap URL set: {path}")
        for entry in root.findall(SM + "url"):
            loc = entry.findtext(SM + "loc")
            if not loc or not page_path(site, base, loc).is_file():
                raise ValueError(f"Sitemap URL has no built HTML page: {loc}")
            # The MkDocs i18n plugin can list the same URL in both files.
            entries.setdefault(loc, entry)
    return entries


def write_sitemap(path: Path, entries: list[ET.Element]) -> None:
    root = ET.Element(SM + "urlset")
    root.extend(entries)
    ET.indent(root, space="  ")
    xml = ET.tostring(root, encoding="utf-8", xml_declaration=True) + b"\n"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(xml)
    compressed = path.with_suffix(".xml.gz")
    if compressed.exists():
        compressed.write_bytes(gzip.compress(xml, mtime=0))


def apply_language_seo(site: Path, docs: Path, site_url: str) -> tuple[int, int]:
    base = site_url.rstrip("/") + "/"
    en_base = base + "en/"
    entries = read_entries(site, base)
    service = withhold_service_pages(site, base, entries)
    uk_urls = {url for url in entries if not url.startswith(en_base)}
    en_urls = {url for url in entries if url.startswith(en_base)}
    if not uk_urls:
        raise ValueError("Ukrainian sitemap is empty")
    untranslated = untranslated_routes(docs, uk_urls, base)
    pairs = {url: en_base + url[len(base):] for url in uk_urls}
    if en_urls - set(pairs.values()):
        raise ValueError(f"English sitemap has unpaired URLs: {sorted(en_urls - set(pairs.values()))}")

    # Even when a builder emits only one sitemap, both canonical HTML pages
    # must exist. Verify all expected pages before advertising their hreflang.
    for uk, en in pairs.items():
        if not page_path(site, base, en).is_file():
            if uk in untranslated:
                continue
            raise ValueError(f"Missing translated HTML: {en}")
        if uk not in untranslated:
            entries.setdefault(en, ET.Element(SM + "url"))
            if entries[en].find(SM + "loc") is None:
                ET.SubElement(entries[en], SM + "loc").text = en

    processed: set[Path] = set()
    uk_rows, en_rows = [], []
    for uk, en in sorted(pairs.items()):
        uk_file = page_path(site, base, uk)
        en_file = page_path(site, base, en)
        rewrite_head(uk_file, expected=uk)
        processed.add(uk_file)

        # Strip existing i18n sitemap annotations before writing the one
        # authoritative set. Preserve lastmod and other sitemap metadata.
        for url in (uk, en):
            if url in entries:
                for link in entries[url].findall(ALT):
                    if link.get("rel") == "alternate" and "hreflang" in link.attrib:
                        entries[url].remove(link)

        uk_rows.append(entries[uk])
        if uk in untranslated:
            if en_file.is_file():
                rewrite_head(en_file, expected=en, canonical=uk)
                processed.add(en_file)
            continue

        rewrite_head(en_file, expected=en)
        processed.add(en_file)
        for url in (uk, en):
            for lang, href in (("uk", uk), ("en", en)):
                ET.SubElement(entries[url], ALT, rel="alternate", hreflang=lang, href=href)
        en_rows.append(entries[en])

    # Also remove language-home annotations from 404 and non-sitemap HTML.
    # No new indexable pages or hreflang claims are created for those files.
    for html in site.rglob("*.html"):
        if html not in processed:
            rewrite_head(html)

    write_sitemap(site / "sitemap.xml", uk_rows)
    write_sitemap(site / "en/sitemap.xml", en_rows)
    print(f"language_seo: {len(en_rows)} reciprocal uk/en pairs; "
          f"{len(untranslated)} untranslated pages kept only in the UK sitemap; "
          f"{service} diagrams noindex")
    return len(en_rows), len(untranslated)


if __name__ == "__main__":
    import yaml
    from build_site import CONFIG, DOCS, SITE, _Loader

    config = yaml.load(CONFIG.read_text(encoding="utf-8"), Loader=_Loader)
    site = Path(sys.argv[1]) if len(sys.argv) > 1 else SITE
    apply_language_seo(site, DOCS, config["site_url"])
