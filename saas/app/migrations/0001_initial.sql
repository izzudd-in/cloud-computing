-- Migrations only ever add. The previous version of the app keeps running during a
-- rolling update and comes back after a rollback, so it must still work afterwards.

CREATE TABLE customers (
    id            uuid PRIMARY KEY,
    workspace     text NOT NULL,
    email         text NOT NULL UNIQUE,
    password_hash text NOT NULL,
    created_at    timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE sessions (
    token_hash  text PRIMARY KEY,
    customer_id uuid NOT NULL REFERENCES customers (id),
    expires_at  timestamptz NOT NULL
);

-- The customer is part of the key: there is no way to address a note without one.
CREATE TABLE notes (
    customer_id uuid NOT NULL REFERENCES customers (id),
    id          uuid NOT NULL,
    title       text NOT NULL,
    body        text NOT NULL,
    revision    integer NOT NULL DEFAULT 1,
    created_at  timestamptz NOT NULL DEFAULT now(),
    updated_at  timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (customer_id, id)
);

CREATE INDEX notes_recent ON notes (customer_id, updated_at DESC);

CREATE TABLE login_attempts (
    key          text PRIMARY KEY,
    window_start timestamptz NOT NULL,
    attempts     integer NOT NULL
);

-- The shard spreads a busy customer's counter over several rows, so that replicas
-- rarely wait for each other. The total is the sum over all shards.
CREATE TABLE usage_requests (
    customer_id uuid NOT NULL REFERENCES customers (id),
    hour        timestamptz NOT NULL,
    shard       smallint NOT NULL,
    requests    bigint NOT NULL,
    PRIMARY KEY (customer_id, hour, shard)
);
