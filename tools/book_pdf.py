"""Print the Ukrainian edition from the repository root. Never run notebook code."""
import base64
import hashlib
import json
import mimetypes
import os
import re
import subprocess
from html import escape
from pathlib import Path
from urllib.parse import urljoin, unquote

import devbooks_edition as edition
import markdown
import pymupdf as pdf
import yaml
from bs4 import BeautifulSoup
from playwright.sync_api import sync_playwright

ROOT = Path("docs").resolve()
BASE = edition.BASE
OUT = Path("dist")
CSS = """
@page {size:A4; margin:18mm 18mm 20mm}
body{font:10.6pt/1.48 'DejaVu Sans'; color:#1c3042; overflow-wrap:anywhere;margin:0}
h1,h2,h3,h4,summary,.label{break-after:avoid;color:#094760;line-height:1.2}
h1{font-size:21pt}h2{font-size:16pt}h3{font-size:13pt}
.label,summary,blockquote{color:#086c69}
.label{font-size:9pt;letter-spacing:.06em;font-weight:bold;border-top:3px solid;padding-top:9px}
pre,blockquote,.admonition,details{margin:10px 0;padding:10px 14px;background:#eff5f6;border-left:3px solid #198684}
pre,code{font:9pt/1.38 'DejaVu Sans Mono';white-space:pre-wrap;overflow-wrap:anywhere}
pre{break-inside:avoid;background:#edf2fa;border-color:#48699a}
.output{background:white;border-color:#b5c7cf}
img,svg{display:block;max-width:100%;height:auto;max-height:210mm;object-fit:contain;margin:auto}
table{border-collapse:collapse;width:100%;font-size:9pt;table-layout:fixed}
td,th{border-bottom:1px solid #adc0ce;padding:4px;text-align:left}
th{background:#e0efef}tr{break-inside:avoid}a{color:#075f86}
"""

def walk(node, title=""):
    if isinstance(node, list):
        for item in node:
            yield from walk(item, title)
    elif isinstance(node, dict):
        for name, value in node.items():
            yield from walk(value, name)
    elif not node.startswith("en/"):
        yield node, title

def pages():
    nav = yaml.safe_load("nav:" + Path("mkdocs.yml").read_text().split("\nnav:", 1)[1])["nav"]
    items = {}
    for group in nav:
        for name, title in walk(group):
            items.setdefault(name, (next(iter(group)), title))
    missing = {str(p.relative_to(ROOT)) for p in ROOT.rglob("*")
               if p.suffix in (".md", ".ipynb") and p.relative_to(ROOT).parts[0] != "en"
               and ".ipynb_checkpoints" not in p.parts} - items.keys()
    for name in sorted(missing):
        if name.startswith(("_internal/", "reference/legacy_")) or name.endswith((".en.md", ".en.ipynb")):
            continue
        source = (ROOT / name).read_text()
        h1 = re.search(r"^# (.+)$", source, re.M)
        items[name] = ("Додаткові матеріали", h1[1] if h1 else name)
    if not items:
        raise ValueError(f"Check Ukrainian navigation: {missing}")
    return items

def md(s):
    s = re.sub(r"\A---\n.*?\n---\n", "", s, flags=re.S)
    s = re.sub(r'^=== "(.+)"$', r'!!! note "\1"', s, flags=re.M)
    return markdown.markdown(s, extensions=["tables", "attr_list", "admonition",
        "pymdownx.details", "pymdownx.superfences", "pymdownx.highlight"],
        extension_configs={"pymdownx.highlight": {"use_pygments": False}})

def content(p):
    if p.suffix == ".md":
        yield md(p.read_text())
        return
    for cell in json.loads(p.read_text())["cells"]:
        source = "".join(cell["source"])
        if cell["cell_type"] == "markdown":
            yield md(source)
        elif source.strip():
            yield f"<pre>{escape(source)}</pre>"
        for out in cell.get("outputs", []):
            data = out.get("data", {})
            if "image/png" in data:
                yield '<img src="data:image/png;base64,' + "".join(data["image/png"]) + '">'
            else:
                value = "".join(out.get("text", data.get("text/plain", out.get("traceback", []))))
                if value:
                    yield '<pre class="output">' + escape(re.sub(r"\x1b\[[0-9;]*m", "", value)) + "</pre>"

def render(name):
    soup = BeautifulSoup("\n".join(content(ROOT / name)), "html.parser")
    for el in soup.select("script, style, link, object, embed, base"):
        el.decompose()
    for el in soup.find_all(True):
        for attr in list(el.attrs):
            if attr.startswith("on"):
                del el[attr]
    for el in soup.select("details"):
        el["open"] = ""
    for el in soup.select("img"):
        src = el.get("src", "")
        if src.startswith("data:image/"):
            continue
        if src.startswith(("http", "//")):
            el.replace_with(el.get("alt", ""))
            continue
        path = (ROOT / name).parent.joinpath(unquote(src)).resolve()
        if not path.is_relative_to(ROOT):
            raise ValueError(src)
        el["src"] = "data:" + mimetypes.guess_type(path)[0] + ";base64," + base64.b64encode(path.read_bytes()).decode()
    for el in soup.select("a[href],iframe[src]"):
        url = urljoin(BASE + name, el.get("href", el.get("src")))
        if url.startswith(BASE):
            url = re.sub(r"(?:/index)?\.(?:md|ipynb)(?=#|$)", "/", url)
        if el.name == "iframe":
            el.name = "a"
            el.string = "Відкрити інтерактивну схему"
        el["href"] = url
    return str(soup)

def build(browser, revision):
    page = browser.new_page()
    page.route("**/*", lambda route: route.abort())
    page.emulate_media(media="print")
    js = Path("mermaid.js").read_bytes()
    if hashlib.sha256(js).hexdigest() != "07e37dfa97b337ccc85365d57eddf99b9706f09db3b59b260d0333b23b343c4b":
        raise ValueError("Unexpected mermaid.js")
    page.add_script_tag(content=js.decode())
    page.evaluate("mermaid.initialize({startOnLoad:false,securityLevel:'strict',flowchart:{htmlLabels:false}})")
    book = pdf.open()
    toc, manifest = [], []
    def append(body):
        page.evaluate("""html => {document.body.innerHTML=html}""",
                      "<style>"+CSS+"</style>"+body)
        page.evaluate("""async () => {
          for (const d of document.querySelectorAll('pre > code.language-mermaid')) {
            try {
              const r=await mermaid.render('chart'+Math.random().toString(36).slice(2),d.textContent)
              d.parentElement.outerHTML=r.svg
            } catch(e) { console.warn(String(e)) }
          }
          await Promise.all(Array.from(document.images,i=>i.decode()))
        }""")
        raw = page.pdf(prefer_css_page_size=True, print_background=True)
        with pdf.open(stream=raw, filetype="pdf") as part:
            book.insert_pdf(part)
    record = edition.read()
    doi = os.getenv("BOOK_DOI", "").strip()
    if doi:
        if not re.fullmatch(r"10[.]5281/zenodo[.][0-9]+", doi):
            raise ValueError("Check the reserved Zenodo DOI")
        if record["doi"] and record["doi"] != doi:
            raise ValueError("BOOK_DOI conflicts with publishing/edition.json")
        record["doi"] = doi
    for label, body in edition.front(record, revision):
        start = len(book) + 1
        toc.append([1, label, start])
        append(body)
        if len(book) != start:
            raise ValueError(f"Front matter overflow: {label}")
    last = None
    for i, (name, (group, title)) in enumerate(pages().items(), 1):
        print(i, name, flush=True)
        start = len(book)+1
        if group != last:
            toc.append([1, group, start])
            last = group
        if title != group:
            toc.append([2, title, start])
        append(f'<div class="label">{i:03}  /  {escape(group)}</div>'+render(name))
        manifest.append(dict(source=name, first=start, last=len(book)))
    toc.append([1, "Ліцензії", len(book)+1])
    append("<h1>Ліцензії</h1>"+md(Path("LICENSE-CONTENT.md").read_text())+
           "<pre>"+escape(Path("LICENSE").read_text())+"</pre>")
    book.set_toc(toc)
    book.set_metadata({"author": edition.author(record), "title": edition.title(record),
                       "subject": edition.citation(record),
                       "keywords": ", ".join(record["keywords"])})
    for i, sheet in enumerate(book):
        if not sheet.get_text().strip() and not sheet.get_images() and not sheet.get_drawings():
            raise ValueError(f"Empty page {i+1}")
        if i:
            sheet.insert_text((51,812), f"FASTAPI     /     VIKTOR NIKORIAK                     {i+1:04}",
                              fontsize=8, color=(.12,.36,.42))
    OUT.mkdir(exist_ok=True)
    edition.export(record, OUT)
    dest = OUT/"FastAPI-UK.pdf"
    book.save(dest, garbage=1, deflate=True)
    digest = hashlib.sha256(dest.read_bytes()).hexdigest()
    (OUT/"SHA256SUMS").write_text(f"{digest}  {dest.name}\n")
    (OUT/"edition.json").write_text(json.dumps(dict(commit=revision, edition=record, doi=record["doi"], pages=len(book),
        sha256=digest, chapters=manifest), ensure_ascii=False, indent=2))
    print(len(book), digest)

if __name__ == "__main__":
    revision = os.getenv("BOOK_COMMIT") or subprocess.check_output(["git","rev-parse","HEAD"], text=True).strip()
    with sync_playwright() as pw:
        build(pw.chromium.launch(executable_path=os.getenv("CHROMIUM")), revision)
