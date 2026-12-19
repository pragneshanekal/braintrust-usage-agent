-- Grain: org x month, for every month a subscription is in force on the last
-- day of the month (the billing system's rule). Internal orgs excluded.
-- Two different numbers live here on purpose:
--   invoiced_usd           what the billing system charged
--   consumption_value_usd  what the usage was worth at the contract rate
-- On an enterprise commit, consumption draws the commit down; invoiced stays
-- at the installment until cumulative consumption in the contract year
-- passes the commit.
with months as (
    select cast(m.month as date) as month
    from range(date '{{ var("window_start") }}', date '{{ var("window_end") }}' + interval 1 day, interval 1 month) m(month)
),
sub_month as (
    select
        s.org_id, m.month, s.subscription_id, s.plan, s.valid_from,
        s.annual_commit_usd, s.rate_per_gb_usd
    from months m
    join {{ ref('stg_billing__subscriptions') }} s
      on s.valid_from <= last_day(m.month) and last_day(m.month) < s.valid_to
    join {{ ref('stg_app__organizations') }} o on o.org_id = s.org_id
    where not o.is_internal
),
usage as (
    select org_id, usage_month as month, total_gb from {{ ref('fct_org_month') }}
),
inv as (
    select
        org_id, invoice_month as month,
        sum(amount_usd)                                                   as invoiced_usd,
        sum(amount_usd) filter (where line_type in ('platform_fee', 'commit_installment')) as invoiced_base_usd,
        sum(amount_usd) filter (where line_type in ('overage_gb', 'commit_overage'))       as invoiced_overage_usd
    from {{ ref('stg_billing__invoice_lines') }}
    group by 1, 2
),
base as (
    select
        sm.*,
        coalesce(u.total_gb, 0) as usage_gb,
        -- contract years run from the subscription start month
        floor(datediff('month', date_trunc('month', sm.valid_from), sm.month) / 12) as contract_year,
        case when sm.plan = 'enterprise' then coalesce(u.total_gb, 0) * sm.rate_per_gb_usd end as consumption_value_usd
    from sub_month sm
    left join usage u using (org_id, month)
),
ytd as (
    select
        *,
        sum(consumption_value_usd) over (
            partition by subscription_id, contract_year order by month
            rows between unbounded preceding and current row) as contract_ytd_consumption_usd,
        count(*) over (
            partition by subscription_id, contract_year order by month
            rows between unbounded preceding and current row) as months_into_contract_year
    from base
)
select
    y.org_id,
    y.month,
    y.plan,
    y.usage_gb,
    y.annual_commit_usd,
    y.rate_per_gb_usd,
    y.consumption_value_usd,
    y.contract_ytd_consumption_usd,
    case when y.plan = 'enterprise' and y.annual_commit_usd > 0
         then y.contract_ytd_consumption_usd / y.annual_commit_usd end          as commit_used_share,
    case when y.plan = 'enterprise' and y.annual_commit_usd > 0
         then greatest(0, y.contract_ytd_consumption_usd / y.months_into_contract_year * 12 - y.annual_commit_usd)
    end                                                                          as projected_overage_usd,
    case
        when y.plan = 'pro' then {{ var('pro_platform_fee_usd') }}
            + greatest(0, y.usage_gb - {{ var('pro_included_gb') }}) * {{ var('pro_overage_usd_per_gb') }}
        when y.plan = 'enterprise' then round(y.annual_commit_usd / 12, 2)
            + greatest(0, y.contract_ytd_consumption_usd
                          - greatest(coalesce(y.contract_ytd_consumption_usd - y.consumption_value_usd, 0), y.annual_commit_usd))
        else 0
    end                                                                          as expected_invoice_usd,
    coalesce(i.invoiced_usd, 0)                                                  as invoiced_usd,
    coalesce(i.invoiced_base_usd, 0)                                             as invoiced_base_usd,
    coalesce(i.invoiced_overage_usd, 0)                                          as invoiced_overage_usd
from ytd y
left join inv i using (org_id, month)
