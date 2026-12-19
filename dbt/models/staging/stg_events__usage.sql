-- The pipeline is at-least-once: a re-delivered event keeps its event_id and
-- gets a later received_at. Keep the first delivery.
-- Usage is attributed to the month of event_ts (when the work happened), not
-- received_at, so a late event restates its own month instead of inflating
-- the next one.
with typed as (
    select
        event_id,
        org_id,
        project_id,
        nullif(user_id, '')                         as user_id,
        event_type,
        source,
        cast(processed_bytes as bigint)             as processed_bytes,
        cast(span_count as integer)                 as span_count,
        cast(score_count as integer)                as score_count,
        cast(event_ts as timestamp)                 as event_ts,
        cast(received_at as timestamp)              as received_at
    from {{ source('raw', 'events_usage') }}
),
deduped as (
    select *
    from typed
    qualify row_number() over (partition by event_id order by received_at) = 1
)
select
    event_id,
    org_id,
    project_id,
    user_id,
    event_type,
    source,
    -- automated = sent with an API key and no user (CI pipelines, scheduled jobs)
    user_id is null                                         as is_automated,
    processed_bytes,
    processed_bytes / 1e9                                   as processed_gb,  -- decimal GB (10^9 bytes), as billed
    span_count,
    score_count,
    event_ts,
    received_at,
    cast(date_trunc('month', event_ts) as date)             as usage_month,
    received_at > last_day(event_ts) + interval ({{ var('late_event_grace_days') }}) day
                                                            as arrived_after_close
from deduped
