"""Test that importing the integration does not use deprecated APIs.

Usage at runtime is covered by the fail_on_deprecated_api fixture. Deprecated
constants and aliases are already reported on import, before any test runs, so
the modules are imported in a fresh interpreter here.
"""

from pathlib import Path
import subprocess
import sys

from .conftest import deprecation_messages

IMPORT_ALL_MODULES = """
import importlib, logging, pkgutil
logging.basicConfig(level=logging.WARNING)
import custom_components.senertec as integration
for module in pkgutil.iter_modules(integration.__path__):
    importlib.import_module(f"{integration.__name__}.{module.name}")
"""


def test_imports_use_no_deprecated_api() -> None:
    """Test that no module imports something deprecated."""
    result = subprocess.run(
        [sys.executable, "-c", IMPORT_ALL_MODULES],
        cwd=Path(__file__).parent.parent,
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr
    found = deprecation_messages(result.stderr.splitlines())
    assert not found, "\n".join(found)
