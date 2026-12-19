select
    user_id,
    org_id,
    email,
    cast(created_at as timestamp) as created_at
from {{ source('raw', 'app_users') }}
