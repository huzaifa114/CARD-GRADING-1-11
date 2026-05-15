"""Phase 5 — AI Preparation & Dataset Architecture Schema Migration.

Adds:
  - dataset_samples        (per-image lineage: raw→aligned→grading→annotation)
  - inference_jobs         (async inference tracking stub — not_enabled by default)
  - heatmap_metadata       (heatmap reference metadata — no production viz yet)

Extends:
  - datasets               (org_id, description, format, split_config_json, qa_status, lineage_json)
  - model_registry         (framework, input_shape_json, class_names_json, training_run_id, archived_at)
  - training_runs          (org_id, experiment_name, mlflow_experiment_id, hyperparams_json,
                            artifact_s3_uri)
  - ai_detections          (inference_job_id, defect_type, segmentation_mask_s3_uri)
  - grading_results        (is_ai_graded server_default changed to false — was incorrectly true)

RLS applied to all new org-isolated tables.
"""
from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0002_phase5_ai_schema"
down_revision = "0001_initial_schema"
branch_labels = None
depends_on = None

# New tables that require RLS (all have org_id)
_NEW_RLS_TABLES = [
    "dataset_samples",
    "inference_jobs",
    "heatmap_metadata",
]


def upgrade() -> None:
    # ── 1. Extend: datasets ────────────────────────────────────────────────────
    op.add_column("datasets", sa.Column(
        "org_id", postgresql.UUID(as_uuid=True),
        sa.ForeignKey("organizations.id", ondelete="CASCADE"),
        nullable=True,
    ))
    op.add_column("datasets", sa.Column("description", sa.Text, nullable=True))
    op.add_column("datasets", sa.Column("format", sa.String(50), nullable=True))
    op.add_column("datasets", sa.Column(
        "split_config_json", postgresql.JSONB, nullable=True
    ))
    op.add_column("datasets", sa.Column(
        "qa_status", sa.String(50), nullable=False, server_default="pending"
    ))
    op.add_column("datasets", sa.Column("lineage_json", postgresql.JSONB, nullable=True))
    op.create_index("ix_datasets_org_id", "datasets", ["org_id"])

    # ── 2. Extend: model_registry ──────────────────────────────────────────────
    op.add_column("model_registry", sa.Column("framework", sa.String(50), nullable=True))
    op.add_column("model_registry", sa.Column(
        "input_shape_json", postgresql.JSONB, nullable=True
    ))
    op.add_column("model_registry", sa.Column(
        "class_names_json", postgresql.JSONB, nullable=True
    ))
    op.add_column("model_registry", sa.Column(
        "training_run_id", postgresql.UUID(as_uuid=True),
        sa.ForeignKey("training_runs.id", ondelete="SET NULL"),
        nullable=True,
    ))
    op.add_column("model_registry", sa.Column(
        "archived_at", sa.DateTime(timezone=True), nullable=True
    ))
    op.create_index("ix_model_registry_training_run_id", "model_registry", ["training_run_id"])

    # ── 3. Extend: training_runs ───────────────────────────────────────────────
    op.add_column("training_runs", sa.Column(
        "org_id", postgresql.UUID(as_uuid=True),
        sa.ForeignKey("organizations.id", ondelete="SET NULL"),
        nullable=True,
    ))
    op.add_column("training_runs", sa.Column("experiment_name", sa.String(255), nullable=True))
    op.add_column("training_runs", sa.Column(
        "mlflow_experiment_id", sa.String(255), nullable=True
    ))
    op.add_column("training_runs", sa.Column(
        "hyperparams_json", postgresql.JSONB, nullable=True
    ))
    op.add_column("training_runs", sa.Column("artifact_s3_uri", sa.Text, nullable=True))
    op.create_index("ix_training_runs_org_id", "training_runs", ["org_id"])

    # ── 4. Extend: ai_detections ───────────────────────────────────────────────
    op.add_column("ai_detections", sa.Column(
        "inference_job_id", postgresql.UUID(as_uuid=True),
        nullable=True,
    ))
    op.add_column("ai_detections", sa.Column("defect_type", sa.String(50), nullable=True))
    op.add_column("ai_detections", sa.Column(
        "segmentation_mask_s3_uri", sa.Text, nullable=True
    ))
    op.create_index("ix_ai_detections_inference_job_id", "ai_detections", ["inference_job_id"])
    op.create_index("ix_ai_detections_org_id", "ai_detections", ["org_id"])

    # ── 5. Fix: grading_results.is_ai_graded server_default → false ──────────
    op.alter_column(
        "grading_results", "is_ai_graded",
        server_default=sa.text("false"),
        existing_type=sa.Boolean(),
        existing_nullable=False,
    )

    # ── 6. New: dataset_samples ────────────────────────────────────────────────
    op.create_table(
        "dataset_samples",
        sa.Column(
            "id", postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"), primary_key=True,
        ),
        sa.Column(
            "dataset_id", postgresql.UUID(as_uuid=True),
            sa.ForeignKey("datasets.id", ondelete="SET NULL"), nullable=True,
        ),
        sa.Column(
            "scan_id", postgresql.UUID(as_uuid=True),
            sa.ForeignKey("scans.id", ondelete="SET NULL"), nullable=True,
        ),
        sa.Column(
            "org_id", postgresql.UUID(as_uuid=True),
            sa.ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False,
        ),
        sa.Column("raw_s3_uri", sa.Text, nullable=True),
        sa.Column("aligned_s3_uri", sa.Text, nullable=True),
        sa.Column("annotation_s3_uri", sa.Text, nullable=True),
        sa.Column("split", sa.String(20), nullable=True),
        sa.Column("qa_status", sa.String(50), nullable=False, server_default="pending"),
        sa.Column("duplicate_hash", sa.String(64), nullable=True),
        sa.Column("grading_ver", sa.String(50), nullable=True),
        sa.Column("preprocessing_ver", sa.String(50), nullable=True),
        sa.Column("metadata_json", postgresql.JSONB, nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True),
            server_default=sa.func.now(), nullable=False,
        ),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index("ix_dataset_samples_org_id", "dataset_samples", ["org_id"])
    op.create_index("ix_dataset_samples_scan_id", "dataset_samples", ["scan_id"])
    op.create_index("ix_dataset_samples_dataset_id", "dataset_samples", ["dataset_id"])
    op.create_index("ix_dataset_samples_duplicate_hash", "dataset_samples", ["duplicate_hash"])

    # ── 7. New: inference_jobs ─────────────────────────────────────────────────
    op.create_table(
        "inference_jobs",
        sa.Column(
            "id", postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"), primary_key=True,
        ),
        sa.Column(
            "scan_id", postgresql.UUID(as_uuid=True),
            sa.ForeignKey("scans.id", ondelete="CASCADE"), nullable=False,
        ),
        sa.Column(
            "org_id", postgresql.UUID(as_uuid=True),
            sa.ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False,
        ),
        sa.Column(
            "model_version_id", postgresql.UUID(as_uuid=True),
            sa.ForeignKey("model_registry.id", ondelete="SET NULL"), nullable=True,
        ),
        sa.Column("status", sa.String(50), nullable=False, server_default="not_enabled"),
        sa.Column("queue_name", sa.String(100), nullable=True),
        sa.Column("celery_task_id", sa.String(255), nullable=True),
        sa.Column("result_json", postgresql.JSONB, nullable=True),
        sa.Column("error_message", sa.Text, nullable=True),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True),
            server_default=sa.func.now(), nullable=False,
        ),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index("ix_inference_jobs_scan_id", "inference_jobs", ["scan_id"])
    op.create_index("ix_inference_jobs_org_id", "inference_jobs", ["org_id"])
    op.create_index("ix_inference_jobs_status", "inference_jobs", ["status"])

    # ── 8. New: heatmap_metadata ───────────────────────────────────────────────
    op.create_table(
        "heatmap_metadata",
        sa.Column(
            "id", postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"), primary_key=True,
        ),
        sa.Column(
            "scan_id", postgresql.UUID(as_uuid=True),
            sa.ForeignKey("scans.id", ondelete="CASCADE"), nullable=False,
        ),
        sa.Column(
            "org_id", postgresql.UUID(as_uuid=True),
            sa.ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False,
        ),
        sa.Column("heatmap_type", sa.String(50), nullable=False),
        sa.Column("s3_uri", sa.Text, nullable=True),
        sa.Column("model_version", sa.String(50), nullable=True),
        sa.Column("defect_count", sa.Integer, nullable=True),
        sa.Column("metadata_json", postgresql.JSONB, nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True),
            server_default=sa.func.now(), nullable=False,
        ),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index("ix_heatmap_metadata_scan_id", "heatmap_metadata", ["scan_id"])
    op.create_index("ix_heatmap_metadata_org_id", "heatmap_metadata", ["org_id"])

    # ── 11. RLS for all new org-isolated tables ────────────────────────────────
    for table in _NEW_RLS_TABLES:
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(
            f"CREATE POLICY tenant_isolation ON {table} "
            f"USING ("
            f"  current_setting('app.current_org_id', true) IS NOT NULL "
            f"  AND org_id = current_setting('app.current_org_id', true)::uuid"
            f")"
        )
        op.execute(
            f"CREATE POLICY super_admin_bypass ON {table} "
            f"USING (current_user = 'ags_internal_svc')"
        )


def downgrade() -> None:
    # Drop RLS first
    for table in _NEW_RLS_TABLES:
        op.execute(f"DROP POLICY IF EXISTS tenant_isolation ON {table}")
        op.execute(f"DROP POLICY IF EXISTS super_admin_bypass ON {table}")
        op.execute(f"ALTER TABLE {table} DISABLE ROW LEVEL SECURITY")

    # Drop indexes
    for idx in [
        "ix_heatmap_metadata_org_id", "ix_heatmap_metadata_scan_id",
        "ix_inference_jobs_status", "ix_inference_jobs_org_id", "ix_inference_jobs_scan_id",
        "ix_dataset_samples_duplicate_hash", "ix_dataset_samples_dataset_id",
        "ix_dataset_samples_scan_id", "ix_dataset_samples_org_id",
        "ix_ai_detections_org_id", "ix_ai_detections_inference_job_id",
        "ix_training_runs_org_id",
        "ix_model_registry_training_run_id",
        "ix_datasets_org_id",
    ]:
        op.execute(f"DROP INDEX IF EXISTS {idx}")

    for table in [
        "heatmap_metadata", "inference_jobs", "dataset_samples",
    ]:
        op.drop_table(table)

    # Revert column additions
    op.drop_column("ai_detections", "segmentation_mask_s3_uri")
    op.drop_column("ai_detections", "defect_type")
    op.drop_column("ai_detections", "inference_job_id")

    op.drop_column("training_runs", "artifact_s3_uri")
    op.drop_column("training_runs", "hyperparams_json")
    op.drop_column("training_runs", "mlflow_experiment_id")
    op.drop_column("training_runs", "experiment_name")
    op.drop_column("training_runs", "org_id")

    op.drop_column("model_registry", "archived_at")
    op.drop_column("model_registry", "training_run_id")
    op.drop_column("model_registry", "class_names_json")
    op.drop_column("model_registry", "input_shape_json")
    op.drop_column("model_registry", "framework")

    op.drop_column("datasets", "lineage_json")
    op.drop_column("datasets", "qa_status")
    op.drop_column("datasets", "split_config_json")
    op.drop_column("datasets", "format")
    op.drop_column("datasets", "description")
    op.drop_column("datasets", "org_id")

    # Revert is_ai_graded default back to true (original)
    op.alter_column(
        "grading_results", "is_ai_graded",
        server_default=sa.text("true"),
        existing_type=sa.Boolean(),
        existing_nullable=False,
    )
