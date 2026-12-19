CREATE TABLE IF NOT EXISTS public.realtyapi_calls (
  id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  tenant_id uuid NOT NULL DEFAULT '00000000-0000-0000-0000-000000000001' REFERENCES public.tenants(id),
  property_id uuid REFERENCES public.properties(id) ON DELETE SET NULL,
  search_zip text,
  reserved_at timestamptz NOT NULL DEFAULT clock_timestamp(),
  finished_at timestamptz,
  http_status integer,
  outcome text NOT NULL DEFAULT 'reserved' CHECK (outcome IN ('reserved', 'ok', 'no_data', 'error'))
);
CREATE INDEX IF NOT EXISTS realtyapi_calls_reserved_at ON public.realtyapi_calls (reserved_at DESC);
ALTER TABLE public.realtyapi_calls ENABLE ROW LEVEL SECURITY;
REVOKE ALL ON public.realtyapi_calls FROM PUBLIC, anon, authenticated;
GRANT SELECT ON public.realtyapi_calls TO service_role;

CREATE OR REPLACE FUNCTION public.realtyapi_calls_hard_ceiling() RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER SET search_path = public, pg_temp AS $$
BEGIN
  PERFORM pg_advisory_xact_lock(hashtextextended('realtyapi_budget', 0));
  IF (SELECT count(*) FROM public.realtyapi_calls WHERE reserved_at > clock_timestamp() - interval '31 days') >= 250 THEN
    RAISE EXCEPTION 'RealtyAPI hard ceiling of 250 calls per 31 days reached';
  END IF;
  RETURN NEW;
END $$;
DROP TRIGGER IF EXISTS realtyapi_calls_hard_ceiling ON public.realtyapi_calls;
CREATE TRIGGER realtyapi_calls_hard_ceiling BEFORE INSERT ON public.realtyapi_calls
  FOR EACH ROW EXECUTE FUNCTION public.realtyapi_calls_hard_ceiling();

CREATE OR REPLACE FUNCTION public.reserve_realtyapi_call(p_tenant uuid, p_property uuid, p_zip text, p_cap integer)
RETURNS bigint LANGUAGE plpgsql SECURITY DEFINER SET search_path = public, pg_temp AS $$
DECLARE cap integer; used integer; reserved bigint;
BEGIN
  PERFORM pg_advisory_xact_lock(hashtextextended('realtyapi_budget', 0));
  cap := least(greatest(coalesce(p_cap, 0), 0), 250);
  SELECT count(*) INTO used FROM public.realtyapi_calls WHERE reserved_at > clock_timestamp() - interval '31 days';
  IF used >= cap THEN RETURN NULL; END IF;
  INSERT INTO public.realtyapi_calls (tenant_id, property_id, search_zip) VALUES (p_tenant, p_property, left(p_zip, 10)) RETURNING id INTO reserved;
  RETURN reserved;
END $$;

CREATE OR REPLACE FUNCTION public.finish_realtyapi_call(p_id bigint, p_http_status integer, p_outcome text)
RETURNS boolean LANGUAGE plpgsql SECURITY DEFINER SET search_path = public, pg_temp AS $$
DECLARE changed integer;
BEGIN
  IF p_outcome NOT IN ('ok', 'no_data', 'error') THEN RAISE EXCEPTION 'Invalid RealtyAPI outcome'; END IF;
  UPDATE public.realtyapi_calls SET finished_at = clock_timestamp(), http_status = p_http_status, outcome = p_outcome
  WHERE id = p_id AND outcome = 'reserved';
  GET DIAGNOSTICS changed = ROW_COUNT;
  RETURN changed = 1;
END $$;

CREATE OR REPLACE FUNCTION public.realtyapi_usage()
RETURNS jsonb LANGUAGE sql STABLE SECURITY DEFINER SET search_path = public, pg_temp AS $$
  SELECT jsonb_build_object(
    'used', count(*),
    'hard_cap', 250,
    'window_days', 31,
    'oldest_in_window', min(reserved_at),
    'ok', count(*) FILTER (WHERE outcome = 'ok'),
    'no_data', count(*) FILTER (WHERE outcome = 'no_data'),
    'errors', count(*) FILTER (WHERE outcome = 'error'),
    'unfinished', count(*) FILTER (WHERE outcome = 'reserved'))
  FROM public.realtyapi_calls WHERE reserved_at > clock_timestamp() - interval '31 days'
$$;

REVOKE ALL ON FUNCTION public.reserve_realtyapi_call(uuid, uuid, text, integer), public.finish_realtyapi_call(bigint, integer, text), public.realtyapi_usage() FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION public.reserve_realtyapi_call(uuid, uuid, text, integer), public.finish_realtyapi_call(bigint, integer, text), public.realtyapi_usage() TO service_role;

ALTER TABLE public.comps ALTER COLUMN sold_price TYPE bigint;
