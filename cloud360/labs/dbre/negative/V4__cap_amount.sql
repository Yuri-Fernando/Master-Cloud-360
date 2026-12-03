-- Deliberately invalid for the populated lab data (amounts reach 2999): must fail and roll back atomically.
ALTER TABLE purchases ADD CONSTRAINT purchases_amount_cap CHECK (amount_minor < 1000);
