"""Competition-rule guard: no hardcoded answers, no public test messages in code or prompts, no
evaluator-specific logic. Fails the build if any of these creep back in.

- runtime code, prompts and UI strings may not contain a sentence of a public test message, nor any
  5-word run of a public reference reply;
- tests and eval files may not contain a public message verbatim;
- runtime Python may not mention fixture or public-scenario names.

Needs the organizers' public.json in kit/ (not redistributed here); skipped when it is missing.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

from config import APP_DIR, KIT_DIR

ROOT = APP_DIR.parent
PUBLIC_FILE = KIT_DIR / "public.json"
if not PUBLIC_FILE.is_file():
    pytest.skip("kit/public.json (the organizers' public scenarios) is not in this repo", allow_module_level=True)
PUBLIC = json.loads(PUBLIC_FILE.read_text(encoding="utf-8"))
SKIP_DIRS = {".venv", "node_modules", "__pycache__", "tests", "eval", "static", "data"}


def words(text: str) -> list[str]:
    return re.findall(r"\w+", text.lower())


def joined(text: str) -> str:
    return " " + " ".join(words(text)) + " "


def runtime_files() -> list[Path]:
    py = [p for p in APP_DIR.rglob("*.py") if not SKIP_DIRS & set(p.relative_to(APP_DIR).parts)]
    ui = [p for p in (ROOT / "frontend" / "src").rglob("*") if p.suffix in (".ts", ".tsx")]
    return py + ui + [APP_DIR / "data" / "fixtures.json"]


MESSAGES = [t["message"] for c in PUBLIC for t in c["turns"]]
SENTENCES = sorted({" ".join(words(s)) for m in MESSAGES for s in re.split(r"[.!?]+", m) if len(words(s)) >= 3})
REF_5GRAMS = sorted({" ".join(w[i:i + 5]) for c in PUBLIC for t in c["turns"]
                     for w in [words(t["reference"])] for i in range(len(w) - 4)})


@pytest.mark.parametrize("path", runtime_files(), ids=lambda p: str(p.relative_to(ROOT)))
def test_runtime_code_has_no_public_test_text(path: Path):
    text = joined(path.read_text(encoding="utf-8", errors="ignore"))
    hits = [s for s in SENTENCES if f" {s} " in text] + [g for g in REF_5GRAMS if f" {g} " in text]
    assert not hits, f"public test wording in {path.name}: {hits[:3]}"


def test_tests_and_eval_have_no_verbatim_public_messages():
    files = list((APP_DIR / "tests").glob("*.py")) + list((APP_DIR / "eval").glob("*.yaml"))
    found = {}
    for f in files:
        if f.name == Path(__file__).name:
            continue
        text = joined(f.read_text(encoding="utf-8"))
        hits = [m for m in MESSAGES if len(words(m)) >= 3 and joined(m) in text]
        if hits:
            found[f.name] = hits
    assert not found, f"verbatim public messages: {found}"


def test_runtime_python_has_no_fixture_or_scenario_specific_logic():
    names = re.compile(r"\b(lost_once|reject_once|used94|used95|public\.json|P0\d|P10)\b")
    bad = {str(p.relative_to(APP_DIR)): names.findall(p.read_text(encoding="utf-8"))
           for p in runtime_files() if p.suffix == ".py" and names.search(p.read_text(encoding="utf-8"))}
    assert not bad, f"fixture/scenario names in runtime code: {bad}"


def test_guard_actually_detects_a_planted_message():
    """The guard is only worth something if it fires: a public sentence must be found."""
    planted = joined("x = '" + MESSAGES[0] + "'")
    assert any(f" {s} " in planted for s in SENTENCES)
