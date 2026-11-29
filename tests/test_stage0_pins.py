"""Stage 0: build inputs that must not drift apart (python-for-android commit, Kivy version)."""
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SPEC = (ROOT / "app" / "buildozer.spec").read_text()


def _spec_value(key):
    m = re.search(rf"^{re.escape(key)}\s*=\s*(\S+)\s*$", SPEC, re.M)
    return m.group(1) if m else None


def test_spec_p4a_commit_equals_the_ci_pin():
    commit = _spec_value("p4a.commit")
    assert commit and re.fullmatch(r"[0-9a-f]{40}", commit), "p4a.commit must be a full commit SHA"
    for name in ("build-apk.yml", "release.yml"):
        text = (ROOT / ".github" / "workflows" / name).read_text()
        refs = set(re.findall(r"P4A_FORK_REF:\s*([0-9a-f]{40})\b", text))
        assert refs == {commit}, f"{name}: P4A_FORK_REF {refs} != buildozer.spec p4a.commit {commit}"


def test_kivy_is_pinned_and_matches_the_desktop_pin():
    reqs = [r.strip() for r in re.search(r"^requirements\s*=\s*(.*?)^presplash", SPEC, re.M | re.S).group(1)
            .replace("\n", "").split(",") if r.strip()]
    kivy = [r for r in reqs if r.lower().startswith("kivy") and "kivymd" not in r.lower()]
    assert kivy == ["kivy==2.3.1"], kivy
    desktop = (ROOT / "app" / "requirements.txt").read_text()
    assert re.search(r"^kivy\[base\]==2\.3\.1\b", desktop, re.M)
