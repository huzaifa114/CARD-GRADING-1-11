"""Model registry client — syncs DB ModelRegistry with MLflow model registry.

Provides operations for:
  - Registering new model versions in both DB and MLflow
  - Promoting models between stages (Staging → Production)
  - Archiving old model versions
  - Querying current production model (always returns None until explicitly promoted)

IMPORTANT: is_production remains False until client explicitly approves AI rollout.
"""
from __future__ import annotations

import logging
from typing import Optional

import mlflow
from mlflow.tracking import MlflowClient

logger = logging.getLogger(__name__)


class ModelRegistryClient:
    """Sync DB model registry with MLflow model registry.

    All operations are passive — no inference is triggered.
    is_production must be set explicitly and remains False by default.

    Args:
        tracking_uri:  MLflow tracking server URI.
        model_name:    Registered model name in MLflow.
    """

    def __init__(
        self,
        tracking_uri: str,
        model_name: str = "ags-card-grader",
    ) -> None:
        self.tracking_uri = tracking_uri
        self.model_name = model_name
        self._client = MlflowClient(tracking_uri=tracking_uri)
        logger.info(
            "model_registry_client_initialized",
            extra={"model_name": model_name, "tracking_uri": tracking_uri},
        )

    def register_model(
        self,
        run_id: str,
        artifact_path: str,
        version_description: Optional[str] = None,
    ) -> str:
        """Register a model version from a completed training run.

        Args:
            run_id:              MLflow run ID containing the model artifact.
            artifact_path:       Artifact path within the run (e.g., 'weights').
            version_description: Optional human-readable description.

        Returns:
            MLflow model version string.
        """
        model_uri = f"runs:/{run_id}/{artifact_path}"
        mv = mlflow.register_model(model_uri, self.model_name)

        if version_description:
            self._client.update_model_version(
                name=self.model_name,
                version=mv.version,
                description=version_description,
            )

        logger.info(
            "model_version_registered",
            extra={
                "model_name": self.model_name,
                "version": mv.version,
                "run_id": run_id,
            },
        )
        return mv.version  # type: ignore[no-any-return]

    def get_production_version(self) -> Optional[str]:
        """Get current production model version.

        Returns:
            Version string if a production model exists, None otherwise.
            Returns None by default — AI grading is not enabled.
        """
        try:
            versions = self._client.get_latest_versions(
                self.model_name, stages=["Production"]
            )
            if versions:
                return versions[0].version  # type: ignore[no-any-return]
        except Exception:
            pass
        return None  # Not enabled — expected in Phase 5

    def transition_to_staging(self, version: str) -> None:
        """Move a model version to Staging stage.

        Args:
            version: Model version string to promote.
        """
        self._client.transition_model_version_stage(
            name=self.model_name,
            version=version,
            stage="Staging",
            archive_existing_versions=False,
        )
        logger.info(
            "model_version_staged",
            extra={"model_name": self.model_name, "version": version},
        )

    def archive_version(self, version: str) -> None:
        """Archive a model version (remove from active stages).

        Args:
            version: Model version string to archive.
        """
        self._client.transition_model_version_stage(
            name=self.model_name,
            version=version,
            stage="Archived",
        )
        logger.info(
            "model_version_archived",
            extra={"model_name": self.model_name, "version": version},
        )

    def ensure_registered_model_exists(self) -> None:
        """Create the registered model in MLflow if it does not exist."""
        try:
            self._client.create_registered_model(
                self.model_name,
                description="AGS Card Grader — AI model registry (not yet in production)",
                tags={"platform": "ags", "ai_enabled": "false"},
            )
            logger.info(
                "registered_model_created", extra={"model_name": self.model_name}
            )
        except mlflow.exceptions.MlflowException as exc:
            if "RESOURCE_ALREADY_EXISTS" in str(exc):
                logger.debug(
                    "registered_model_exists", extra={"model_name": self.model_name}
                )
            else:
                raise
