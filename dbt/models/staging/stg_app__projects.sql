select
    project_id,
    org_id,
    project_name,
    cast(created_at as timestamp) as created_at
from {{ source('raw', 'app_projects') }}
