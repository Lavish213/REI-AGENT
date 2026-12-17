ALTER TABLE public.properties ADD COLUMN IF NOT EXISTS price_drop_count integer NOT NULL DEFAULT 0;

UPDATE public.properties SET price_drop_count = 1 WHERE price_reduced IS TRUE AND price_drop_count = 0;
