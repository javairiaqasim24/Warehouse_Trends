-- =====================================================================
-- Warehouse initialization: populate Dim_Date (2008-01-01 .. 2032-12-31).
-- 2008 covers the creation date of every GitHub repository.
-- Idempotent (ON CONFLICT DO NOTHING).
-- =====================================================================
INSERT INTO dw.dim_date (date_key, full_date, year, quarter, month, month_name, year_month,
                         iso_week, day_of_month, day_of_week, day_name, is_weekend)
SELECT to_char(d, 'YYYYMMDD')::int,
       d::date,
       extract(year    FROM d)::smallint,
       extract(quarter FROM d)::smallint,
       extract(month   FROM d)::smallint,
       trim(to_char(d, 'Month')),
       to_char(d, 'YYYY-MM'),
       extract(week    FROM d)::smallint,
       extract(day     FROM d)::smallint,
       extract(isodow  FROM d)::smallint,
       trim(to_char(d, 'Day')),
       extract(isodow  FROM d) IN (6, 7)
FROM generate_series(DATE '2008-01-01', DATE '2032-12-31', INTERVAL '1 day') AS g(d)
ON CONFLICT (date_key) DO NOTHING;

-- Fallback language member so every fact row has a valid language key.
INSERT INTO dw.dim_language (language_name, language_family)
VALUES ('Unknown', 'Unknown')
ON CONFLICT (language_name) DO NOTHING;
