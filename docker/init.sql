CREATE TABLE IF NOT EXISTS agent_events (
    id          BIGSERIAL PRIMARY KEY,
    tick        INTEGER NOT NULL,
    agent_id    VARCHAR(64) NOT NULL,
    event_type  VARCHAR(64) NOT NULL,
    payload     JSONB NOT NULL DEFAULT '{}',
    created_at  TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS cargo_deliveries (
    id          BIGSERIAL PRIMARY KEY,
    agent_id    VARCHAR(64) NOT NULL,
    from_node   CHAR(1) NOT NULL,
    to_node     CHAR(1) NOT NULL,
    tick        INTEGER NOT NULL,
    reward      NUMERIC(10, 2) NOT NULL DEFAULT 0,
    created_at  TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS platoon_transactions (
    id          BIGSERIAL PRIMARY KEY,
    tick        INTEGER NOT NULL,
    from_agent  VARCHAR(64) NOT NULL,
    to_agent    VARCHAR(64) NOT NULL,
    amount      NUMERIC(10, 2) NOT NULL,
    created_at  TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_agent_events_agent ON agent_events(agent_id);
CREATE INDEX IF NOT EXISTS idx_cargo_deliveries_agent ON cargo_deliveries(agent_id);
