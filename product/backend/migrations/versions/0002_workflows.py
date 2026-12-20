"""Product persons, sessions, measurements, sample library and inference history."""
from alembic import op
import sqlalchemy as sa

revision = "0002_workflows"
down_revision = "0001_foundation"
branch_labels = depends_on = None


def upgrade():
    op.create_table("persons", sa.Column("id",sa.String(36),primary_key=True),
        sa.Column("owner_id",sa.String(36),sa.ForeignKey("users.id"),nullable=False),
        sa.Column("display_name",sa.String(100),nullable=False),sa.Column("code",sa.String(50),unique=True,nullable=False),
        sa.Column("consent",sa.Boolean(),nullable=False),sa.Column("status",sa.String(16),nullable=False),sa.Column("created_at",sa.Integer(),nullable=False))
    op.create_index("ix_persons_owner_id","persons",["owner_id"])
    op.create_table("device_sessions",sa.Column("id",sa.String(36),primary_key=True),
        sa.Column("mode",sa.String(16),nullable=False),sa.Column("path",sa.Text(),nullable=False),
        sa.Column("status",sa.String(20),nullable=False),sa.Column("details",sa.JSON(),nullable=False),sa.Column("created_at",sa.Integer(),nullable=False))
    op.create_table("measurements",sa.Column("id",sa.String(36),primary_key=True),
        sa.Column("owner_id",sa.String(36),sa.ForeignKey("users.id"),nullable=False),
        sa.Column("person_id",sa.String(36),sa.ForeignKey("persons.id")),
        sa.Column("session_id",sa.String(36),sa.ForeignKey("device_sessions.id")),
        sa.Column("trial_uuid",sa.String(36),unique=True),sa.Column("station_slot",sa.Integer(),unique=True),
        sa.Column("purpose",sa.String(24),nullable=False),sa.Column("status",sa.String(24),nullable=False),
        sa.Column("draft_name",sa.String(100),nullable=False),sa.Column("auto_name",sa.String(100),nullable=False),
        sa.Column("idempotency_key",sa.String(100),nullable=False),sa.Column("config",sa.JSON(),nullable=False),
        sa.Column("error",sa.Text()),sa.Column("cancel_requested",sa.Boolean(),nullable=False),
        sa.Column("created_at",sa.Integer(),nullable=False),sa.Column("ended_at",sa.Integer()),sa.UniqueConstraint("owner_id","idempotency_key"))
    op.create_index("ix_measurements_owner_id","measurements",["owner_id"])
    op.create_table("odor_samples",sa.Column("id",sa.String(36),primary_key=True),
        sa.Column("measurement_id",sa.String(36),sa.ForeignKey("measurements.id"),unique=True,nullable=False),
        sa.Column("owner_id",sa.String(36),sa.ForeignKey("users.id"),nullable=False),
        sa.Column("reference_person_id",sa.String(36),sa.ForeignKey("persons.id")),
        sa.Column("reference_status",sa.String(20),nullable=False),sa.Column("display_name",sa.String(100),nullable=False),
        sa.Column("mode",sa.String(16),nullable=False),sa.Column("folder",sa.Text(),nullable=False),
        sa.Column("raw_sha256",sa.String(64),nullable=False),sa.Column("process_status",sa.String(16),nullable=False),
        sa.Column("finalized",sa.Boolean(),nullable=False),sa.Column("qc",sa.JSON(),nullable=False),sa.Column("created_at",sa.Integer(),nullable=False))
    op.create_index("ix_odor_samples_owner_id","odor_samples",["owner_id"])
    op.create_table("inference_results",sa.Column("id",sa.String(36),primary_key=True),
        sa.Column("sample_id",sa.String(36),sa.ForeignKey("odor_samples.id"),nullable=False),
        sa.Column("requested_by",sa.String(36),sa.ForeignKey("users.id"),nullable=False),
        sa.Column("task",sa.String(24),nullable=False),sa.Column("target_person_id",sa.String(36),sa.ForeignKey("persons.id")),
        sa.Column("idempotency_key",sa.String(100),nullable=False),sa.Column("status",sa.String(32),nullable=False),
        sa.Column("synthetic",sa.Boolean(),nullable=False),sa.Column("payload",sa.JSON(),nullable=False),
        sa.Column("created_at",sa.Integer(),nullable=False),sa.Column("finished_at",sa.Integer()),sa.UniqueConstraint("requested_by","idempotency_key"))
    op.create_index("ix_inference_results_sample_id","inference_results",["sample_id"])


def downgrade():
    for name in ("inference_results","odor_samples","measurements","device_sessions","persons"):
        op.drop_table(name)
