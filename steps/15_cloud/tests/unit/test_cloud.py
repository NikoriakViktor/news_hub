"""Крок 15: адреса бази від хостингу, список залежностей і те, що поїде в хмару."""
import re
import tomllib
from pathlib import Path

import pytest

from news_hub.db import async_url, make_engine

ROOT = Path(__file__).resolve().parents[2]


@pytest.mark.parametrize("given, expected", [
    ("postgresql://u:p%40ss@db.example/news?sslmode=require&channel_binding=require",
     "postgresql+asyncpg://u:p%40ss@db.example/news?ssl=require"),
    ("postgres://u:p@db.example:5433/news", "postgresql+asyncpg://u:p@db.example:5433/news"),
    ("postgresql+asyncpg://news:news@localhost:5432/news_hub", "postgresql+asyncpg://news:news@localhost:5432/news_hub"),
    ("sqlite+aiosqlite:///news_hub.db", "sqlite+aiosqlite:///news_hub.db"),
])
def test_hosting_url_becomes_asyncpg_url(given: str, expected: str) -> None:
    assert async_url(given) == expected


def test_engine_accepts_the_converted_url() -> None:
    engine = make_engine(async_url("postgresql://u:p@db.example/news?sslmode=require&channel_binding=require"))
    assert engine.driver == "asyncpg" and dict(engine.url.query) == {"ssl": "require"}


def test_pyproject_and_requirements_list_the_same_packages() -> None:
    """Різниця одна: у хмарі потрібна команда `fastapi`, а в образі Docker працює uvicorn напряму."""
    lines = (ROOT / "requirements.txt").read_text(encoding="utf-8").splitlines()
    requirements = {line.split("#")[0].strip().replace("[opentelemetry]", "[standard]") for line in lines} - {""}
    project = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]
    assert set(project["dependencies"]) == requirements


def test_cloud_and_docker_run_the_same_versions() -> None:
    """uv.lock (хмара) і requirements.lock (образ): спільні пакети — однакових версій."""
    docker = dict(re.findall(r"^([\w.-]+)==([^\s;]+)", (ROOT / "requirements.lock").read_text(encoding="utf-8"), re.M))
    packages = tomllib.loads((ROOT / "uv.lock").read_text(encoding="utf-8"))["package"]
    cloud = {package["name"]: package.get("version") for package in packages}
    common = docker.keys() & cloud.keys()
    assert len(common) > 40
    assert {name: cloud[name] for name in common} == {name: docker[name] for name in common}


def test_data_and_backups_stay_at_home(tmp_path: Path) -> None:
    """Та сама функція, якою `fastapi deploy` вибирає файли. Папка без git: .gitignore тут не діє."""
    archive = pytest.importorskip("fastapi_cloud_cli.commands.deploy.archive")
    names = ["news_hub/api.py", "news_hub.db", "backups/dump.sql", ".env", "tests/test_x.py", "migrations/env.py"]
    for name in names:
        (tmp_path / name).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / name).write_text("x")
    (tmp_path / ".fastapicloudignore").write_text((ROOT / ".fastapicloudignore").read_text(encoding="utf-8"))
    sent = {path.relative_to(tmp_path).as_posix() for path in archive._rignore_walk(tmp_path) if path.is_file()}
    assert sent == {"news_hub/api.py", "migrations/env.py"}
