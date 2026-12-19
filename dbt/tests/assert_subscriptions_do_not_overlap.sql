-- Guards D3. Under half-open [valid_from, valid_to) no org has two plans on the
-- same day. (Read as inclusive BETWEEN, upgrades would overlap on the
-- changeover day; scripts/check_tests_can_fail.py shows that they do.)
select a.org_id, a.subscription_id, b.subscription_id as other
from {{ ref('stg_billing__subscriptions') }} a
join {{ ref('stg_billing__subscriptions') }} b
  on a.org_id = b.org_id
 and a.subscription_id < b.subscription_id
 and a.valid_from < b.valid_to
 and b.valid_from < a.valid_to
