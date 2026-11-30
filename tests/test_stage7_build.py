"""Stage 7: leaner build inputs. Packages that nothing imports stay out of the APK; packages that look unused but are needed stay in."""
import os
import re
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
APP = ROOT / "app"
SPEC = (APP / "buildozer.spec").read_text(encoding="utf-8")


def _requirements():
    block = re.search(r"^requirements\s*=\s*(.*?)^(?:#|presplash)", SPEC, re.M | re.S).group(1)
    names = []
    for item in block.replace("\n", "").split(","):
        item = item.strip()
        if not item or item.startswith("#"):
            continue
        names.append(re.split(r"[=<>]", item)[0].strip().lower())
    return names


def test_unused_packages_are_not_shipped():
    reqs = _requirements()
    for name in ("docutils", "pygments", "plyer", "exceptiongroup"):
        assert name not in reqs, name


def test_packages_that_look_unused_but_are_needed_stay():
    reqs = _requirements()
    for name in ("filetype", "pycairo", "pillow", "materialshapes", "materialyoucolor", "asynckivy", "asyncgui", "requests",
                 "kivy", "pyjnius", "android"):
        assert name in reqs, name


def test_app_code_never_imports_the_removed_packages():
    pattern = re.compile(r"^\s*(?:import|from)\s+(docutils|pygments|plyer|exceptiongroup)\b", re.M)
    offenders = []
    for path in list(APP.rglob("*.py")) + list((ROOT / "tools").glob("*.py")):
        if "p4a_local" in str(path):
            continue
        for m in pattern.finditer(path.read_text(encoding="utf-8")):
            offenders.append(f"{path.relative_to(ROOT)}: {m.group(0).strip()}")
    assert not offenders, offenders
    # and no Kivy widget that needs them is used (RstDocument -> docutils, CodeInput -> pygments)
    for path in APP.rglob("*.py"):
        text = path.read_text(encoding="utf-8")
        assert "RstDocument" not in text and "CodeInput" not in text, path.name


def test_the_python_version_makes_exceptiongroup_unnecessary():
    # asyncgui only needs the backport below Python 3.11; this guards the assumption behind dropping it
    assert re.search(r"^p4a\.branch\s*=\s*develop", SPEC, re.M)
    assert "exceptiongroup" in SPEC and "Python < 3.11" in SPEC             # the reason is written down next to the list


def test_the_icon_is_a_valid_png_of_unchanged_size():
    PIL = pytest.importorskip("PIL.Image")
    img = PIL.open(APP / "data" / "images" / "favicont512.png")
    assert img.size == (1254, 1254) and img.mode == "RGB"
    assert (APP / "data" / "images" / "favicont512.png").stat().st_size < 1_300_000      # was 1,546,314 before the lossless pass


def test_backend_runs_with_the_removed_packages_unimportable(tmp_path):
    """Import every service module and the API app in a clean process where those four packages cannot be imported."""
    blocker = tmp_path / "sitecustomize.py"
    blocker.write_text(
        "import sys\nBLOCKED={'docutils','pygments','plyer','exceptiongroup'}\n"
        "class B:\n    def find_spec(self, name, path=None, target=None):\n"
        "        if name.split('.')[0] in BLOCKED:\n            raise ImportError('BLOCKED ' + name)\n"
        "sys.meta_path.insert(0, B())\n", encoding="utf-8")
    code = (
        "import importlib, pkgutil, sys, os\n"
        "os.environ['OPENSMS_ALLOW_SIMULATION']='1'\n"
        "sys.path.insert(0, '.')\n"
        "hits=[]\n"
        "for m in pkgutil.iter_modules(['services']):\n"
        "    try: importlib.import_module('services.'+m.name)\n"
        "    except ImportError as e:\n"
        "        if 'BLOCKED' in str(e): hits.append((m.name, str(e)))\n"
        "    except Exception: pass\n"
        "import services.postApi\n"
        "bad=sorted(x for x in sys.modules if x.split('.')[0] in {'docutils','pygments','plyer','exceptiongroup'})\n"
        "print('HITS', hits, bad)\n"
        "sys.exit(1 if hits or bad else 0)\n")
    env = dict(os.environ, PYTHONPATH=str(tmp_path), HOME=str(tmp_path), KIVY_NO_CONSOLELOG="1")
    if os.name != "nt":
        env["PATH"] = "/usr/bin:/bin"
    r = subprocess.run([sys.executable, "-c", code], cwd=APP, env=env, capture_output=True, text=True, timeout=180)
    assert r.returncode == 0, (r.stdout + r.stderr)[-1500:]


def test_build_only_images_are_not_bundled_as_app_assets():
    assert re.search(r"^source\.exclude_patterns\s*=\s*data/images/\*", SPEC, re.M)
    # ...and nothing loads them at runtime (they are read from icon.filename / presplash.filename by the build)
    for path in APP.rglob("*.py"):
        if "p4a_local" in str(path):
            continue
        text = path.read_text(encoding="utf-8")
        assert "data/images" not in text and "favicont512" not in text and "icon_fg" not in text, path.name
    for path in list(APP.glob("*.kv")) + list((APP / "screens").glob("*.py")):
        assert ".png" not in path.read_text(encoding="utf-8"), path.name
    for key in ("icon.filename", "presplash.filename", "icon.adaptive_foreground.filename", "icon.adaptive_background.filename"):
        assert re.search(rf"^{re.escape(key)}\s*=\s*%\(source\.dir\)s/data/images/", SPEC, re.M), key


def test_navigation_layout_patch_runs_on_android():
    """MDNavigationBar sits inside MDNavigationLayout in main_layout.kv, so the add_widget patch must run on Android too."""
    src = (APP / "main.py").read_text(encoding="utf-8")
    m = re.search(r"^(\s*)_orig_nav_add\s*=", src, re.M)
    assert m is not None, "_orig_nav_add patch missing from app/main.py"
    assert len(m.group(1)) <= 4, f"_orig_nav_add must not be gated behind else/platform!=android (indent={len(m.group(1))})"
