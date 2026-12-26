"""Give every built page its own meta description.

Zensical and MkDocs fall back to the book's site_description on pages that set none, so all
chapters share one snippet in search results. After the build, this script finds those shared
defaults (descriptions repeated on 5+ pages: one per language in a bilingual book) and replaces
them, page by page, with the page's own first real paragraph (about 155 characters, cut at a word).
Pages with their own `description:` front matter and the home pages keep theirs.
og:description and twitter:description get the same text when they repeat a default.

Usage:  python tools/page_descriptions.py site
"""

from __future__ import annotations

import html
import re
import sys
from collections import Counter
from pathlib import Path

LIMIT = 155
PROMISE = re.compile(r'(?:Що ти винесеш з цього розділу|What you will take away from this chapter)\W+(?=\w)')
NAVIGATION = re.compile(r'^(?:Маршрут «|(?:The )?[“"]?Zero to Hero|Route ["“]|The [“"]Zero)')
META = re.compile(r'(<meta (?:name|property)="(?:description|og:description|twitter:description)" content=")([^"]*)(")')
DESC = re.compile(r'<meta name="description" content="([^"]*)"')
ARTICLE = re.compile(r'<article[^>]*>(.*?)</article>', re.S)
PARA = re.compile(r'<(p|blockquote|li)\b[^>]*>(.*?)</\1>', re.S)
SKIP = re.compile(r'colab\.research\.google\.com|Open In Colab|^\s*$')


def text_of(fragment: str) -> str:
    fragment = re.sub(r'<(script|style)\b.*?</\1>', ' ', fragment, flags=re.S)
    fragment = re.sub(r'<[^>]+>', ' ', fragment)
    text = re.sub(r'\s+', ' ', html.unescape(fragment)).strip()
    return re.sub(r'\s+([,.;:!?…)])', r'\1', text).replace('( ', '(')


def shorten(text: str) -> str:
    if len(text) <= LIMIT:
        return text
    cut = text[: LIMIT - 1]
    cut = cut[: cut.rfind(' ')] if ' ' in cut else cut
    return cut.rstrip(' ,;:—-') + '…'


def first_paragraph(page: str) -> str | None:
    match = ARTICLE.search(page)
    body = match.group(1) if match else page
    parts: list[str] = []
    for _, inner in PARA.findall(body):  # a short lead-in ("…:") is joined with what follows
        if SKIP.search(inner):
            continue
        text = text_of(inner)
        if promise := PROMISE.search(text):  # the chapter's own summary is the best snippet
            return shorten(text[promise.end():])
        if NAVIGATION.search(text):
            continue
        if len(text) < 20 and not parts:
            continue
        parts.append(text)
        if sum(map(len, parts)) >= 110:
            break
    return shorten(' '.join(parts)) if parts and sum(map(len, parts)) >= 40 else None


def main(site: Path) -> None:
    pages = [p for p in site.rglob('*.html') if p.name != '404.html']
    found = {p: DESC.search(p.read_text(encoding='utf-8')) for p in pages}
    counts = Counter(m.group(1) for m in found.values() if m)
    if not counts:
        print('page_descriptions: no meta descriptions found')
        return
    defaults = {text for text, n in counts.items() if n >= 5}
    homes = {site / 'index.html'} | {p for p in site.glob('*/index.html') if p.parent.name in {'en', 'uk'}}
    changed = 0
    for page_path, match in found.items():
        if not match or match.group(1) not in defaults or page_path in homes:
            continue
        page = page_path.read_text(encoding='utf-8')
        own = first_paragraph(page)
        if not own:
            continue
        value = html.escape(own, quote=True)
        new = META.sub(lambda m: m.group(1) + value + m.group(3) if m.group(2) in defaults else m.group(0), page)
        if new != page:
            page_path.write_text(new, encoding='utf-8')
            changed += 1
    print(f'page_descriptions: {changed} of {len(pages)} pages got their own description')


if __name__ == '__main__':
    main(Path(sys.argv[1] if len(sys.argv) > 1 else 'site'))
