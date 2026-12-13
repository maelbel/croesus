"""Keeps the per-app modules in app/modules from importing each other freely.

A module may import from `app.core`, `app.api` (shared helpers) and itself.
A dependency on another module must be declared in ALLOWED_DEPENDENCIES,
so that it is a reviewed decision rather than an accident.
"""

import ast
from pathlib import Path

import pytest

APP_DIR = Path(__file__).resolve().parents[1] / "app"
MODULES_DIR = APP_DIR / "modules"

SHARED_PACKAGES = ("app.core", "app.api", "app.platform")

# module name -> other modules it may import from, e.g. {"budget": {"cashflow"}}
ALLOWED_DEPENDENCIES: dict[str, set[str]] = {
    # The ledger needs accounts, and derives cash accounts' valuations.
    "cashflow": {"wealth"},
    # Envelopes filled by categories read the ledger (cash flow feeds the budget).
    "budget": {"cashflow"},
    # The Assistant's read-only tools wrap the other apps' services, so its figures are theirs.
    "assistant": {"cashflow", "budget", "wealth"},
    # Insights sets contributions (cash flow) against values and ceilings (wealth).
    "insights": {"cashflow", "wealth"},
    # Export everything writes every app's tables; the net worth report is wealth's figures.
    "export": {"budget", "cashflow", "wealth"},
}

MODULE_NAMES = sorted(
    path.name for path in MODULES_DIR.iterdir() if (path / "__init__.py").is_file()
)


def _dotted_name(path: Path) -> str:
    parts = path.relative_to(APP_DIR.parent).with_suffix("").parts
    if parts[-1] == "__init__":
        parts = parts[:-1]
    return ".".join(parts)


def _imported_names(path: Path) -> set[str]:
    """Absolute names of everything `path` imports, relative imports resolved."""
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    package = _dotted_name(path)
    if path.name != "__init__.py":
        package = package.rpartition(".")[0]

    names: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            names.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            if node.level:
                base = package.rsplit(".", node.level - 1)[0] if node.level > 1 else package
                names.add(f"{base}.{node.module}" if node.module else base)
            else:
                names.add(node.module)
    return names


def _belongs_to(name: str, package: str) -> bool:
    return name == package or name.startswith(f"{package}.")


def _boundary_violations(source_dir: Path, allowed: tuple[str, ...]) -> list[str]:
    violations = []
    for path in sorted(source_dir.rglob("*.py")):
        for name in sorted(_imported_names(path)):
            if _belongs_to(name, "app") and not any(_belongs_to(name, a) for a in allowed):
                violations.append(f"{path.relative_to(APP_DIR.parent)} imports {name}")
    return violations


def test_modules_are_discovered():
    assert {"assistant", "auth", "budget", "cashflow", "dashboard", "pulse", "system", "wealth"} <= set(MODULE_NAMES)


@pytest.mark.parametrize("module", MODULE_NAMES)
def test_module_imports_only_shared_code_and_declared_dependencies(module):
    allowed = (
        *SHARED_PACKAGES,
        f"app.modules.{module}",
        *(f"app.modules.{dep}" for dep in ALLOWED_DEPENDENCIES.get(module, ())),
    )
    assert _boundary_violations(MODULES_DIR / module, allowed) == []


@pytest.mark.parametrize("shared", SHARED_PACKAGES)
def test_shared_code_does_not_depend_on_modules(shared):
    source_dir = APP_DIR / shared.removeprefix("app.")
    assert _boundary_violations(source_dir, SHARED_PACKAGES) == []
