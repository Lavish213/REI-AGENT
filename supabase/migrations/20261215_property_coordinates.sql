-- Census-geocoded coordinates, used to measure distance to comparable sales.
ALTER TABLE public.properties ADD COLUMN IF NOT EXISTS latitude double precision;
ALTER TABLE public.properties ADD COLUMN IF NOT EXISTS longitude double precision;

ALTER TABLE public.properties DROP CONSTRAINT IF EXISTS properties_coordinates_check;
ALTER TABLE public.properties ADD CONSTRAINT properties_coordinates_check CHECK (
  (latitude IS NULL AND longitude IS NULL)
  OR (latitude BETWEEN -90 AND 90 AND longitude BETWEEN -180 AND 180)
);
