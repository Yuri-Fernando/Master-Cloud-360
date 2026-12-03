-- Customer360 purchases, same shape as the PR-14 PostgreSQL proof.
CREATE TABLE purchases (
    tenant_id    text   NOT NULL,
    event_id     bigint NOT NULL,
    customer_id  bigint NOT NULL,
    amount_minor bigint NOT NULL CHECK (amount_minor >= 0),
    PRIMARY KEY (tenant_id, event_id)
);
