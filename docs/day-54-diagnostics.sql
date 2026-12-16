\set ON_ERROR_STOP on
BEGIN READ ONLY;
SET LOCAL statement_timeout = '5s';

-- Pending work aged at least 2 minutes since creation, or already overdue.
WITH pending AS (
    SELECT id, job_attempts, job_lease_until, job_deadline,
           CASE
               WHEN pg_input_is_valid(record->>'created_at', 'timestamp with time zone')
               THEN (record->>'created_at')::timestamptz
           END AS created_at
    FROM agent_runs
    WHERE tenant_id = :'tenant' AND job_pending
)
SELECT id AS run_id, job_attempts, created_at,
       statement_timestamp() - created_at AS age_since_creation,
       job_lease_until, job_deadline,
       CASE
           WHEN job_deadline <= statement_timestamp() THEN 'deadline_expired'
           WHEN job_lease_until <= statement_timestamp() THEN 'lease_expired'
           WHEN job_lease_until IS NULL THEN 'waiting_for_lease'
           ELSE 'leased'
       END AS queue_state
FROM pending
WHERE created_at <= statement_timestamp() - interval '2 minutes'
   OR job_deadline <= statement_timestamp()
ORDER BY job_deadline ASC NULLS LAST, created_at ASC NULLS LAST, id
LIMIT 50;

-- Suspected duplicates for operator review using the last 24 hours of tickets.
-- The key is a heuristic across separate approvals and is not a write constraint.
WITH recent AS (
    SELECT id, workspace_id, lower(btrim(title)) AS title_key
    FROM tickets
    WHERE tenant_id = :'tenant'
      AND created_at >= statement_timestamp() - interval '24 hours'
), suspected AS (
    SELECT workspace_id, title_key, count(*) AS ticket_count,
           min(id::text)::uuid AS sample_ticket_id
    FROM recent
    GROUP BY workspace_id, title_key
    HAVING count(*) > 1
    ORDER BY ticket_count DESC, workspace_id, title_key
    LIMIT 50
)
SELECT workspace_id, ticket_count, sample_ticket_id
FROM suspected
ORDER BY ticket_count DESC, workspace_id, sample_ticket_id;

-- Integrity invariant. A healthy migrated database returns zero groups.
SELECT count(*) AS duplicate_action_key_groups
FROM (
    SELECT idempotency_key
    FROM action_executions
    WHERE tenant_id = :'tenant'
    GROUP BY idempotency_key
    HAVING count(*) > 1
) AS conflicts;

COMMIT;
