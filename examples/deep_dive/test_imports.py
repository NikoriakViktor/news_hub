"""Deep Dive: які тестові файли прямо імпортують кожен модуль news_hub (модуль `ast`, без імпорту тестів).

    python examples/deep_dive/test_imports.py steps/12_ci_cd
"""
import ast
import sys
from collections import defaultdict
from pathlib import Path

root = Path(sys.argv[1] if len(sys.argv) > 1 else ".")
users: dict[str, set[str]] = defaultdict(set)
for path in sorted((root / "tests").rglob("*.py")):
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        names: list[str] = []
        if isinstance(node, ast.ImportFrom) and node.module and node.module.startswith("news_hub"):
            names = [node.module] + [f"{node.module}.{alias.name}" for alias in node.names]
        elif isinstance(node, ast.Import):
            names = [alias.name for alias in node.names if alias.name.startswith("news_hub")]
        for name in names:
            module = name.removeprefix("news_hub.")
            if (root / "news_hub" / (module.replace(".", "/") + ".py")).exists():
                users[module].add(path.stem)
modules = sorted(p.relative_to(root / "news_hub").with_suffix("").as_posix().replace("/", ".")
                 for p in (root / "news_hub").rglob("*.py") if p.name != "__init__.py")
for module in modules:
    print(f"{module:16} {len(users[module]):2}  {', '.join(sorted(users[module])) or '—'}")
