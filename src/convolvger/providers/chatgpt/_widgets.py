"""Read ChatGPT's inline widgets from the references beside an answer."""

import re
from typing import Any

from convolvger.core import jsonload
from convolvger.core.citations import Sources, code_spans, markdown_link
from convolvger.core.findings import Finding, finding
from convolvger.core.models import Citation

WIDGET = re.compile(r"\ue200([^\ue200-\ue202]+)(?:\ue202[^\ue200\ue201]*)?\ue201")


def _objects(value: Any) -> list[dict[str, Any]]:
    if not isinstance(value, list):
        return []
    return [item for item in value if isinstance(item, dict)]


def _pages(items: Any) -> dict[str, str | None]:
    """Keep supporting pages too: the group's alternative links only the lead."""
    pages: dict[str, str | None] = {}
    for item in _objects(items):
        for page in [item, *_objects(item.get("supporting_websites"))]:
            url, title = page.get("url"), page.get("title")
            if not isinstance(url, str) or not url.startswith(("https://", "http://")):
                continue
            if isinstance(title, str) and title:
                pages[url] = title
            else:
                pages.setdefault(url, None)
    return pages


def expand_widgets(
    text: str, references: list[Any], findings: list[Finding]
) -> tuple[str, list[Citation]]:
    """Use exact annotations, or self-contained links and names if none were supplied."""
    if "\ue200" not in text:
        return text, []
    by_start = {
        ref["start_idx"]: ref
        for ref in _objects(references)
        if isinstance(ref.get("start_idx"), int)
    }
    spans = sorted(code_spans(text), reverse=True)
    titles: dict[str, str | None] = {}
    sources = Sources(lambda url: (url, titles[url]))

    unresolved = False

    def replace(match: re.Match[str]) -> str:
        nonlocal unresolved
        marker = match.group()
        while spans and spans[-1][1] <= match.start():
            spans.pop()
        if spans and spans[-1][0] <= match.start():
            return marker
        ref = by_start.get(match.start())
        if not references and match[1] == "entity":
            try:
                data = jsonload.loads(marker[1:-1].partition("\ue202")[2])
            except ValueError:
                data = None
            match data:
                case [_, str(name), *_] if name.strip():
                    return name
        if not references and match[1] == "url":
            fields = marker[1:-1].split("\ue202")
            if len(fields) == 3 and fields[2].startswith(("https://", "http://")):
                return markdown_link(fields[1] or fields[2], fields[2])
        if (
            not ref
            or ref.get("end_idx") != match.end()
            or ref.get("matched_text") != marker
        ):
            unresolved = True
            return marker

        kind = ref.get("type")
        if kind == "hidden" and marker == "\ue200memcite\ue201":
            return ""
        if kind == "grouped_webpages" and match[1] in ("cite", "genui"):
            pages = _pages(ref.get("items"))
            if pages:
                titles.update(pages)
                return "".join(sources.marker(url) for url in pages)
        elif kind not in ("entity", "image_group", "url") or kind != match[1]:
            unresolved = True
            return marker
        alt = ref.get("alt")
        if isinstance(alt, str) and alt.strip():
            return alt
        unresolved = True
        return marker

    rendered = WIDGET.sub(replace, text)
    if unresolved:
        findings.append(finding("unmodelled_content_type", "unresolved ChatGPT widget"))
    return rendered, sources.citations
