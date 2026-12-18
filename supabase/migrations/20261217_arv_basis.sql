-- Which number the ARV is: the renovated range low (75th percentile of similar comps)
-- or the typical-condition median. The median is kept as typical_value either way.
ALTER TABLE public.properties ADD COLUMN IF NOT EXISTS arv_basis text;
ALTER TABLE public.properties ADD COLUMN IF NOT EXISTS typical_value bigint;
ALTER TABLE public.properties ADD COLUMN IF NOT EXISTS renovated_high bigint;
ALTER TABLE public.properties ADD COLUMN IF NOT EXISTS comp_count integer;
ALTER TABLE public.properties ADD COLUMN IF NOT EXISTS price_per_sqft bigint;

DO $$
BEGIN
  IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'properties_arv_basis_check') THEN
    ALTER TABLE public.properties ADD CONSTRAINT properties_arv_basis_check
      CHECK (arv_basis IS NULL OR arv_basis IN ('renovated', 'median'));
  END IF;
  IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'properties_typical_value_check') THEN
    ALTER TABLE public.properties ADD CONSTRAINT properties_typical_value_check
      CHECK (typical_value IS NULL OR typical_value > 0);
  END IF;
END $$;
