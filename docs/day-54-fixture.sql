-- Synthetic data for a fresh, disposable Day 54 database only.
BEGIN;
INSERT INTO agent_runs (id, tenant_id, user_id, owner_context, input, record, job_pending, job_deadline)
VALUES
('54000000-0000-0000-0000-000000000001','day54','test','{}','{}',jsonb_build_object('created_at',statement_timestamp()-interval '5 minutes'),true,NULL),
('54000000-0000-0000-0000-000000000002','day54','test','{}','{}','{"created_at":"bad timestamp"}',true,statement_timestamp()-interval '1 minute'),
('54000000-0000-0000-0000-000000000003','day54','test','{}','{}',jsonb_build_object('created_at',statement_timestamp()-interval '5 minutes'),false,NULL),
('54000000-0000-0000-0000-000000000004','day54-other','test','{}','{}',jsonb_build_object('created_at',statement_timestamp()-interval '5 minutes'),true,NULL),
('54000000-0000-0000-0000-000000000005','day54','test','{}','{}',jsonb_build_object('created_at',statement_timestamp()),true,NULL);

INSERT INTO tickets (id, tenant_id, workspace_id, title, description, status, created_by, created_at)
VALUES
('54000000-0000-0000-0000-000000000011','day54','ws-test','429 Support','synthetic','open','test',statement_timestamp()),
('54000000-0000-0000-0000-000000000012','day54','ws-test',' 429 support ','synthetic','closed','test',statement_timestamp()),
('54000000-0000-0000-0000-000000000013','day54','ws-test','429 support','synthetic','open','test',statement_timestamp()-interval '25 hours'),
('54000000-0000-0000-0000-000000000014','day54-other','ws-test','429 support','synthetic','open','test',statement_timestamp()),
('54000000-0000-0000-0000-000000000015','day54','ws-other','429 support','synthetic','open','test',statement_timestamp());

INSERT INTO approvals (id, run_id, tenant_id, requested_by, action, params, status, ticket_id)
VALUES ('54000000-0000-0000-0000-000000000021','54000000-0000-0000-0000-000000000003','day54','test','create_ticket','{}','executed','54000000-0000-0000-0000-000000000011');
INSERT INTO action_executions (approval_id, tenant_id, idempotency_key, payload_digest, ticket_id, result)
VALUES ('54000000-0000-0000-0000-000000000021','day54','day54-key','fixture','54000000-0000-0000-0000-000000000011','{}');
COMMIT;
