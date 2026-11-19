"""PostgreSQL triggers that make audit_logs append-only.

The initial Alembic migration and the test fixtures both use these statements.
"""

AUDIT_APPEND_ONLY_SQL = [
    """
    CREATE OR REPLACE FUNCTION medsecure_prevent_audit_modification() RETURNS trigger AS $$
    BEGIN
        RAISE EXCEPTION 'audit_logs is append-only: % is not permitted', TG_OP
            USING ERRCODE = 'insufficient_privilege';
    END;
    $$ LANGUAGE plpgsql;
    """,
    "DROP TRIGGER IF EXISTS audit_logs_no_update_delete ON audit_logs;",
    """
    CREATE TRIGGER audit_logs_no_update_delete
        BEFORE UPDATE OR DELETE ON audit_logs
        FOR EACH ROW EXECUTE FUNCTION medsecure_prevent_audit_modification();
    """,
    "DROP TRIGGER IF EXISTS audit_logs_no_truncate ON audit_logs;",
    """
    CREATE TRIGGER audit_logs_no_truncate
        BEFORE TRUNCATE ON audit_logs
        FOR EACH STATEMENT EXECUTE FUNCTION medsecure_prevent_audit_modification();
    """,
]

AUDIT_APPEND_ONLY_DOWNGRADE_SQL = [
    "DROP TRIGGER IF EXISTS audit_logs_no_truncate ON audit_logs;",
    "DROP TRIGGER IF EXISTS audit_logs_no_update_delete ON audit_logs;",
    "DROP FUNCTION IF EXISTS medsecure_prevent_audit_modification();",
]
