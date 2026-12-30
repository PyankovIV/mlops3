INSERT INTO assistant.users (user_id, tenant_id, role)
VALUES
    ('alice', 'aurora', 'user'),
    ('anton', 'aurora', 'user'),
    ('olga',  'aurora', 'operator'),
    ('boris', 'borealis', 'user')
ON CONFLICT (user_id) DO NOTHING;