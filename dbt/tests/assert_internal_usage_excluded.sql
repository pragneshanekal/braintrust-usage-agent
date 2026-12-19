select f.org_id
from {{ ref('fct_team_month') }} f
join {{ ref('dim_organization') }} o using (org_id)
where o.is_internal
