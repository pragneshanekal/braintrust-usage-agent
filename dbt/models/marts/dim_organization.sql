select
    o.org_id,
    o.org_name,
    o.is_internal,
    s.plan                         as current_plan,
    s.annual_commit_usd            as current_annual_commit_usd,
    cast(o.created_at as date)     as signed_up_on,
    u.first_usage_month,
    u.last_usage_month
from {{ ref('stg_app__organizations') }} o
left join {{ ref('stg_billing__subscriptions') }} s
  on s.org_id = o.org_id and s.is_current
left join (
    select org_id, min(usage_month) as first_usage_month, max(usage_month) as last_usage_month
    from {{ ref('stg_events__usage') }} group by 1
) u on u.org_id = o.org_id
