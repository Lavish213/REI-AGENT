-- One row per list a property has appeared on, so stacked lists can be counted.
CREATE TABLE IF NOT EXISTS public.property_sources (
  property_id uuid NOT NULL REFERENCES public.properties(id) ON DELETE CASCADE,
  source_label text NOT NULL,
  distress_type text,
  first_seen_at timestamptz NOT NULL DEFAULT now(),
  last_seen_at timestamptz NOT NULL DEFAULT now(),
  tenant_id uuid NOT NULL DEFAULT '00000000-0000-0000-0000-000000000001' REFERENCES public.tenants(id),
  PRIMARY KEY (property_id, source_label)
);

ALTER TABLE public.property_sources ENABLE ROW LEVEL SECURITY;

ALTER TABLE public.properties ADD COLUMN IF NOT EXISTS source_count integer NOT NULL DEFAULT 1;
ALTER TABLE public.properties ADD COLUMN IF NOT EXISTS last_delta text;

DO $$
BEGIN
  IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'properties_last_delta_check') THEN
    ALTER TABLE public.properties ADD CONSTRAINT properties_last_delta_check
      CHECK (last_delta IS NULL OR last_delta IN ('new', 'stacked', 'status_changed', 'updated'));
  END IF;
END $$;

CREATE INDEX IF NOT EXISTS properties_source_count_idx ON public.properties (source_count DESC);
