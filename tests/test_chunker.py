from app.ingestion.md_chunker import (
    chunk_markdown,
    count_tokens,
    split_by_tokens,
    split_long_body,
    split_sections,
)

DOC = """Intro text before any heading.

# Policy
Top-level body.

## Leave
Leave body.

### Sick
Sick body.

## Expenses
Expense body.

# Empty Section
"""


def test_split_sections_tracks_heading_path():
    sections = dict((tuple(path), body) for path, body in split_sections(DOC))
    assert sections[()] == "Intro text before any heading."
    assert sections[("Policy",)] == "Top-level body."
    assert sections[("Policy", "Leave")] == "Leave body."
    assert sections[("Policy", "Leave", "Sick")] == "Sick body."


def test_sibling_heading_replaces_previous_sibling():
    # "## Expenses" follows "### Sick"; it must not inherit "Leave" or "Sick".
    paths = [tuple(p) for p, _ in split_sections(DOC)]
    assert ("Policy", "Expenses") in paths


def test_sections_without_body_are_skipped():
    paths = [tuple(p) for p, _ in split_sections(DOC)]
    assert ("Empty Section",) not in paths


def test_chunk_markdown_sets_doc_id_and_sequential_index():
    chunks = chunk_markdown(DOC, "doc1")
    assert {c.doc_id for c in chunks} == {"doc1"}
    assert [c.index for c in chunks] == list(range(len(chunks)))


def test_short_body_stays_one_piece():
    assert split_long_body("one short paragraph", 500, 50) == ["one short paragraph"]


def test_long_body_splits_within_token_limit():
    body = "\n\n".join(f"Paragraph number {i} has some filler words." for i in range(60))
    pieces = split_long_body(body, max_tokens=100, overlap=20)
    assert len(pieces) > 1
    assert all(count_tokens(p) <= 100 for p in pieces)


def test_long_body_carries_overlap_into_next_piece():
    body = "\n\n".join(f"Paragraph number {i} has some filler words." for i in range(60))
    pieces = split_long_body(body, max_tokens=100, overlap=20)
    last_para_of_first = pieces[0].split("\n\n")[-1]
    assert last_para_of_first in pieces[1]


def test_single_huge_paragraph_is_cut_by_token_window():
    text = " ".join(f"word{i}" for i in range(2000))
    pieces = split_by_tokens(text, max_tokens=100, overlap=10)
    assert len(pieces) > 1
    assert all(count_tokens(p) <= 100 for p in pieces)


def test_every_chunk_keeps_its_heading_path():
    chunks = chunk_markdown(DOC, "doc1")
    by_text = {c.text: c.heading_path for c in chunks}
    assert by_text["Sick body."] == ["Policy", "Leave", "Sick"]
