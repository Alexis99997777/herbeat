"""RAG and citation check. No database, network or API key needed."""
import subprocess
import sys

import pytest

from app.rag import citations, corpus, report
from app.rag.patient import Patient, Pregnancy
from app.rag.retrieve import BM25, expand

PASSAGE = {"id": "s:1", "source_id": "s", "source": "S 2024", "version": "v1", "section": "Table 1", "url": "https://example.org", "kind": "p",
           "text": "Women with gestational diabetes should be screened at 4 to 12 weeks postpartum with a 2-hour 75-g oral glucose tolerance test."}
GDM = Patient(age=30, weeks_postpartum=8, pregnancies=[Pregnancy(gdm=True)], sbp=118, dbp=74)
GOOD = {"code": "ACT_OGTT", "statement": "She is 8 weeks postpartum; a 75-g test is due by 12 weeks.", "chunk_id": "s:1",
        "quote": "screened at 4 to 12 weeks postpartum with a 2-hour"}


def reason(**change):
    return citations.check(GOOD | change, {"s:1": PASSAGE}, GDM.summary())


def test_a_supported_finding_passes():
    assert reason() is None
    assert reason(quote="SCREENED at 4 to 12  weeks postpartum with a 2‑hour.") is None   # case, spacing and dash type are not errors


@pytest.mark.parametrize("change, expected", [
    ({"chunk_id": ""}, "no source cited"),
    ({"chunk_id": "s:2"}, "not among the passages"),
    ({"quote": ""}, "no usable quote"),
    ({"quote": "glucose tolerance"}, "no usable quote"),
    ({"quote": "screened at 4 to 14 weeks postpartum with a 2-hour"}, "not in the cited passage"),
    ({"statement": "She has a 60% chance of diabetes."}, "numbers not found in the source or the record: 60"),
    ({"statement": "She has a twelve-fold risk and a 7-fold risk."}, "record: 7"),
])
def test_an_unsupported_finding_is_withheld(change, expected):
    assert expected in reason(**change)


def test_report_status_says_when_nothing_is_supported():
    def run(findings, passages=(PASSAGE,)):
        return citations.enforce({"findings": findings}, GDM, list(passages))
    assert run([GOOD])["status"] == "ok" and run([GOOD])["findings"][0]["citation"]["version"] == "v1"
    bad = GOOD | {"chunk_id": "made-up"}
    assert run([GOOD, bad])["status"] == "partial" and len(run([GOOD, bad])["withheld"]) == 1
    assert run([bad])["status"] == "refused" and run([bad])["findings"] == []
    assert run([], [])["status"] == "refused"
    assert run([])["status"] == "no findings"


def test_write_checks_whatever_the_model_returns():
    class OnePassage:
        def search(self, *_):
            return [PASSAGE]
    out = report.write(GDM, OnePassage(), model=lambda p, c: {"findings": [GOOD, GOOD | {"quote": "invented words that are not there"}], "missing_information": ["HbA1c"]})
    assert [f["code"] for f in out["findings"]] == ["ACT_OGTT"] and out["withheld"][0]["reason"] == "the quote is not in the cited passage"
    with pytest.raises(ValueError):    # a code outside the catalog
        report.write(GDM, OnePassage(), model=lambda p, c: {"findings": [GOOD | {"code": "MADE_UP"}], "missing_information": []})


def test_summary_says_what_is_missing():
    s = GDM.summary()
    assert "Glucose test after delivery: none on file" in s and "Depression screen in this pregnancy or since delivery: none on file" in s
    assert "Blood pressure: not recorded" in Patient(age=30).summary()


def doc(blocks):
    return {"id": "d", "short": "D", "title": "Doc", "version": "1", "url": "u", "blocks": blocks}


def test_chunks_keep_source_section_and_whole_sentences():
    long = " ".join(f"Sentence number {i} says something about blood pressure." for i in range(60))
    chunks = corpus.chunk(doc([{"section": ["A", "B"], "kind": "p", "text": long}, {"section": ["C"], "kind": "p", "text": "Another section, not merged."}]))
    assert all(len(c["text"].split()) <= corpus.MAX_WORDS and c["text"].endswith(".") for c in chunks)
    assert chunks[0]["section"] == "A > B" and chunks[-1]["section"] == "C"
    assert chunks[0]["text"].split(". ")[-1].rstrip(".") in chunks[1]["text"]      # one sentence of overlap
    assert chunks == corpus.chunk(doc([{"section": ["A", "B"], "kind": "p", "text": long}, {"section": ["C"], "kind": "p", "text": "Another section, not merged."}]))


def test_tables_and_reference_numbers():
    rows = corpus.table_blocks("Table 1", ["APO", "Counseling", "Lactation"], [["HDP", "word " * 50, "Avoid ARBs " * 10]])
    assert [r["text"].split(":")[0] for r in rows] == ["HDP — Counseling", "HDP — Lactation"]
    us_mec = corpus.condition_blocks(["CHC"], [["Smoking", "", ""], ["a. Age <35 years", "2", ""], ["b. Age ≥35 years", "3", ""]])
    assert us_mec[0]["text"] == "Smoking — a. Age <35 years: category 2; b. Age ≥35 years: category 3"
    R = corpus.REF
    assert corpus.clean(f"BP.{R},{R}–{R} A 2- to 4-fold, larger ({R}) risk") == "BP. A 2- to 4-fold, larger risk"


def test_query_expansion_and_bm25():
    assert "angiotensin receptor blocker" in expand("on losartan")
    b = BM25(["statin and breastfeeding", "blood pressure at home", "aspirin after 12 weeks"])
    assert b.scores("blood pressure").argmax() == 1 and b.scores("aspirin 12 weeks").argmax() == 2


def test_adding_a_document_needs_a_stated_permission(tmp_path, monkeypatch):
    monkeypatch.setattr(corpus, "DATA", tmp_path / "g")
    f = tmp_path / "x.md"
    f.write_text("# Screening\n\nTest yearly in people with prediabetes.\n", encoding="utf-8")
    with pytest.raises(ValueError):
        corpus.add_local("ada-2027-soc", f, " ", version="2027", url="u")
    d = corpus.add_local("ada-2027-soc", f, "ADA, by e-mail, 2027-01-05", version="2027", url="u")
    assert d["permission"].startswith("ADA") and corpus.chunk(d)[0]["section"] == "Screening"


def test_the_app_never_imports_the_answers():
    code = "import sys, app.rag.report, app.rag.retrieve; print([m for m in sys.modules if m.startswith('evals')])"
    assert subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=True).stdout.strip() == "[]"
