-- Cross-system: the billing system's invoice must match the charge recomputed
-- from deduplicated usage and the contract terms (within a dollar of rounding).
-- Fails if usage is double counted (D1), attributed to the arrival month (D2),
-- or the wrong plan is applied on a changeover day (D3).
select org_id, month, plan, invoiced_usd, expected_invoice_usd
from {{ ref('fct_org_month_revenue') }}
where abs(invoiced_usd - expected_invoice_usd) > 1
