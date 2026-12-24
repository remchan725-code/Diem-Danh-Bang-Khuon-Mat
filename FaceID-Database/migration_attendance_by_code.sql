BEGIN;
ALTER TABLE public.sinhvien ADD COLUMN IF NOT EXISTS khoa text;
ALTER TABLE public.cahoc ADD COLUMN IF NOT EXISTS phong_hoc text;

CREATE TABLE IF NOT EXISTS public.lophoc_sinhvien (
    id serial PRIMARY KEY,
    lop_id int NOT NULL REFERENCES public.lophoc(id) ON DELETE RESTRICT,
    sinh_vien_id int NOT NULL REFERENCES public.sinhvien(id) ON DELETE CASCADE,
    ngay_dang_ky timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT uq_lop_hoc_sinh_vien UNIQUE (lop_id, sinh_vien_id)
);
ALTER TABLE public.lophoc_sinhvien ENABLE ROW LEVEL SECURITY;
-- Revoke browser roles on first setup; preserve policies on later migrations.
DO $$
DECLARE r text;
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_policies WHERE schemaname = 'public'
                   AND tablename = 'lophoc_sinhvien') THEN
        FOREACH r IN ARRAY ARRAY['anon','authenticated'] LOOP
            IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = r) THEN
                EXECUTE format('REVOKE ALL ON public.lophoc_sinhvien FROM %I', r);
            END IF;
        END LOOP;
    END IF;
END $$;
CREATE INDEX IF NOT EXISTS idx_lop_hoc_sinh_vien_sv ON public.lophoc_sinhvien(sinh_vien_id);
INSERT INTO public.lophoc_sinhvien (lop_id, sinh_vien_id)
SELECT lop_id, id FROM public.sinhvien WHERE lop_id IS NOT NULL
ON CONFLICT (lop_id, sinh_vien_id) DO NOTHING;
COMMIT;
