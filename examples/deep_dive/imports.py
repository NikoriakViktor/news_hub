"""Граф імпортів news_hub (лише внутрішні модулі): хто кого імпортує — з коду, а не з пам'яті.

    python examples/deep_dive/imports.py steps/12_ci_cd
"""
import ast
import sys
from pathlib import Path

root = Path(sys.argv[1])                      # steps/12_ci_cd


def modname(p: Path) -> str:
    parts = list(p.relative_to(root).with_suffix("").parts)
    return ".".join(parts[:-1] if parts[-1] == "__init__" else parts)


def internal(p: Path) -> list[str]:
    me = modname(p)
    pkg = me if p.name == "__init__.py" else me.rsplit(".", 1)[0]
    out = set()
    for node in ast.walk(ast.parse(p.read_text(encoding="utf-8"))):
        if isinstance(node, ast.ImportFrom):
            if node.level:                                         # from .x / from ..x / from . import x
                base = pkg.split(".")[: len(pkg.split(".")) - (node.level - 1)]
                if node.module:
                    out.add(".".join(base + [node.module]))
                else:
                    out.update(".".join(base + [alias.name]) for alias in node.names)
            elif node.module and node.module.startswith("news_hub"):
                out.add(node.module)
    return sorted(o for o in out if o.startswith("news_hub") and o != me)


for p in sorted((root / "news_hub").rglob("*.py")):
    print(modname(p), "->", ", ".join(m.removeprefix("news_hub.") for m in internal(p)))
