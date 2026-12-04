"""create portal manual interventions

Revision ID: d096bb50df7a
Revises: 762b76eb0ff3
Create Date: 2026-12-03 23:34:27.217231

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'd096bb50df7a'
down_revision: Union[str, Sequence[str], None] = '762b76eb0ff3'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
   op.create_table(
       "portal_manual_interventions",
       sa.Column(
           "id",
           sa.BigInteger(),
           primary_key=True,
           autoincrement=True,
       ),
       sa.Column(
           "provider",
           sa.Text(),
           nullable=False,
       ),
       sa.Column(
           "portal_hostname",
           sa.Text(),
           nullable=False,
       ),
       sa.Column(
           "session_id",
           sa.BigInteger(),
           sa.ForeignKey(
               "portal_sessions.id",
               ondelete="SET NULL",
           ),
           nullable=True,
       ),
       sa.Column(
           "reason",
           sa.Text(),
           nullable=False,
       ),
       sa.Column(
           "status",
           sa.Text(),
           nullable=False,
           server_default="pending",
       ),
       sa.Column(
           "created_at",
           sa.DateTime(timezone=True),
           nullable=False,
           server_default=sa.func.now(),
       ),
       sa.Column(
           "updated_at",
           sa.DateTime(timezone=True),
           nullable=False,
           server_default=sa.func.now(),
       ),
       sa.Column(
           "resolved_at",
           sa.DateTime(timezone=True),
           nullable=True,
       ),
       sa.Column(
           "resolved_by_user_id",
           sa.BigInteger(),
           sa.ForeignKey("app_users.id"),
           nullable=True,
       ),
       sa.CheckConstraint(
           "reason IN ("
           "'captcha_required', "
           "'mfa_required', "
           "'access_blocked', "
           "'bot_protection', "
           "'login_required', "
           "'registration_required', "
           ")",
           name="ck_portal_intervention_reason",
       ),
       sa.CheckConstraint(
           "status IN ("
           "'pending', "
           "'in_progress', "
           "'resolved', "
           "'dismissed', "
           ")",
           name="ck_portal_intervention_status",
       ),
       sa.CheckConstraint(
           "(status IN ('resolved', 'dismissed') "
           "AND resolved_at IS NOT NULL "
           "AND resolved_by_user_id IS NOT NULL) "
           "OR "
           "(status IN ('pending', 'in_progress') "
           "AND resolved_at IS NULL "
           "AND resolved_by_user_id IS NULL)",
           name="ck_portal_intervention_resolution",
       ),
   )

   op.create_index(
       "ix_portal_intervention_lookup",
       "portal_manual_interventions",
       ["provider", "portal_hostname", "status"],
   )

   op.create_index(
       "uq_portal_intervention_blocking",
       "portal_manual_interventions",
       ["provider", "portal_hostname"],
       unique=True,
       postgresql_where=sa.text(
           "status IN ('pending', 'in_progress', 'dismissed')"
       ),
   )


def downgrade() -> None:
    op.drop_index(
        "uq_portal_intervention_blocking",
        table_name="portal_manual_interventions",
    )

    op.drop_index(
        "ix_portal_intervention_lookup",
        table_name="portal_manual_interventions",
    )

    op.drop_table("portal_manual_interventions")
