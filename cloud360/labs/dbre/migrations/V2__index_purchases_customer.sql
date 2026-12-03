-- Per-customer lookups (tenant_id, customer_id) were a sequential scan in PR-14.
CREATE INDEX purchases_customer ON purchases (tenant_id, customer_id);
