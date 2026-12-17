-- Explainable motivation score: the parts that added up to it, the top three in words,
-- and which weight set produced it.
ALTER TABLE public.properties ADD COLUMN IF NOT EXISTS score_components jsonb;
ALTER TABLE public.properties ADD COLUMN IF NOT EXISTS score_reasons text[];
ALTER TABLE public.properties ADD COLUMN IF NOT EXISTS score_version text;
