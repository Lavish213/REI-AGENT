ALTER TABLE public.comps ADD COLUMN IF NOT EXISTS license_tier text;

UPDATE public.comps SET license_tier = 'paid_api'
  WHERE license_tier IS NULL AND lower(coalesce(source, '')) IN ('rentcast', 'batchdata', 'realestateapi', 'attom');

UPDATE public.comps SET license_tier = 'licensed_feed'
  WHERE license_tier IS NULL AND lower(coalesce(source, '')) IN ('metrolist', 'bridge', 'bridge_avm', 'crmls');

UPDATE public.comps SET license_tier = 'public_record'
  WHERE license_tier IS NULL AND lower(coalesce(source, '')) IN ('assessor', 'recorder', 'tax_scraper', 'court_scraper');

UPDATE public.comps SET license_tier = 'scrape'
  WHERE license_tier IS NULL AND lower(coalesce(source, '')) IN ('homeharvest', 'redfin', 'realtor', 'zillow');

UPDATE public.comps SET license_tier = 'operator'
  WHERE license_tier IS NULL AND lower(coalesce(source, '')) IN ('operator', 'manual');

UPDATE public.comps SET license_tier = 'unknown' WHERE license_tier IS NULL;

ALTER TABLE public.comps DROP CONSTRAINT IF EXISTS comps_license_tier_check;
ALTER TABLE public.comps ADD CONSTRAINT comps_license_tier_check
  CHECK (license_tier IS NULL OR license_tier IN ('licensed_feed', 'paid_api', 'public_record', 'scrape', 'operator', 'unknown'));
