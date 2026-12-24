"""Build the bilingual book with Zensical: Ukrainian at the site root, English under /en/.

Zensical reads mkdocs.yml but does not run mkdocs-static-i18n, so this script does its job.
mkdocs.yml itself stays a working MkDocs config (``mkdocs build`` is the fallback builder).
Each pass builds a temporary project whose config inherits mkdocs.yml:

1. Ukrainian pass: a copy of ``docs/`` without the ``*.en.md`` pages -> ``site/``.
2. English pass: a copy of ``docs/`` where every ``x.en.md`` replaces ``x.md`` (a page without
   an ``.en.md`` keeps its Ukrainian text, like ``fallback_to_default``). site_name,
   site_description, copyright and the menu labels (``nav_translations``) come from
   ``plugins.i18n.languages[en]``; ``site_url`` ends with ``/en/``, ``theme.language`` is ``en``.
   Output -> ``site/en/``.
3. Language switcher: every page's "Українська" / "English" link points at the same page in the
   other language (or at that language's home page when there is no counterpart).
4. SEO: publish reciprocal language annotations in the sitemaps, not language-home HTML tags.

Usage (from anywhere):  python tools/build_site.py
"""

from __future__ import annotations

import posixpath
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from urllib.parse import urlsplit

import yaml

from language_seo import apply_language_seo

ROOT = Path(__file__).resolve().parent.parent
CONFIG = ROOT / "mkdocs.yml"
DOCS = ROOT / "docs"
SITE = ROOT / "site"
EN_DIR = "en"


class _Loader(yaml.SafeLoader):
    """Reads mkdocs.yml; the !!python/... tags (Markdown extension options) are not needed here."""


_Loader.add_multi_constructor("tag:yaml.org,2002:python/", lambda loader, suffix, node: None)
_Loader.add_constructor("!ENV", lambda loader, node: None)


def zensical() -> str:
    local = Path(sys.executable).with_name("zensical")
    exe = str(local) if local.exists() else shutil.which("zensical")
    if not exe:
        sys.exit("zensical is not installed: pip install -r requirements-docs.txt")
    return exe


def run_build(config: Path) -> None:
    cmd = [zensical(), "build", "--clean", "--strict", "-f", str(config)]
    print("$", " ".join(cmd), flush=True)
    subprocess.run(cmd, cwd=config.parent, check=True)


def languages(config: dict) -> dict[str, dict]:
    for plugin in config.get("plugins") or []:
        if isinstance(plugin, dict) and "i18n" in plugin:
            found = {lang["locale"]: lang for lang in plugin["i18n"].get("languages", [])}
            if {"uk", "en"} <= found.keys():
                return found
    sys.exit("mkdocs.yml needs plugins.i18n.languages with the locales uk and en")


def translate_nav(items: list, labels: dict) -> list:
    """Translate menu labels like mkdocs-static-i18n: exact title -> nav_translations."""
    result = []
    for item in items:
        if isinstance(item, dict):
            result.append(
                {
                    labels.get(title, title): translate_nav(value, labels) if isinstance(value, list) else value
                    for title, value in item.items()
                }
            )
        else:
            result.append(item)
    return result


def build_language(config: dict, locale: str, work: Path) -> None:
    langs = languages(config)
    site_url = config["site_url"].rstrip("/") + "/"
    docs = work / "docs"
    if locale == "uk":
        shutil.copytree(DOCS, docs, ignore=shutil.ignore_patterns("*.en.md"))
    else:
        shutil.copytree(DOCS, docs)
        for page in sorted(docs.rglob("*.en.md")):
            page.replace(page.with_name(page.name[: -len(".en.md")] + ".md"))

    override = {
        "INHERIT": str(CONFIG),
        "docs_dir": "docs",
        "site_dir": "site",
        # the temporary config lives elsewhere: give the theme overrides by absolute path
        "theme": {"custom_dir": str(ROOT / "overrides")},
        "extra": {
            "alternate": [
                {"name": langs["uk"].get("name", "Українська"), "link": site_url, "lang": "uk"},
                {"name": langs["en"].get("name", "English"), "link": f"{site_url}{EN_DIR}/", "lang": "en"},
            ]
        },
    }
    if locale == "en":
        en = langs["en"]
        override.update(
            site_url=f"{site_url}{EN_DIR}/",
            theme={"language": "en", "custom_dir": str(ROOT / "overrides")},
            nav=translate_nav(config["nav"], en.get("nav_translations") or {}),
        )
        for key in ("site_name", "site_description", "copyright"):
            if en.get(key):
                override[key] = en[key]
    work_config = work / "mkdocs.yml"
    work_config.write_text(yaml.safe_dump(override, allow_unicode=True, sort_keys=False), encoding="utf-8")
    run_build(work_config)
    shutil.move(str(work / "site"), str(SITE / EN_DIR if locale == "en" else SITE))


# --- language switcher ---------------------------------------------------------------------------

SELECT_LINK = re.compile(r'<a href="[^"]*" hreflang="(\w+)" class="md-select__link">')


def directory_url(path: str) -> str:
    """use_directory_urls: .../index.html is served as .../"""
    if path == "index.html":
        return ""
    return path[: -len("index.html")] if path.endswith("/index.html") else path


def relative(page: str, target: str) -> str:
    """Relative href from the page (path from the site root) to the target (path from the site root)."""
    start = posixpath.dirname(page) or "."
    rel = posixpath.relpath(target or ".", start)
    if (target == "" or target.endswith("/")) and not rel.endswith("/"):
        rel += "/"
    return rel


def link_languages(site_path: str) -> None:
    """site_path: the path of site_url, e.g. /news_hub/ (404.html is served at any URL)."""
    bases = {"uk": "", "en": f"{EN_DIR}/"}
    for lang, base in bases.items():
        root = SITE / base if base else SITE
        for html in root.rglob("*.html"):
            page = html.relative_to(SITE).as_posix()
            if lang == "uk" and page.startswith(bases["en"]):
                continue
            text = html.read_text(encoding="utf-8")
            if "md-select__link" not in text:
                continue
            inner = page[len(base):]

            def target(other: str) -> str:
                counterpart = bases[other] + inner
                if inner != "404.html" and (SITE / counterpart).exists():
                    return directory_url(counterpart)
                return bases[other]

            def href_to(target_path: str) -> str:
                return site_path + target_path if inner == "404.html" else relative(page, target_path)

            def menu(match: re.Match) -> str:
                href = href_to(target(match.group(1)))
                return f'<a href="{href}" hreflang="{match.group(1)}" class="md-select__link">'

            new = SELECT_LINK.sub(menu, text)
            if new != text:
                html.write_text(new, encoding="utf-8")


def main() -> None:
    config = yaml.load(CONFIG.read_text(encoding="utf-8"), Loader=_Loader)
    shutil.rmtree(SITE, ignore_errors=True)
    for locale in ("uk", "en"):
        with tempfile.TemporaryDirectory(prefix=f"zensical-{locale}-") as tmp:
            build_language(config, locale, Path(tmp))
    link_languages(urlsplit(config["site_url"]).path.rstrip("/") + "/")
    apply_language_seo(SITE, DOCS, config["site_url"])
    print(f"Built {SITE} (uk) and {SITE / EN_DIR} (en)")


if __name__ == "__main__":
    main()

