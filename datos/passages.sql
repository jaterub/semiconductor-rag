CREATE TABLE IF NOT EXISTS passages (
    entity       text NOT NULL,
    filing_id    text NOT NULL,
    form         text NOT NULL,
    section      text NOT NULL,
    position     int  NOT NULL,
    text         text NOT NULL,
    published_on date NOT NULL,
    url          text NOT NULL,
    search       tsvector GENERATED ALWAYS AS (to_tsvector('english', text)) STORED,
    PRIMARY KEY (filing_id, position)
);
CREATE INDEX IF NOT EXISTS passages_search ON passages USING gin (search);
