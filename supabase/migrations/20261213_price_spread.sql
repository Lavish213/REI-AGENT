-- Price vs value spread: (ARV - asking - repair allowance) / ARV, as a percentage.
-- Written by the scorer only when a property has both an ARV and a list price.
ALTER TABLE public.properties ADD COLUMN IF NOT EXISTS price_spread_pct numeric(6,1);

CREATE INDEX IF NOT EXISTS properties_price_spread_pct_idx
  ON public.properties (price_spread_pct DESC NULLS LAST);
