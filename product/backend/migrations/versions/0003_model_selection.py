"""Persist model requests separately from inference results."""
from alembic import op
import sqlalchemy as sa

revision = '0003_model_selection'
down_revision = '0002_workflows'
branch_labels = None
depends_on = None


def upgrade():
    op.add_column('inference_results', sa.Column('request_config', sa.JSON(), nullable=False, server_default='{}'))
