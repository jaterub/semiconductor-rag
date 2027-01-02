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


class Lines(HTMLParser):
    """Turns HTML into (text, inside_table) lines. One table row is one line."""

    def __init__(self):
        super().__init__()
        self.lines, self.parts, self.tables, self.hidden = [], [], 0, 0

    def handle_starttag(self, tag, attrs):
        if tag == "ix:header":
            self.hidden += 1
        elif tag == "table":
            self.flush()
            self.tables += 1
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
            self.lines.append((text, self.tables > 0))
        self.parts = []


def split(html):
    """Returns (section, text) passages of about MAX_WORDS. Never cuts a paragraph or a table row."""
    parser = Lines()
    parser.feed(html)
    parser.flush()
    passages, section, current, words = [], "Cover", [], 0

    def close():
        nonlocal current, words
        if current:
            passages.append((section, "\n".join(current)))
        current, words = [], 0

    for text, in_table in parser.lines:
        heading = ITEM.match(text)
        # The table of contents repeats every heading inside a table: only the body counts.
        if heading and not in_table and len(text) < 200:
            close()
            section = f"Item {heading[1].upper()}"
        size = len(text.split())
        if words + size > MAX_WORDS:
            close()
        current.append(text)
        words += size
    close()
    return passages


def download(url, agent):
    """Downloads a report once. Later runs read the local copy."""
    path = CACHE / url.rsplit("/", 1)[1]
    if not path.exists():
        request = urllib.request.Request(url, headers={"User-Agent": agent})
        with urllib.request.urlopen(request, timeout=60) as response:
            body = response.read()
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
        con.execute((HERE / "passages.sql").read_text(encoding="utf-8"))
        for filing in filings:
            passages = split(download(filing["url"], agent))
            sections = {section for section, _ in passages}
            if not {"Item 1", "Item 1A", "Item 7", "Item 8"} <= sections:
                sys.exit(f"[STOP] {filing['entity']}: main sections not found, nothing loaded")
            load(con, filing, passages)
            print(f"[OK] {filing['entity']}: {len(passages)} passages, {len(sections)} sections")


if __name__ == "__main__":
    main()
