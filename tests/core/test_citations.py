"""Lifting numbered citation markers, and leaving code alone."""

import re
import time

import pytest

from convolvger.core.citations import Sources, code_spans, lift

MARKER = re.compile(r"\[\[(\d+)\]\]")


def known(number: str) -> bool:
    return number in {"1", "2"}


def test_a_resolved_marker_is_lifted_and_an_unresolved_one_left() -> None:
    outcome = lift("Copper heats evenly.[[1]] Lighter.[[2]][[9]]", MARKER, known)
    assert outcome.text == "Copper heats evenly. Lighter.[[9]]"
    assert outcome.lifted == ["[[1]]", "[[2]]"]
    assert outcome.unresolved == ["[[9]]"]


@pytest.mark.parametrize(
    "code",
    [
        "```python\nx = [[1]]\n```\n",
        "~~~\nx = [[1]]\n~~~\n",
        "````\n```\nx = [[1]]\n```\n````\n",
        "    ```js\n    x = [[1]]\n    ```\n",
        "> ~~~\n> x = [[1]]\n> ~~~\n",
        "~~~\nx = [[1]]\n~~~~\n",
        "    x = [[1]]\n",
    ],
    ids=[
        "backticks",
        "tildes",
        "longer-fence",
        "indented",
        "quote",
        "long-close",
        "code",
    ],
)
def test_a_marker_inside_a_code_block_is_content(code: str) -> None:
    outcome = lift(f"Before.[[1]]\n\n{code}\nAfter.[[2]]", MARKER, known)
    assert "x = [[1]]" in outcome.text
    assert outcome.lifted == ["[[1]]", "[[2]]"]
    assert outcome.unresolved == []


@pytest.mark.parametrize(
    "text",
    [
        "1. Setup\n\n    See [[1]].",
        "- Setup\n\n    - Nested [[1]].",
        "1. Setup\n\n    - Nested\n\n    Back at parent [[1]].\n\n       x = [[2]]",
        "1. ```bash\n   echo [[2]]\n   ```\n\nAfter [[1]].",
        "  ```markdown\n    ```\n    [[2]]\n    ```\n```\n\nAfter [[1]].",
        "> - ~~~\n>       ~~~\n>   [[2]]\n>      ~~~\n>   After [[1]].",
        "- > ```\n  > [[2]]\n  >     ```\n  > [[2]]\n  > ```\n  > After [[1]].",
        "Stray ` tick:\n```python\nx = 1\n```\nAfter [[1]] and `[[2]]`.",
        "> ```\n> [[2]]\n>```\n\nAfter [[1]].",
        ">```\n> [[2]]\n> ```\n\nAfter [[1]].",
        "> ```\n> [[2]]\n\nAfter [[1]].",
        "> ```\n> [[2]]\n- > After [[1]].",
        "```[[2]]``` and [[1]].",
        "- Example\n\n      x = [[2]]\n\nOutside [[1]].",
        "    - > [[2]]\n\nOutside [[1]].",
        "- >     x = [[2]]\n\nOutside [[1]].",
        "- ```python\n  x = [[2]]\n\nOutside [[1]].",
        "- item\n  > quoted\n    - nested claim [[1]]",
        "> - > quoted\r\n\r\nTop [[1]].\r\n\r\n> > inner\r\n>\r\n>     x = [[2]]",
    ],
)
def test_citations_in_list_prose_and_after_code(text: str) -> None:
    assert lift(text, MARKER, known).lifted == ["[[1]]"]


@pytest.mark.parametrize("indent", ["    ", "\t"])
def test_citations_in_loose_nested_items(indent: str) -> None:
    text = f"1. A\n\n{indent}- B [[1]]\n\n{indent}- C [[2]]\n\n{indent}- D [[1]]"
    assert lift(text, MARKER, known).lifted == ["[[1]]", "[[2]]", "[[1]]"]


@pytest.mark.parametrize(
    "continuation", ["", "\n  > continued", "\n  > ~~~\n  > [[1]]\n  > ~~~"]
)
def test_quoted_item_keeps_the_following_bullet_in_the_list(continuation: str) -> None:
    text = f"- > quoted [[1]]{continuation}\n    - nested claim [[2]]"
    assert lift(text, MARKER, known).lifted == ["[[1]]", "[[2]]"]


def test_a_marker_inside_inline_code_is_content() -> None:
    outcome = lift("the list `[[1]]` is nested[[1]]", MARKER, known)
    assert outcome.text == "the list `[[1]]` is nested"


def test_an_unclosed_fence_runs_to_the_end_as_markdown_renders_it() -> None:
    outcome = lift("```\n[[1]] stays", MARKER, known)
    assert outcome.text == "```\n[[1]] stays"
    assert outcome.lifted == []
    assert outcome.unresolved == []


def test_a_stray_backtick_does_not_hide_citations_in_later_paragraphs() -> None:
    """Inline code never crosses a blank line, so a lone backtick pairs with nothing."""
    text = "A stray ` backtick.[[1]]\n\nLater this is cited.[[2]] And `x` is code."
    outcome = lift(text, MARKER, known)
    assert outcome.lifted == ["[[1]]", "[[2]]"]
    assert (
        outcome.text == "A stray ` backtick.\n\nLater this is cited. And `x` is code."
    )


def test_inline_code_may_wrap_within_a_paragraph() -> None:
    assert code_spans("a `long\ncode` span") == [(2, 13)]


def test_text_without_markers_comes_back_unchanged() -> None:
    outcome = lift("Nothing cited here.", MARKER, known)
    assert outcome.text == "Nothing cited here."
    assert outcome.lifted == []


def test_many_code_spans_are_found_in_linear_time() -> None:
    """32,000 spans took about 10 s when each was checked against every other."""
    text = "`x " * 32_000
    started = time.perf_counter()
    spans = code_spans(text)
    assert len(spans) == 16_000
    assert time.perf_counter() - started < 2


def test_unmatched_backticks_are_not_retried_from_each_position() -> None:
    started = time.perf_counter()
    assert code_spans("Example: " + "`" * 10_000 + "x" * 10_000) == []
    assert time.perf_counter() - started < 2


def test_many_markers_among_many_code_spans_are_lifted_in_linear_time() -> None:
    text = "`x` [[1]] " * 16_000
    started = time.perf_counter()
    outcome = lift(text, MARKER, known)
    assert len(outcome.lifted) == 16_000
    assert time.perf_counter() - started < 2


def test_a_resolved_marker_can_be_replaced_rather_than_removed() -> None:
    outcome = lift(
        "Copper heats.[[2]] See `x = [[1]]`.[[9]]", MARKER, known, lambda n: f"<{n}>"
    )
    assert outcome.text == "Copper heats.<2> See `x = [[1]]`.[[9]]"
    assert outcome.lifted == ["[[2]]"]
    assert outcome.unresolved == ["[[9]]"]


def test_sources_are_numbered_by_first_citation_and_described_once() -> None:
    asked: list[str] = []

    def describe(ref: str) -> tuple[str | None, str | None]:
        asked.append(ref)
        return f"https://example.com/{ref}", f"Title {ref}"

    sources = Sources(describe)
    assert [sources.marker(ref) for ref in ("7", "3", "7", "1")] == [
        "[1]",
        "[2]",
        "[1]",
        "[3]",
    ]
    assert asked == ["7", "3", "1"]
    assert [(c.number, c.ref, c.url, c.title) for c in sources.citations] == [
        (1, "7", "https://example.com/7", "Title 7"),
        (2, "3", "https://example.com/3", "Title 3"),
        (3, "1", "https://example.com/1", "Title 1"),
    ]
