"""Annual report text from the SEC, split into citable passages.

Usage: python -m datos.passages    loads the reports listed in filings.csv
Needs DATABASE_URL and SEC_USER_AGENT. Reports stay in data/, outside Git.
"""

import csv
import os
import re
import sys
import urllib.request
from html.parser import HTMLParser
from pathlib import Path

HERE = Path(__file__).parent
CACHE = HERE.parent / "data" / "filings"
ITEM = re.compile(r"item\s*(\d+[a-c]?)\b", re.IGNORECASE)
BLOCKS = {"div", "p", "br", "li", "h1", "h2", "h3", "h4"}
MAX_WORDS = 300
PERIOD = re.compile(r"\b(19|20)\d\d\b|millions|thousands", re.IGNORECASE)
DATE = re.compile(r"([A-Z][a-z]+\.? \d{1,2}, |\d{1,2}/\d{1,2}/)?\b(19|20)\d\d\b")


class Lines(HTMLParser):
    """Turns HTML into (text, table number) lines, 0 outside tables. One table row is one line."""

    def __init__(self):
        super().__init__()
        self.lines, self.parts, self.tables, self.hidden = [], [], 0, 0
        self.number, self.images = 0, set()

    def handle_starttag(self, tag, attrs):
        if tag == "ix:header":
            self.hidden += 1
        elif tag == "table":
            self.flush()
            self.number += not self.tables
            self.tables += 1
        elif tag == "img":
            self.images.add(dict(attrs).get("src"))
        elif tag in BLOCKS and not self.tables:
            self.flush()
        elif tag in BLOCKS or tag == "td":
            self.parts.append(" ")

    def handle_endtag(self, tag):
        if tag == "ix:header":
            self.hidden -= 1
        elif tag == "table":
            self.flush()
            self.tables -= 1
        elif tag == "tr" or (tag in BLOCKS and not self.tables):
            self.flush()

    def handle_data(self, data):
        if not self.hidden:
            self.parts.append(data)

    def flush(self):
        text = " ".join("".join(self.parts).split())
        if text:
            self.lines.append((text, self.number if self.tables else 0))
        self.parts = []


def headers(lines):
    """Returns {table number: its first rows, up to the last one with the years or the unit}."""
    rows, found = {}, {}
    for text, table in lines:
        rows.setdefault(table, []).append(text)
    for table, texts in rows.items():
        # The first row with a number that is not a date is data: the header ends there.
        first = next((i for i, text in enumerate(texts) if re.search(r"\d", DATE.sub("", text))), 0)
        last = max((i for i in range(first) if PERIOD.search(texts[i])), default=-1)
        if table:
            found[table] = texts[: last + 1]
    return found


def split(html):
    """Returns (section, text) passages of about MAX_WORDS. Never cuts a paragraph or a table row.

    A table that does not fit continues in the next passage, which repeats its header.
    """
    parser = Lines()
    parser.feed(html)
    parser.flush()
    passages, section, current, words = [], "Cover", [], 0
    header, previous = headers(parser.lines), 0

    def close():
        nonlocal current, words
        if current:
            passages.append((section, "\n".join(current)))
        current, words = [], 0

    for text, table in parser.lines:
        heading = ITEM.match(text)
        # The table of contents repeats every heading inside a table: only the body counts.
        if heading and not table and len(text) < 200:
            close()
            section = f"Item {heading[1].upper()}"
        size = len(text.split())
        if words and words + size > MAX_WORDS:
            close()
            if table and table == previous and text not in header[table]:
                current.extend(header[table])
        current.append(text)
        words += size
        previous = table
    close()
    return passages


def unsupported(body):
    """Reason not to read a file, or None. A bad read is worse than no read."""
    if body.startswith(b"%PDF"):
        return "PDF: needs its own text and table extraction"
    if b"<html" not in body[:5000].lower():
        return "not an HTML report"
    return None


def images(html):
    """Number of different images. Their content is not read."""
    parser = Lines()
    parser.feed(html)
    return len(parser.images)


def missing_figures(figures, passages):
    """Figures from the SEC data service that the extracted text does not show."""
    shown = {number for _, text in passages for number in re.findall(r"\d[\d,]*", text)}
    return [(kpi, value) for kpi, value in figures
            if not any(f"{abs(value) // unit:,}" in shown for unit in (10**6, 10**3, 1) if value % unit == 0)]


def download(url, agent):
    """Downloads a report once. Later runs read the local copy."""
    path = CACHE / url.rsplit("/", 1)[1]
    if not path.exists():
        request = urllib.request.Request(url, headers={"User-Agent": agent})
        with urllib.request.urlopen(request, timeout=60) as response:
            body = response.read()
        reason = unsupported(body)
        if reason:
            sys.exit(f"[STOP] {path.name}: {reason}, nothing loaded")
        CACHE.mkdir(parents=True, exist_ok=True)
        path.write_bytes(body)
    return path.read_text(encoding="utf-8")


def load(con, filing, passages):
    """Replaces the passages of one report in a single transaction."""
    with con.transaction(), con.cursor() as cur:
        cur.execute("DELETE FROM passages WHERE filing_id = %s", (filing["filing_id"],))
        cur.executemany(
            """INSERT INTO passages (entity, filing_id, form, published_on, url, position, section, text)
               VALUES (%(entity)s, %(filing_id)s, %(form)s, %(published_on)s, %(url)s, %(position)s,
                       %(section)s, %(text)s)""",
            [filing | {"position": i, "section": s, "text": t} for i, (s, t) in enumerate(passages, 1)],
        )


def main():
    agent = os.environ.get("SEC_USER_AGENT", "").strip()
    # An invalid header would copy the contact address into the error message.
    if not agent or not agent.isascii() or not agent.isprintable():
        sys.exit("[STOP] SEC_USER_AGENT is missing or not plain ASCII")
    import psycopg

    with open(HERE / "filings.csv", encoding="utf-8") as f:
        filings = list(csv.DictReader(f))
    with psycopg.connect(os.environ["DATABASE_URL"], autocommit=True) as con:
        con.execute((HERE / "esquema.sql").read_text(encoding="utf-8"))
        con.execute((HERE / "passages.sql").read_text(encoding="utf-8"))
        review = False
        for filing in filings:
            html = download(filing["url"], agent)
            passages = split(html)
            sections = {section for section, _ in passages}
            if not {"Item 1", "Item 1A", "Item 7", "Item 8"} <= sections:
                sys.exit(f"[STOP] {filing['entity']}: main sections not found, nothing loaded")
            load(con, filing, passages)
            figures = con.execute("SELECT DISTINCT kpi, valor::bigint FROM hechos WHERE documento = %s",
                                  (filing["filing_id"],)).fetchall()
            missing = missing_figures(figures, passages)
            review |= bool(missing) or not figures
            print(f"[{'REVIEW' if missing or not figures else 'OK'}] {filing['entity']}: {len(passages)} passages, "
                  f"{len(sections)} sections, {len(figures) - len(missing)} of {len(figures)} figures found in the text, "
                  f"{images(html)} images not read")
            for kpi, value in missing:
                print(f"     {kpi} {value:,} is not in the text")
    sys.exit(1 if review else 0)


if __name__ == "__main__":
    main()
