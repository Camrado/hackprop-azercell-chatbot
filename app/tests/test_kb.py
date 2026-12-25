import json
import shutil
from pathlib import Path

import pytest
from langchain_core.embeddings import DeterministicFakeEmbedding

from config import KIT_DIR, settings
from kb import index as kbi
from kb.embeddings import EmbeddingsUnavailable
from kb.loader import EXPECTED_COUNTS, kb_sha256, load_documents
from kb.render import kb_context, render_full_kb, render_sections, section_payload
from kb.validate import GRADED_CODES, VALID_CODES, validate_codes

FAKE_MODEL = "test-fake-embeddings"


def fake_embeddings():
    return DeterministicFakeEmbedding(size=32)


# --- loader / codes -------------------------------------------------------------------------
def test_counts_and_unique_ids():
    docs = load_documents()
    by_scope = {s: sum(d.metadata["scope"] == s for d in docs) for s in EXPECTED_COUNTS}
    assert by_scope == {"core": 95, "policy": 8, "optional": 58}
    ids = [d.metadata["source_id"] for d in docs]
    assert len(ids) == len(set(ids)) == 161
    assert len(VALID_CODES) == 161 and len(GRADED_CODES) == 103
    assert GRADED_CODES < VALID_CODES


def test_document_shape():
    d = next(d for d in load_documents() if d.metadata["source_id"] == "NET-01")
    assert d.page_content == f"{d.metadata['title']}. {d.metadata['text']}"
    assert set(d.metadata) == {"source_id", "scope", "topic", "title", "page", "text"}
    assert "9 AZN" in d.metadata["text"] or "9" in d.metadata["text"]


@pytest.mark.skipif(not (KIT_DIR / "public.json").is_file(), reason="kit/public.json is not in this repo")
def test_public_codes_exist():
    cases = json.loads((KIT_DIR / "public.json").read_text(encoding="utf-8"))
    seen = set()
    for case in cases:
        for turn in case["turns"]:
            for group in turn.get("sources", []):
                seen.update(group)
            seen.update(turn.get("allow", []))
    assert seen, "no codes found in public.json"
    assert seen <= VALID_CODES, sorted(seen - VALID_CODES)


def test_kb_codes_shim_matches():
    from kb_codes import valid_codes
    assert valid_codes() == VALID_CODES


# --- validation -----------------------------------------------------------------------------
def test_validate_codes_filters_dedupes_and_caps():
    raw = ["NET-01", "net-01", "XYZ-99", 5, " DM-03 ", "NET-01", "HP-05", "HP-06", "GEN-01",
           "NET-24", "NET-25"]
    assert validate_codes(raw) == ["NET-01", "DM-03", "HP-05", "HP-06", "GEN-01", "NET-24"]
    assert validate_codes(None) == []


def test_validate_codes_allowed_drops_unseen():
    assert validate_codes(["NET-01", "DM-03", "ROAM-06"], allowed=["NET-01", "ROAM-06"]) == ["NET-01", "ROAM-06"]
    assert validate_codes(["NET-01"], allowed=[]) == []


# --- render ---------------------------------------------------------------------------------
def test_render_sections_format_and_order():
    docs = load_documents()
    by = {d.metadata["source_id"]: d for d in docs}
    out = render_sections([by["NET-02"], by["NET-01"], by["NET-02"]])
    lines = out.splitlines()
    assert len(lines) == 2
    assert lines[0].startswith("[NET-02] 6 GB əlavə internet — ")
    assert lines[1].startswith("[NET-01] 3 GB əlavə internet — ")


def test_render_full_kb_stable_and_graded_only():
    a, b = render_full_kb(), render_full_kb()
    assert a == b
    codes = [ln.split("]")[0][1:] for ln in a.splitlines()]
    assert len(codes) == 103 and set(codes) == GRADED_CODES
    assert codes[0] == "GEN-01"


def test_section_payload():
    p = section_payload("ROAM-06")
    assert p["code"] == "ROAM-06" and p["title"] and p["text"] and "page" in p
    assert section_payload("NOPE-1") is None


# --- normaliser -----------------------------------------------------------------------------
def test_tokenize_azerbaijani():
    assert kbi.normalize("Şəbəkə GÜNLÜK İnternet") == "sebeke gunluk internet"
    assert kbi.tokenize("Həftəlik paketlərinizi") == ["heftel", "paketl"]
    assert kbi.tokenize("bu və ki") == []


def test_rrf():
    s = kbi.rrf([["A", "B"], ["B", "C"]])
    assert s["B"] > s["A"] > s["C"]
    assert s["A"] == pytest.approx(1 / 61)


# --- index build / load / rebuild -----------------------------------------------------------
@pytest.fixture
def kb_copy(tmp_path):
    d = tmp_path / "kb"
    shutil.copytree(settings.KB_DIR, d)
    return d


def test_build_then_load_then_rebuild_on_kb_change(tmp_path, kb_copy):
    idx_dir = tmp_path / "index"
    emb = fake_embeddings()
    a = kbi.load_or_build(idx_dir, kb_copy, emb, FAKE_MODEL)
    assert a.info["source"] == "built" and a.vector_enabled
    m = json.loads((idx_dir / "manifest.json").read_text())
    assert m["kb_sha256"] == kb_sha256(kb_copy) and m["embed_model"] == FAKE_MODEL and m["count"] == 161
    assert {"faiss/index.faiss", "faiss/index.pkl", "bm25.pkl"} <= set(m["files"])

    b = kbi.load_or_build(idx_dir, kb_copy, emb, FAKE_MODEL)
    assert b.info["source"] == "loaded"
    assert [d.metadata["source_id"] for d in b.retrieve("3 GB paket", pinned=False)] == \
           [d.metadata["source_id"] for d in a.retrieve("3 GB paket", pinned=False)]

    # KB text changes -> hash changes -> rebuild
    core = kb_copy / "core.jsonl"
    core.write_text(core.read_text(encoding="utf-8").replace("9 AZN", "9 AZN ", 1), encoding="utf-8")
    assert not kbi.manifest_matches(idx_dir, kb_copy, FAKE_MODEL)
    c = kbi.load_or_build(idx_dir, kb_copy, emb, FAKE_MODEL)
    assert c.info["source"] == "built"
    assert json.loads((idx_dir / "manifest.json").read_text())["kb_sha256"] == kb_sha256(kb_copy)


def test_rebuild_on_model_change_or_tampered_file(tmp_path, kb_copy):
    idx_dir = tmp_path / "index"
    emb = fake_embeddings()
    kbi.load_or_build(idx_dir, kb_copy, emb, FAKE_MODEL)
    assert kbi.manifest_matches(idx_dir, kb_copy, FAKE_MODEL)
    assert not kbi.manifest_matches(idx_dir, kb_copy, "other-model")
    with open(idx_dir / "bm25.pkl", "ab") as f:
        f.write(b"x")
    assert not kbi.manifest_matches(idx_dir, kb_copy, FAKE_MODEL)
    assert kbi.load_or_build(idx_dir, kb_copy, emb, FAKE_MODEL).info["source"] == "built"


def test_bm25_only_fallback_when_embeddings_unavailable(tmp_path, kb_copy, monkeypatch):
    def boom(*a, **k):
        raise EmbeddingsUnavailable("no model")
    monkeypatch.setattr(kbi, "cached_embeddings", boom)
    idx = kbi.load_or_build(tmp_path / "index", kb_copy, None, FAKE_MODEL)
    assert not idx.vector_enabled and idx.info["source"] == "bm25-only"
    codes = [d.metadata["source_id"] for d in idx.retrieve("Gürcüstanda 1 MB neçəyədir", pinned=False)]
    assert "ROAM-06" in codes


# --- retrieve() contract --------------------------------------------------------------------
@pytest.fixture
def fake_index(tmp_path, kb_copy):
    idx = kbi.load_or_build(tmp_path / "index", kb_copy, fake_embeddings(), FAKE_MODEL)
    kbi.set_index(idx)
    yield idx
    kbi.set_index(None)


def test_retrieve_adds_pinned_and_tariff(fake_index):
    docs = kbi.retrieve("Gürcüstanda 1 MB neçəyədir", k=8, tariff_code="DM-05")
    codes = [d.metadata["source_id"] for d in docs]
    assert len(codes) == len(set(codes))
    assert set(kbi.PINNED_CODES) <= set(codes)
    assert "DM-05" in codes and "ROAM-06" in codes
    assert len(codes) <= 8 + len(kbi.PINNED_CODES) + 1
    # retrieved part comes first, pinned after
    assert codes.index("ROAM-06") < codes.index("HP-01") or "HP-01" in codes[:8]


def test_retrieve_scopes_and_optional_rule(fake_index):
    codes = [d.metadata["source_id"] for d in kbi.retrieve("eSIM QR kod", scopes=("core", "policy"),
                                                           pinned=False)]
    assert all(fake_index.by_code[c].metadata["scope"] != "optional" for c in codes)
    ranked = fake_index.ranked("Kinon Plus abunəliyini dayandırmaq")
    picked = [d.metadata["source_id"] for d in fake_index.retrieve("Kinon Plus abunəliyini dayandırmaq",
                                                                    pinned=False)]
    for c in picked:
        if fake_index.by_code[c].metadata["scope"] == "optional":
            assert ranked.index(c) < kbi.OPTIONAL_MAX_RANK


def test_history_hint_helps_follow_up(fake_index):
    plain = fake_index.ranked("bəs neçə gün?", method="bm25")
    hinted = fake_index.ranked("bəs neçə gün?", history_hint="həftəlik 2 GB paket", method="bm25")
    assert "NET-09" in hinted[:8]
    assert "NET-09" not in plain[:3]


def test_kb_context_modes(fake_index):
    h = kb_context("Gürcüstanda 1 MB neçəyədir", mode="hybrid")
    assert h.mode == "hybrid" and "ROAM-06" in h.codes and h.codes == h.retrieved
    assert "[ROAM-06]" in h.text
    f = kb_context("Gürcüstanda 1 MB neçəyədir", mode="full")
    assert f.mode == "full" and f.text.startswith(render_full_kb())
    assert set(f.codes) >= GRADED_CODES
    assert all(fake_index.by_code[c].metadata["scope"] == "optional" for c in set(f.codes) - GRADED_CODES)
    assert kb_context("salam", mode="weird").mode == "hybrid"
    # citations are validated against what the prompt contained
    assert validate_codes(["ROAM-06", "ESIM-01"], allowed=h.codes) == ["ROAM-06"]


def test_weighted_rrf_and_bm25_floor(fake_index):
    assert kbi.rrf([["A"], ["B"]], weights=[0.5, 1.0])["B"] == pytest.approx(2 * kbi.rrf([["A"], ["B"]], weights=[0.5, 1.0])["A"])
    assert kbi.rrf([["A"], ["B"]], weights=[0.0, 1.0]) == {"B": pytest.approx(1 / 61)}
    q = "bir saatlıq limitsiz internetdə sürət məhdudiyyəti var?"
    bm25_top = fake_index.bm25_ranking(q)[:4]
    hybrid = [d.metadata["source_id"] for d in fake_index.retrieve(q, pinned=False, vector_weight=1.0, bm25_floor=4)]
    assert hybrid[:4] == bm25_top
    # weight 0 = pure BM25 order
    assert fake_index.ranked(q, vector_weight=0.0, bm25_floor=0)[:8] == fake_index.bm25_ranking(q)[:8]
