select
    invoice_line_id,
    invoice_id,
    org_id,
    cast(invoice_month as date)   as invoice_month,
    line_type,
    cast(quantity as double)      as quantity,
    cast(amount_usd as double)    as amount_usd
from {{ source('raw', 'billing_invoice_lines') }}
