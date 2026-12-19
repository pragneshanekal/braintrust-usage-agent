-- Guards the subscription join in fct_org_month_revenue against fan-out.
select org_id, month, count(*) as n
from {{ ref('fct_org_month_revenue') }}
group by 1, 2
having count(*) > 1
