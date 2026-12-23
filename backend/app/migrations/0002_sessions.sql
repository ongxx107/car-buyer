-- One row per conversation. The conversation state itself lives in the LangGraph
-- checkpoint tables, keyed by the same id (the checkpointer's thread_id).
CREATE TABLE sessions (
    id          uuid PRIMARY KEY,
    title       text,
    status      text NOT NULL DEFAULT 'active' CHECK (status IN ('active', 'ended')),
    created_at  timestamptz NOT NULL DEFAULT now(),
    updated_at  timestamptz NOT NULL DEFAULT now()
);

CREATE INDEX sessions_updated_at_idx ON sessions (updated_at DESC);
