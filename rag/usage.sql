-- One row per call to the model. The text of the question is not stored.
CREATE TABLE IF NOT EXISTS model_calls (
    id            bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    called_at     timestamptz NOT NULL DEFAULT now(),
    request       uuid    NOT NULL,
    step          text    NOT NULL,
    model         text    NOT NULL,
    input_tokens  int     NOT NULL,
    cache_read    int     NOT NULL,
    cache_write   int     NOT NULL,
    output_tokens int     NOT NULL,
    cost_usd      numeric NOT NULL,
    seconds       numeric NOT NULL,
    failed        boolean NOT NULL
);
