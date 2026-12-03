-- Expand step: new column with a default, so existing rows stay valid without a rewrite of their values.
ALTER TABLE purchases ADD COLUMN currency char(3) NOT NULL DEFAULT 'BRL';
COMMENT ON COLUMN purchases.currency IS 'ISO 4217 code of amount_minor';
