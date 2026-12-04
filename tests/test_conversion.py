"""markitdown conversion keeps the headings and facts retrieval depends on."""
from pathlib import Path

import pytest

from app.ingestion.md_chunker import chunk_markdown
from app.ingestion.to_markdown import to_markdown

SAMPLES = Path("samples")

# file -> strings that must survive conversion (a heading and a fact or two)
EXPECTED = {
    "handbook.docx": ["# Acme Bank Employee Handbook", "## Password Policy",
                      "12 characters"],
    "corpus/expense_policy.docx": ["## Approval Limits", "201 to 2,000 dollars",
                                   "Department head"],
    "corpus/hr_leave_and_benefits.docx": ["## Annual Leave", "20 days"],
    "corpus/it_security_policy.docx": ["## Passwords and Authentication",
                                       "12 characters"],
    "corpus/fee_schedule.xlsx": ["## Account fees", "Premium Saver", "Unlimited"],
    "corpus/onboarding_guide.pdf": ["Day One", "Report to reception at 9am"],
    "corpus/customer_faq.md": ["### How do I open a savings account?",
                               "100 dollars"],
    "distractors/facilities_guide.docx": ["## Access Badges", "15 dollars"],
    "distractors/insurance_faq.md": ["### How do I make a claim?",
                                     "10 working days"],
    "distractors/procurement_policy.docx": ["## Purchase Order Approval Limits",
                                            "Team lead"],
}


@pytest.mark.parametrize("name", EXPECTED)
def test_conversion_keeps_headings_and_facts(name):
    markdown = to_markdown(SAMPLES / name)
    for needle in EXPECTED[name]:
        assert needle in markdown, f"{needle!r} missing from {name}"


@pytest.mark.parametrize("name", ["corpus/expense_policy.docx",
                                  "corpus/fee_schedule.xlsx"])
def test_tables_become_markdown_tables_with_all_rows(name):
    lines = to_markdown(SAMPLES / name).splitlines()
    table = [ln for ln in lines if ln.startswith("|")]
    assert any(set(ln.replace("|", "").strip()) <= {"-", " "} and "---" in ln
               for ln in table), "no markdown table separator row"
    assert len(table) >= 5


def test_pdf_has_no_markdown_headings():
    """Known limit: PDFs convert to plain text, so their chunks have no
    heading path. This is why the onboarding chunk shows an empty heading."""
    markdown = to_markdown(SAMPLES / "corpus/onboarding_guide.pdf")
    assert not any(ln.startswith("#") for ln in markdown.splitlines())
    chunks = chunk_markdown(markdown, "pdf")
    assert [c.heading_path for c in chunks] == [[]]


def test_missing_file_raises():
    with pytest.raises(Exception):
        to_markdown(SAMPLES / "does_not_exist.docx")
