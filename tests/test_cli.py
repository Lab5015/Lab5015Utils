"""Every command declared in pyproject.toml must exist and answer --help."""
import importlib
import re
import subprocess
import sys
from pathlib import Path

import pytest

PYPROJECT = Path(__file__).resolve().parents[1] / "pyproject.toml"
ENTRY_POINTS = re.findall(r'^(lab5015-[\w-]+) = "([\w.]+):(\w+)"', PYPROJECT.read_text(), re.M)


def test_entry_points_found():
    assert len(ENTRY_POINTS) >= 20


@pytest.mark.parametrize("name,module,func", ENTRY_POINTS, ids=[e[0] for e in ENTRY_POINTS])
def test_help(name, module, func, capsys):
    main = getattr(importlib.import_module(module), func)
    with pytest.raises(SystemExit) as exc:
        main(["--help"])
    assert exc.value.code == 0
    assert "usage" in capsys.readouterr().out


def test_compat_module_imports():
    out = subprocess.run([sys.executable, "-W", "error::SyntaxWarning", "-c",
                          "import Lab5015_utils as L; print(L.SMChiller.__name__, L.sipmPower.__name__)"],
                         capture_output=True, text=True, cwd=PYPROJECT.parent)
    assert out.returncode == 0, out.stderr
    assert out.stdout.split() == ["SMChiller", "SipmPowerController"]
