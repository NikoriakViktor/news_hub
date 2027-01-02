"""Generate front matter and offline deposit metadata from a single edition record."""
import json
import re
from datetime import date
from html import escape
from pathlib import Path
from urllib.parse import quote

import yaml

BASE = "https://nikoriak.dev/news_hub/"
REPO = "https://github.com/NikoriakViktor/news_hub"
SOURCE = Path("publishing/edition.json")


def validate(e):
    if not re.fullmatch(r"[0-9]+(?:[.][0-9]+){1,2}", e["version"]):
        raise ValueError("Invalid edition version")
    if e["publication_date"]:
        date.fromisoformat(e["publication_date"])
    if e["doi"] and not re.fullmatch(r"10[.][0-9]{4,9}/[^\s]+", e["doi"]):
        raise ValueError("Expected a bare edition DOI")
    if e["isbn"]:
        n = e["isbn"].replace("-", "")
        if not re.fullmatch(r"97[89][0-9]{10}", n) or sum(
            int(c) * (1 if i % 2 == 0 else 3) for i, c in enumerate(n)
        ) % 10:
            raise ValueError("Invalid ISBN-13")
    if e["orcid"]:
        if not re.fullmatch(r"(?:[0-9]{4}-){3}[0-9]{3}[0-9X]", e["orcid"]):
            raise ValueError("Invalid ORCID format")
        total = 0
        for c in e["orcid"].replace("-", "")[:-1]:
            total = (total + int(c)) * 2
        if e["orcid"][-1] != "0123456789X"[(12 - total % 11) % 11]:
            raise ValueError("Invalid ORCID check digit")


def read():
    e = json.loads(SOURCE.read_text(encoding="utf-8"))
    validate(e)
    return e


def title(e):
    return f"{e['title']} — {e['subtitle']}"


def author(e):
    return f"{e['given']} {e['family']}"


def citation(e):
    year = f" ({e['publication_date'][:4]})" if e["publication_date"] else ""
    url = "https://doi.org/" + quote(e["doi"], safe="/") if e["doi"] else BASE
    return (f"{e['family']}, {e['given'][0]}.{year} {title(e)}. "
            f"{e['series']}, версія {e['version']}. {url}")


def export(e, folder):
    validate(e)
    person = {"name": f"{e['family']}, {e['given']}"}
    names = {"family-names": e["family"], "given-names": e["given"]}
    if e["orcid"]:
        person["orcid"] = e["orcid"]
        names["orcid"] = "https://orcid.org/" + e["orcid"]
    rights = "Text and illustrations © 2026 Viktor Nikoriak (CC BY 4.0). Code examples: MIT."
    metadata = dict(upload_type="publication", publication_type="book", title=title(e),
                    creators=[person], language="ukr", version=e["version"],
                    keywords=e["keywords"], access_right="open", license="cc-by-4.0",
                    description="".join(f"<p>{escape(p)}</p>" for p in
                                        [e["series"], e["uk"], e["en"], rights]),
                    related_identifiers=[dict(identifier=BASE, relation="isVariantFormOf"),
                                         dict(identifier=REPO, relation="isDerivedFrom")])
    book = dict(type="book", authors=[names], title=title(e), version=e["version"],
                url=BASE, languages=["uk"], **{"collection-title": e["series"]})
    if e["isbn"]:
        metadata["imprint_isbn"] = book["isbn"] = e["isbn"]
    if e["publication_date"]:
        metadata["publication_date"] = book["date-released"] = e["publication_date"]
        book["year"] = int(e["publication_date"][:4])
    if e["doi"]:
        book["doi"] = e["doi"]
    # A reserved Zenodo DOI belongs to the existing draft, never to a new deposit.
    cff = {"cff-version": "1.2.0", "message": "Please cite the book using the preferred citation.",
           "authors": [names.copy()], "title": title(e), "version": e["version"],
           "repository-code": REPO, "url": BASE, "preferred-citation": book}
    folder.mkdir(exist_ok=True, parents=True)
    (folder / "CITATION.cff").write_text(yaml.safe_dump(cff, allow_unicode=True, sort_keys=False))
    (folder / "zenodo-draft.json").write_text(json.dumps(
        {"metadata": metadata}, ensure_ascii=False, indent=2) + "\n")
    (folder / "citation.txt").write_text(citation(e) + "\n")


def front(e, revision):
    v = {k: escape(str(x)) if x else "" for k, x in e.items()}
    name = escape(author(e))
    year = v["publication_date"][:4]
    # The figure is a nested sequence of code blocks, drawn with print-safe CSS.
    bars = "".join(
        f'<i style="margin-left:{indent * 10}mm;width:{width}mm;background:{color}"></i>'
        for indent, width, color in [
            (0, 68, "#ffc65e"), (1, 98, "#66d9c8"), (2, 52, "#fff"),
            (2, 82, "#fff"), (1, 42, "#66d9c8"), (2, 105, "#fff"), (0, 36, "#ffc65e")]
    )
    yield "Обкладинка", f"""
    <section style="height:255mm;background:#163346;color:white;padding:13mm;box-sizing:border-box">
    <div style="font-size:14pt;font-weight:bold;color:#82e1d3">{v['series']}
    <span style="float:right;font-size:10pt">UK / {v['version']}</span></div>
    <div style="margin:22mm 0 17mm;border-top:1px solid #66919e;padding-top:5mm">{name}</div>
    <div style="font:bold 47pt/1.1 'DejaVu Sans';letter-spacing:-.05em">{v['title']}</div>
    <div style="font-size:16pt;margin:6mm 0 20mm;max-width:125mm">{v['subtitle']}</div>
    <style>.blocks i{{display:block;height:4mm;margin-bottom:3mm;border-radius:1mm}}</style>
    <div class="blocks">{bars}</div>
    <div style="border-top:1px solid #66919e;margin-top:18mm;padding-top:5mm">
    ПРАКТИКУМ І ДОВІДНИК <span style="float:right">nikoriak.dev</span></div></section>"""

    ids = []
    if v["orcid"]:
        ids.append(f'ORCID · <a href="https://orcid.org/{v["orcid"]}">{v["orcid"]}</a>')
    if v["isbn"]:
        ids.append("ISBN · " + v["isbn"])
    if v["doi"]:
        link = "https://doi.org/" + escape(quote(e["doi"], safe="/"))
        ids.append(f'DOI · <a href="{link}">{v["doi"]}</a>')
    yield "Титульна сторінка", f"""
    <div class="label">{v['series']} / УКРАЇНСЬКЕ ВИДАННЯ</div>
    <p style="margin-top:24mm;font-size:14pt">{name}</p>
    <h1 style="font-size:29pt;margin-bottom:3mm">{v['title']}</h1>
    <h2>{v['subtitle']}</h2>
    <p>Практикум і довідник · Електронне видання · Версія {v['version']} {year}</p>
    <p style="margin:14mm 0">{'<br>'.join(ids)}</p>
    <div class="label">Рекомендоване цитування</div>
    <p>{escape(citation(e))}</p>
    <p>Онлайн-видання · <a href="{BASE}">{BASE}</a></p>
    <p>© 2026 {name}<br>Текст, схеми й ілюстрації · CC BY 4.0<br>Програмний код · MIT</p>
    <small>Збірка · {escape(revision)}</small>"""

    yield "Анотації", f"""
    <div class="label">{v['series']} / АНОТАЦІЇ</div>
    <h1>Анотація</h1><p>{v['uk']}</p>
    <h2 lang="en">{v['english_title']}</h2><p lang="en">{v['en']}</p>
    <h2>Як працювати з книгою</h2>
    <p>{v['practice']}</p>
    <p>Розділи доступні в закладках PDF. Щоб виконати вправу, відкрийте
    <a href="{BASE}">онлайн-видання</a> та перейдіть до відповідного розділу.</p>"""


if __name__ == "__main__":
    export(read(), Path("publishing"))
    Path("publishing/CITATION.cff").replace("CITATION.cff")
