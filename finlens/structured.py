"""Local layout adapter for financial PDFs and Unstructured title-based chunking."""
from importlib.metadata import version
import re

from unstructured.chunking.title import chunk_by_title
from unstructured.documents.elements import ElementMetadata, NarrativeText, Table, Title

from .dense import OVERLAP, SETTINGS, SIZE, Pipeline

COLUMNS = re.compile(r"\s{3,}")
YEAR = re.compile(r"\b(?:19|20)\d{2}\b")
HEADING_LIMIT = 48


def clean(line):
    return " ".join(line.split())


def is_row(line):
    cells = COLUMNS.split(line.strip())
    return len(cells) > 1 and any(re.search(r"\d", cell) for cell in cells[1:])


def is_heading(line):
    words = line.split()
    return (0 < len(line) <= 92 and len(words) <= 12 and line[0].isupper()
            and not line.endswith((".", "?", "!", ";", ",")) and "   " not in line
            and (line.endswith(":") or line.startswith(("Item ", "Note "))
                 or sum(w[0].isupper() for w in words) >= len(words) / 2))


def partition_page(text, document_id, page):
    """Turn layout-preserving lines into typed elements before collapsing spaces."""
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    if len(lines) > 1 and lines[0].lower().startswith("table of contents"):
        lines.pop(0)
    if len(lines) > 1 and lines[-1].isdigit():
        lines.pop()
    if not lines:
        return []
    elements = []
    prose = []

    def emit(cls, value):
        metadata = ElementMetadata(filename=document_id + ".pdf", page_number=page)
        elements.append(cls(value, metadata=metadata))

    def flush():
        if prose:
            emit(NarrativeText, " ".join(prose))
            prose.clear()

    i = 0
    while i < len(lines):
        line = lines[i]
        if is_row(line):
            flush()
            rows = [clean(line)]
            i += 1
            while i < len(lines):
                # Keep short group labels between rows, e.g. "Gross margin percentage:".
                label = clean(lines[i])
                between_rows = (i + 1 < len(lines) and is_row(lines[i + 1])
                                and len(label) <= 75 and (label.endswith(":")
                                or "in millions" in label.lower()))
                if not is_row(lines[i]) and not between_rows:
                    break
                rows.append(clean(lines[i]))
                i += 1
            emit(Table, "\n".join(rows))
            continue
        if is_heading(line):
            flush()
            if elements and isinstance(elements[-1], Title) and len(elements[-1].text) + len(line) < 120:
                elements[-1].text += "\n" + clean(line)
            else:
                emit(Title, clean(line))
        else:
            prose.append(clean(line))
        i += 1
    flush()
    return elements


def table_parts(tokenizer, text, budget):
    """Keep complete rows together and repeat an initial year header when splitting."""
    rows = text.splitlines()
    header = rows[0] if len(YEAR.findall(rows[0])) >= 2 else None
    current, count = [], 0
    for row in rows:
        size = len(tokenizer.encode(row, add_special_tokens=False).ids)
        if current and count + size > budget:
            yield "\n".join(current)
            current, count = [], 0
            if header:
                header_size = len(tokenizer.encode(header, add_special_tokens=False).ids)
                if header_size + size <= budget:
                    current, count = [header], header_size
        current.append(row)
        count += size
    if current:
        yield "\n".join(current)


def structured_chunks(tokenizer, text, document_id, page):
    elements = partition_page(text, document_id, page)
    # Let Unstructured split on section boundaries and isolate tables. Apply the
    # model's real token budget afterwards rather than estimating from characters.
    sections = chunk_by_title(
        elements, max_characters=max(1, len(text) * 2), combine_text_under_n_chars=0,
        include_orig_elements=True, isolate_table=True, multipage_sections=False,
    )
    section = None
    index = 0
    for position, chunk in enumerate(sections):
        first = chunk.metadata.orig_elements[0]
        if isinstance(first, Title):
            section = first.text
            # A heading directly above a table is carried by the table itself.
            if (chunk.text == section and position + 1 < len(sections)
                    and isinstance(sections[position + 1], Table)):
                continue
        table = isinstance(chunk, Table)
        prefix = tokenizer.encode(section, add_special_tokens=False).ids if section else []
        prefix = prefix[:HEADING_LIMIT]
        budget = SIZE - len(prefix)
        parts = table_parts(tokenizer, chunk.text, budget) if table else [chunk.text]
        for part in parts:
            encoded = tokenizer.encode(part, add_special_tokens=False)
            tokens, offsets = encoded.ids, encoded.offsets
            start = 0
            while start < len(tokens):
                # Do not duplicate a heading already present in the passage.
                context = [] if start == 0 and isinstance(first, Title) else prefix
                end = min(start + SIZE - len(context), len(tokens))
                ids = [tokenizer.token_to_id("[CLS]"), *context, *tokens[start:end],
                       tokenizer.token_to_id("[SEP]")]
                payload = dict(document_id=document_id, page=page, section=section,
                               kind="table" if table else "text", chunk_index=index,
                               text=part[offsets[start][0]:offsets[end - 1][1]])
                yield ids, payload
                index += 1
                if end == len(tokens):
                    break
                start = end - OVERLAP


STRUCTURED = Pipeline({
    **SETTINGS, "collection": "structured_v1", "unstructured": version("unstructured"),
    "extraction": "PyMuPDF sorted lines, Unstructured by title, isolated numeric rows",
    "heading_prefix_limit": HEADING_LIMIT, "table_overlap": "repeat initial year header",
}, structured_chunks)
