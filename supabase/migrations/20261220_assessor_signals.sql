-- Signals derived from the assessor parcel layer: land share of assessed value and
-- how many parcels the same owner holds.
ALTER TABLE public.properties ADD COLUMN IF NOT EXISTS land_ratio numeric(4,3);
ALTER TABLE public.properties ADD COLUMN IF NOT EXISTS high_land_ratio boolean;
ALTER TABLE public.properties ADD COLUMN IF NOT EXISTS owner_parcel_count integer;
ALTER TABLE public.properties ADD COLUMN IF NOT EXISTS lien_amount bigint;
ALTER TABLE public.properties ADD COLUMN IF NOT EXISTS auction_date text;
ALTER TABLE public.properties ADD COLUMN IF NOT EXISTS nts_date text;
