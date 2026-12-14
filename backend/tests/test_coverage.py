"""Tests for the evidence coverage measure.

The point of these tests is not that numbers exist. It is that the numbers describe the
retrieval and never drift into a claim about correctness.
"""

from app.coverage import coverage_report

CITATIONS = [
    {"id": "GH-344", "title": "Invoice line items", "score": 0.91,
     "snippet": "Invoice PDFs show a single usage total."},
    {"id": "SUP-1055", "title": "Invoice totals disagree", "score": 0.72,
     "snippet": "The usage page disagrees with the invoice total for three accounts."},
    {"id": "INT-03", "title": "Interview with Kestrel", "score": 0.55,
     "snippet": "Finance asks for per-metric lines on the invoice."},
]


def test_it_counts_what_came_back_and_what_the_answer_used():
    answer = "The invoice and the usage page disagree [GH-344]. Finance wants line items [INT-03]."
    report = coverage_report("Where do billing and usage numbers disagree?", CITATIONS, answer, 21)
    assert report["retrieved"] == 3
    assert report["cited"] == 2
    assert report["uncited_ids"] == ["SUP-1055"]
    assert report["citation_rate"] == round(2 / 3, 3)
    assert report["corpus_documents"] == 21


def test_it_measures_the_question_terms_present_in_the_passages():
    report = coverage_report("Where do billing and usage numbers disagree?", CITATIONS, None, 21)
    assert report["question_terms"] == ["billing", "usage", "numbers", "disagree"]
    # "billing" is in the question and not in these passages, so it is a term the retrieval
    # did not cover. That distinction is the whole point of the measure.
    assert "billing" in report["question_terms"]
    assert "billing" not in report["matched_terms"]
    assert {"usage", "disagree"} <= set(report["matched_terms"])
    assert report["term_rate"] == round(len(report["matched_terms"]) / len(report["question_terms"]), 3)


def test_a_no_evidence_answer_says_none_rather_than_zero_confidence():
    report = coverage_report("something nothing matches", [], None, 21)
    assert report["retrieved"] == 0
    assert report["band"] == "none"
    assert report["top_score"] == 0.0


def test_the_band_is_coarse_and_conservative():
    strong = coverage_report("invoice usage disagree", CITATIONS, "[GH-344] [SUP-1055] [INT-03]", 21)
    assert strong["band"] == "broad"
    weak = coverage_report("unrelated vocabulary entirely", CITATIONS, None, 21)
    assert weak["band"] in {"thin", "partial"}


def test_the_payload_never_presents_itself_as_correctness():
    report = coverage_report("invoice usage disagree", CITATIONS, "[GH-344]", 21)
    assert "not a correctness score" in report["statement"]
    assert "cannot tell you the answer is right" in report["statement"]
    keys = {item["key"] for item in report["measures"]}
    assert keys == {"passages", "cited", "question_terms", "top_score"}
    assert not any("confidence" in key for key in keys)


def test_it_handles_an_answer_that_cites_nothing():
    report = coverage_report("invoice usage disagree", CITATIONS, "No ids here at all.", 21)
    assert report["cited"] == 0
    assert report["citation_rate"] == 0.0
    assert len(report["uncited_ids"]) == 3


def test_without_an_answer_it_does_not_pretend_to_measure_citation_behaviour():
    report = coverage_report("invoice usage disagree", CITATIONS, None, 21)
    assert report["answer_available"] is False
    assert report["cited"] is None
    assert report["citation_rate"] is None
    assert report["uncited_ids"] == []
    assert report["band"] in {"partial", "thin"}
    cited_measure = next(item for item in report["measures"] if item["key"] == "cited")
    assert cited_measure["value"] == "not measured: no answer"
