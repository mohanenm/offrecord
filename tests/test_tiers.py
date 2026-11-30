"""Optional tiers. Unit tests use fake models; real-model tests are skipped when the
models are not installed (CI has none)."""

from __future__ import annotations

import hashlib
import json

import pytest

from offrecord import adapters, models
from offrecord.errors import EnvironmentCheckError, UsageError
from offrecord.limits import Limits
from offrecord.model import Document, Turn
from offrecord.models.gliner import Entity
from offrecord.redact.config import from_mapping
from offrecord.redact.detectors import ner as ner_mod
from offrecord.redact.pipeline import detect_document


def doc(text: str) -> Document:
    return adapters.get("txt").parse(text, Limits())


# --- gating, config, manifest -------------------------------------------------------------


@pytest.mark.parametrize(
    ("sentence", "gated"),
    [("We met Zorbatek today.", True), ("It costs 40 a month.", True), ("Ask Amber.", True),
     ("yes that works for me", False), ("thanks for that", False)],
)  # fmt: skip
def test_gate(sentence, gated):
    assert ner_mod.gate(sentence) is gated


def test_models_config_validated():
    cfg = from_mapping({"models": {"tier": 1, "ner": ["gliner-small-v2.1"], "ner_threshold": 0.3}})
    assert cfg.tier == 1 and cfg.ner_models == ("gliner-small-v2.1",) and cfg.ner_threshold == 0.3
    for bad in ({"tier": 3}, {"ner_threshold": 2}, {"ner": "x"}):
        with pytest.raises(UsageError):
            from_mapping({"models": bad})


def test_default_tier_is_zero_and_ensemble_default():
    cfg = from_mapping({})
    assert cfg.tier == 0
    assert cfg.ner_models == models.TIER1_NER


def test_manifest_is_pinned():
    for spec in models.MANIFEST.values():
        assert len(spec.revision) == 40 and spec.license
        for f in spec.files:
            assert len(f.sha256) == 64 and f.size > 0


# --- setup: verification enforced ---------------------------------------------------------


@pytest.fixture
def fake_model(tmp_path, monkeypatch):
    monkeypatch.setenv("OFFRECORD_HOME", str(tmp_path / "home"))
    data = b"synthetic model bytes"
    spec = models.ModelSpec("fake", 1, "gliner", "x/y", "0" * 40, "mit", 1.0, (
        models.ModelFile(
            "model.onnx", "onnx/model.onnx", hashlib.sha256(data).hexdigest(), len(data)
        ),
    ))  # fmt: skip
    monkeypatch.setitem(models.MANIFEST, "fake", spec)
    src = tmp_path / "src" / "onnx"
    src.mkdir(parents=True)
    return tmp_path / "src", src / "model.onnx", data


def test_install_from_dir_verifies(fake_model):
    from offrecord.models.setup import install

    src_dir, f, data = fake_model
    f.write_bytes(data)
    install("fake", str(src_dir))
    assert models.installed("fake", verify=True)


def test_install_rejects_tampered_file(fake_model):
    from offrecord.models.setup import install

    src_dir, f, data = fake_model
    f.write_bytes(data[:-1] + b"X")
    with pytest.raises(EnvironmentCheckError):
        install("fake", str(src_dir))
    assert not models.installed("fake")
    assert not list((models.model_path("fake")).glob("*.part"))


# --- detectors with fake models -----------------------------------------------------------


class FakeGliner:
    max_width = 12

    def predict(self, text, labels, threshold):
        out = []
        for word, label in (("Mark Brown", "person"), ("Zorbatek", "company"), ("I", "person")):
            i = text.find(word)
            if i >= 0:
                out.append(Entity(i, i + len(word), label, 0.9))
        return out


def test_ner_detector_adds_spans_and_skips_pronouns(monkeypatch):
    monkeypatch.setattr(ner_mod, "load_model", lambda name, threads=1: FakeGliner())
    monkeypatch.setattr(ner_mod, "load_embedder", lambda threads=1: None)  # not under test
    d = doc("Orla: I spoke with Mark Brown at Zorbatek.\nOrla: ok\n")
    spans = detect_document(d, from_mapping({"models": {"tier": 1, "ner": ["gliner-small-v2.1"]}}))
    t = d.turns[0].text
    got = {
        (t[s.start : s.end], s.category)
        for s in spans
        if s.field[2] == "text" and s.field[1] == "0"
    }
    assert any("Mark Brown" in g for g, _ in got)
    assert not any(g == "I" for g, _ in got)


class FakeTokenNer:
    """A token-classification model: no ``max_width``, CoNLL labels."""

    def predict(self, text, labels=None, threshold=0.5):
        out = []
        for word, label in (("Mark Brown", "PER"), ("Olympics", "MISC")):
            i = text.find(word)
            if i >= 0:
                out.append(Entity(i, i + len(word), label, 0.9))
        return out


def test_token_ner_misc_is_ignored(monkeypatch):
    monkeypatch.setattr(ner_mod, "load_model", lambda name, threads=1: FakeTokenNer())
    monkeypatch.setattr(ner_mod, "load_embedder", lambda threads=1: None)
    d = doc("Orla: Mark Brown watched the Olympics.\nOrla: ok\n")
    spans = detect_document(d, from_mapping({"models": {"tier": 1, "ner": ["bert-base-ner"]}}))
    t = d.turns[0].text
    found = {t[s.start : s.end] for s in spans if s.detector.startswith("ner.")}
    assert "Mark Brown" in found
    assert "Olympics" not in found


class ContextGliner:
    """Finds "Zorvan" as an organization with the full label set and as a person with the
    person/place labels only, and records the text it was given."""

    max_width = 12

    def __init__(self):
        self.calls = []

    def predict(self, text, labels, threshold):
        self.calls.append(text)
        label = "organization" if "organization" in labels else "person"
        out, i = [], text.find("Zorvan")
        while i >= 0:
            out.append(Entity(i, i + 6, label, 0.9))
            i = text.find("Zorvan", i + 1)
        return out


def test_gliner_reads_the_previous_sentence_and_runs_a_person_pass(monkeypatch):
    from offrecord.model import Field, turn_field_id

    g = ContextGliner()
    monkeypatch.setattr(ner_mod, "load_model", lambda name, threads=1: g)
    monkeypatch.setattr(ner_mod, "load_embedder", lambda threads=1: None)
    det = ner_mod.NerDetector(from_mapping({"models": {"tier": 1, "ner": ["gliner-small-v2.1"]}}))
    text = "I met Zorvan today. Then Zorvan sent the figures."
    spans = list(det._field(Field(turn_field_id(0, "text"), "text", 0, text, {})))
    got = sorted((s.start, text[s.start : s.end], s.category) for s in spans)
    first, second = text.find("Zorvan"), text.rfind("Zorvan")
    # Each mention once per pass, at its own offset; the second sentence was read with the first.
    assert got == [(first, "Zorvan", "ORG"), (first, "Zorvan", "PERSON"),
                   (second, "Zorvan", "ORG"), (second, "Zorvan", "PERSON")]  # fmt: skip
    assert text in g.calls


class SaleEmbedder:
    """Seeds and sentences mentioning a sale point the same way; everything else is orthogonal."""

    @property
    def seeds(self):
        return self.embed(list(ner_mod.TOPIC_SEEDS))

    def embed(self, texts):
        np = pytest.importorskip("numpy")
        vec = {True: [1.0, 0.0, 0.0], False: [0.0, 1.0, 0.0]}
        other_seed = [0.0, 0.0, 1.0]
        return np.array(
            [
                vec[True] if "sell" in t else other_seed if t in ner_mod.TOPIC_SEEDS else vec[False]
                for t in texts
            ]
        )


def test_topic_similarity_redacts_sentences_without_keywords(monkeypatch):
    pytest.importorskip("numpy")
    monkeypatch.setattr(ner_mod, "load_model", lambda name, threads=1: FakeGliner())
    monkeypatch.setattr(ner_mod, "load_embedder", lambda threads=1: SaleEmbedder())
    d = doc("Orla: The owner wants to sell the whole business soon.\nOrla: Lunch was good today.\n")
    spans = detect_document(d, from_mapping({"models": {"tier": 1, "ner": ["gliner-small-v2.1"]}}))
    topics = {s.field[1] for s in spans if s.category == "TOPIC" and s.reason == "topic:similar"}
    assert topics == {"0"}


class FakeLlm:
    def __init__(self, payload):
        self.payload = payload

    def create_chat_completion(self, **kw):
        return {"choices": [{"message": {"content": self.payload}}]}


@pytest.mark.parametrize(
    ("payload", "expect"),
    [
        (json.dumps({"spans": [{"line": 1, "text": "the only pharmacy chain we serve in Alaska",
                                "kind": "organization"}]}), "flag"),
        (json.dumps({"spans": [{"line": 1, "text": "the only pharmacy chain we serve in Alaska",
                                "kind": "person"}]}), "redact"),
        # A paraphrase cannot be located in the line, so it is dropped.
        (json.dumps({"spans": [{"line": 1, "text": "a pharmacy we serve up north",
                                "kind": "organization"}]}), None),
        ("not json at all", None),  # malformed: nothing added, no crash
        (json.dumps({"spans": [{"line": 9, "text": "Alaska", "kind": "person"}]}), None),
    ],
)  # fmt: skip
def test_llm_detector_only_adds_located_spans(monkeypatch, payload, expect):
    from offrecord.redact.detectors import llm as llm_mod
    from offrecord.redact.detectors import people as people_mod

    monkeypatch.setattr(llm_mod, "load_llm", lambda name, threads: FakeLlm(payload))
    monkeypatch.setattr(people_mod, "INDIRECT_RES", [])  # only what the LLM adds
    monkeypatch.setattr(llm_mod, "INDIRECT_RES", [])
    d = doc("Orla: We are the only pharmacy chain we serve in Alaska.\nOrla: ok\n")
    spans = detect_document(
        d, from_mapping({"models": {"tier": 2, "ner": [], "llm": "qwen3-1.7b-q4"}})
    )
    assert {s.action for s in spans if s.category == "INDIRECT"} == ({expect} if expect else set())


def test_tier_requires_installed_models(tmp_path, monkeypatch):
    from offrecord.cli import resolve_tier

    monkeypatch.setenv("OFFRECORD_HOME", str(tmp_path / "empty"))
    cfg = from_mapping({})
    assert resolve_tier("auto", cfg) == 0
    with pytest.raises(EnvironmentCheckError):
        resolve_tier("1", cfg)


# --- aggressive compression ----------------------------------------------------------------


class FakeEmbedder:
    def embed(self, texts):
        import numpy as np

        vecs = []
        for t in texts:
            v = np.zeros(8)
            for w in t.lower().split():
                v[hash(w) % 8] += 1
            vecs.append(v / (np.linalg.norm(v) or 1))
        return np.array(vecs)


def test_aggressive_needs_embeddings_and_keeps_content():
    pytest.importorskip("numpy")
    from offrecord.compress import compress

    turns = [Turn(i, "A" if i % 2 else "B", t) for i, t in enumerate([
        "We need the forecast for <C1> by Friday.", "the weather was lovely and sunny all day long",
        "No, we will not sign that.", "my cat did something very silly this morning again",
        "The total is 42 units.", "anyway the coffee machine on floor three is broken again",
        "Send it to <EMAIL1> please.", "random chatter about the football game last night",
    ])]  # fmt: skip
    d = Document("txt", tuple(turns))
    with pytest.raises(ValueError):
        compress(d, "aggressive")
    out, st = compress(d, "aggressive", FakeEmbedder())
    body = " ".join(t.text for t in out.turns)
    for must in ("<C1>", "<EMAIL1>", "not sign", "42"):
        assert must in body
    assert st.turns_after < len(turns)


# --- real models (skipped unless installed) -------------------------------------------------


needs_gliner = pytest.mark.skipif(
    not models.installed("gliner-small-v2.1"), reason="model not installed"
)


@needs_gliner
def test_real_gliner_finds_common_word_names_lowercase():
    pytest.importorskip("onnxruntime")
    from offrecord.models.gliner import Gliner

    g = Gliner(models.model_path("gliner-small-v2.1"))
    ents = g.predict("i met mark brown from zandrelcorp yesterday", ["person", "company"], 0.25)
    assert any(e.label == "person" for e in ents)


@pytest.mark.parametrize(
    ("mode", "expect"), [("off", set()), ("flag", {"flag"}), ("redact", {"redact"})]
)
def test_topic_similarity_follows_topic_settings(monkeypatch, mode, expect):
    pytest.importorskip("numpy")
    monkeypatch.setattr(ner_mod, "load_model", lambda name, threads=1: FakeGliner())
    monkeypatch.setattr(ner_mod, "load_embedder", lambda threads=1: SaleEmbedder())
    d = doc("Orla: The owner wants to sell the whole business soon.\nOrla: ok\n")
    cfg = {"models": {"tier": 1, "ner": ["gliner-small-v2.1"]}, "topics": {"mode": mode},
           "protect": "confidential"}  # fmt: skip
    spans = detect_document(d, from_mapping(cfg))
    assert {s.action for s in spans if s.reason == "topic:similar"} == expect


@pytest.mark.parametrize(
    ("sentence", "asked"),
    [
        ("Talk to the night nurse about it.", True),
        ("We're their sole stockist up north.", True),
        ("That works for me, thanks.", False),
        ("My husband picked it up.", False),  # the rules already cover it
    ],
)
def test_llm_only_sees_candidate_sentences(sentence, asked):
    from offrecord.redact.detectors.llm import candidate

    assert candidate(sentence) is asked
