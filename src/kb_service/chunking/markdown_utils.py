"""Markdown structural helpers: heading detection and section splitting.

Code fences (```...```) are respected — hashes inside them are not headings.
"""

import re
from dataclasses import dataclass

HEADING_RE = re.compile(r"^(#{1,6})\s+(.+?)\s*#*\s*$")
CODE_FENCE_RE = re.compile(r"^(\s*)```")


@dataclass
class Heading:
    level: int
    title: str
    line: int


@dataclass
class Section:
    heading: Heading | None
    body: str
    line: int  # start line


def parse_sections(markdown: str) -> list[Section]:
    """Split markdown into sections. Each section starts at a heading and
    contains all text up to the next heading of any level.

    Text appearing before the first heading becomes a leading section with
    ``heading=None``. Code-fenced blocks are skipped when detecting headings.
    """
    lines = markdown.splitlines()
    in_code = False
    section_starts: list[tuple[int, Heading]] = []

    for idx, line in enumerate(lines):
        if CODE_FENCE_RE.match(line):
            in_code = not in_code
            continue
        if in_code:
            continue
        m = HEADING_RE.match(line)
        if m:
            heading = Heading(
                level=len(m.group(1)),
                title=m.group(2).strip(),
                line=idx,
            )
            section_starts.append((idx, heading))

    # No headings at all: single section (or empty if no content)
    if not section_starts:
        body = "\n".join(lines).strip()
        if not body:
            return []
        return [Section(heading=None, body=body, line=0)]

    sections: list[Section] = []

    # Leading content before first heading (if any non-empty)
    first_start = section_starts[0][0]
    if first_start > 0:
        pre_body = "\n".join(lines[:first_start]).strip()
        if pre_body:
            sections.append(Section(heading=None, body=pre_body, line=0))

    for i, (start, heading) in enumerate(section_starts):
        end = section_starts[i + 1][0] if i + 1 < len(section_starts) else len(lines)
        body = "\n".join(lines[start:end]).strip()
        if body:
            sections.append(Section(heading=heading, body=body, line=start))

    return sections


def build_section_path(prior_headings: list[Heading]) -> str:
    """Build a '... > ... > ...' path from a heading and its active ancestors.

    Walks ``prior_headings`` (in order) keeping a stack: a heading at level L
    pops all stack entries with level >= L before pushing itself.
    """
    stack: list[Heading] = []
    for h in prior_headings:
        while stack and stack[-1].level >= h.level:
            stack.pop()
        stack.append(h)
    return " > ".join(h.title for h in stack)
