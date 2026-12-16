"""Offline checks for the Desktop input and export boundaries."""
import json
from zipfile import ZipFile

import pytest
from pypdf import PdfWriter

from desktop import runner
from mda import desktop_inputs, discovery, rules, steps


def test_rule_selection_is_per_run(tmp_path, monkeypatch):
    source = tmp_path / "policy.md"
    source.write_text("# heading\n- A1: First\n* A2: Second\n", encoding="utf-8")
    desktop_inputs.import_document(tmp_path, source)
    paths = rules.stored(tmp_path / "rules")
    first, second = desktop_inputs.preview(tmp_path)
    assert first["reference"].endswith("Line 2")
    assert second["reference"].endswith("Line 3")
    monkeypatch.setenv("MDA_DESKTOP_RULES", json.dumps([first["key"]]))
    assert [r["id"] for r in discovery.load_rules(paths, None)["rules"]] == ["A1"]
    monkeypatch.setenv("MDA_DESKTOP_RULES", "[]")
    assert not discovery.load_rules(paths, None)["rules"]
    monkeypatch.delenv("MDA_DESKTOP_RULES")
    assert len(discovery.load_rules(paths, None)["rules"]) == 2


def test_word_and_scanned_pdf(tmp_path):
    word = tmp_path / "policy.docx"
    with ZipFile(word, "w") as doc:
        doc.writestr("word/document.xml", '<document><p/><p><t>R1: Only </t><t>once.</t></p></document>')
    desktop_inputs.import_document(tmp_path, word)
    row, = desktop_inputs.preview(tmp_path)
    assert row["text"] == "Only once." and row["reference"].endswith("Paragraph 2")
    pdf = tmp_path / "blank.pdf"
    writer = PdfWriter()
    writer.add_blank_page(width=300, height=400)
    writer.write(str(pdf))
    with pytest.raises(ValueError, match="scanned PDF"):
        desktop_inputs.import_document(tmp_path, pdf)
    assert desktop_inputs.preview(tmp_path) == [row]


def test_session_key_is_provider_specific(tmp_path, monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "inherited")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "inherited")
    env = runner.child_env(tmp_path, {}, "anthropic", "fixture")
    assert "OPENAI_API_KEY" not in env and env["ANTHROPIC_API_KEY"] == "fixture"
    replay = runner.child_env(tmp_path, {})
    assert not {"OPENAI_API_KEY", "ANTHROPIC_API_KEY"}.intersection(replay)


def test_local_test_data_round_trip(tmp_path):
    path = tmp_path / "data.txt"
    path.write_text("test_user=sample-user\n", encoding="utf-8")
    data = steps.load_data(path)
    value = discovery._fill("{test_user}", data)
    assert value == "sample-user"
    assert steps.redact(value, data) == "{test_user}"
