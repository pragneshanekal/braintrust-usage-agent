-- S5: Orbital's Sep-2026 usage is up 40%+ on August but the invoice does not move.
with r as (
    select r.* from {{ ref('fct_org_month_revenue') }} r
    join {{ ref('dim_organization') }} o using (org_id)
    where o.org_name = 'Orbital Freight' and r.month in ('2026-08-01', '2026-09-01')
)
select * from r a join r b on a.month = '2026-08-01' and b.month = '2026-09-01'
where not (b.usage_gb > 1.4 * a.usage_gb and abs(b.invoiced_usd - a.invoiced_usd) < 1 and b.commit_used_share < 1)
