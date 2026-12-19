-- ended_on is EXCLUSIVE: on a plan change the billing system writes the old
-- row's ended_on equal to the new row's started_on. Joining with BETWEEN
-- matches both rows on that day; use valid_from <= d and d < valid_to.
select
    subscription_id,
    org_id,
    plan,
    cast(started_on as date)                                       as valid_from,
    coalesce(cast(nullif(ended_on, '') as date), date '9999-12-31') as valid_to,
    nullif(ended_on, '') is null                                   as is_current,
    cast(annual_commit_usd as double)                              as annual_commit_usd,
    cast(rate_per_gb_usd as double)                                as rate_per_gb_usd
from {{ source('raw', 'billing_subscriptions') }}
