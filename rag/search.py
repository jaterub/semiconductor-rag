"""Keyword search over the report passages, with PostgreSQL full-text search."""

from psycopg.rows import dict_row

# plainto_tsquery asks for every word. Any word is enough here, and the ranking puts the best passages first.
SQL = """
WITH q AS (SELECT replace(plainto_tsquery('english', %(question)s)::text, '&', '|')::tsquery AS words)
SELECT entity, section, position, published_on, url, text
FROM passages, q
WHERE entity = %(entity)s AND search @@ words
ORDER BY ts_rank_cd(search, words, 1) DESC, filing_id, position
LIMIT %(limit)s
"""


def search(con, entity, question, limit=10):
    """Return the best passages of one company for a question in English."""
    with con.cursor(row_factory=dict_row) as cur:
        return cur.execute(SQL, {"entity": entity, "question": question, "limit": limit}).fetchall()
