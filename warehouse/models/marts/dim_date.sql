{{ config(materialized='table') }}

select
    cast(day as date) as date_day,
    extract(isoyear from day)::int as iso_year,
    extract(week from day)::int as iso_week,
    extract(month from day)::int as month_number,
    to_char(day, 'YYYY-MM') as month_label
from generate_series(date '2026-01-01', date '2026-04-30', interval '1 day') as day
