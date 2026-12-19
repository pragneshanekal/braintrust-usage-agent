select
    org_id,
    org_name,
    cast(created_at as timestamp)  as created_at,
    cast(is_internal as boolean)   as is_internal
from {{ source('raw', 'app_organizations') }}
