"""Serialize assignment writes with a durable employee assignment block."""
from alembic import op

revision = "0017_assignment_guard"
down_revision = "0016_employee_audit"
branch_labels = None
depends_on = None

def upgrade():
    op.execute("""
        CREATE TABLE employee_assignment_guards (
            account_id uuid NOT NULL,
            user_id uuid NOT NULL,
            blocked boolean NOT NULL DEFAULT false,
            PRIMARY KEY (account_id, user_id)
        )
    """)
    op.execute("""
        CREATE FUNCTION enforce_employee_assignment_guard() RETURNS trigger
        LANGUAGE plpgsql AS $$
        DECLARE denied boolean;
        BEGIN
            INSERT INTO employee_assignment_guards (account_id, user_id)
            VALUES (NEW.account_id, NEW.user_id)
            ON CONFLICT (account_id, user_id) DO NOTHING;
            SELECT blocked INTO STRICT denied FROM employee_assignment_guards
            WHERE account_id = NEW.account_id AND user_id = NEW.user_id
            FOR UPDATE;
            IF denied THEN
                RAISE EXCEPTION 'Employee assignments are blocked'
                    USING ERRCODE = '23514', CONSTRAINT = 'employee_assignment_blocked';
            END IF;
            RETURN NEW;
        END;
        $$
    """)
    for table in ("client_assignments", "case_assignments"):
        op.execute(f"""
            CREATE TRIGGER employee_assignment_guard
            BEFORE INSERT OR UPDATE OF account_id, user_id ON {table}
            FOR EACH ROW EXECUTE FUNCTION enforce_employee_assignment_guard()
        """)

def downgrade():
    for table in ("client_assignments", "case_assignments"):
        op.execute(f"DROP TRIGGER employee_assignment_guard ON {table}")
    op.execute("DROP FUNCTION enforce_employee_assignment_guard()")
    op.execute("DROP TABLE employee_assignment_guards")
