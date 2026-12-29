"""Layer and owner of each result"""

import sqlalchemy as sa
from alembic import op

revision = "0003"
down_revision = "0002"


def upgrade() -> None:
    op.add_column("run_tests", sa.Column("layer", sa.Text(), server_default="", nullable=False))
    op.add_column("run_tests", sa.Column("owner", sa.Text(), server_default="", nullable=False))


def downgrade() -> None:
    op.drop_column("run_tests", "owner")
    op.drop_column("run_tests", "layer")
