-- Web search results per car model, so repeated look-ups of the same model
-- do not hit the search engine again.
CREATE TABLE research_cache (
    cache_key   text PRIMARY KEY,
    results     jsonb NOT NULL,
    fetched_at  timestamptz NOT NULL DEFAULT now()
);
