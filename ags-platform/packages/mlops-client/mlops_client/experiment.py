"""MLflow experiment lifecycle management for AGS platform.

Provides:
  - Experiment creation with AGS-standard tags
  - Experiment metadata retrieval
  - Run comparison utilities

No inference is triggered by this module.
"""
from __future__ import annotations

import logging
from typing import Any, Optional

import mlflow
from mlflow.tracking import MlflowClient

logger = logging.getLogger(__name__)


class ExperimentManager:
    """Manages MLflow experiment lifecycle for AGS training runs.

    Args:
        tracking_uri: MLflow tracking server URI.
    """

    def __init__(self, tracking_uri: str) -> None:
        self.tracking_uri = tracking_uri
        mlflow.set_tracking_uri(tracking_uri)
        self._client = MlflowClient(tracking_uri=tracking_uri)

    def get_or_create_experiment(
        self,
        name: str,
        tags: Optional[dict[str, str]] = None,
    ) -> str:
        """Get existing experiment ID or create a new one.

        Args:
            name: Experiment name.
            tags: Optional tags to set on creation.

        Returns:
            MLflow experiment ID string.
        """
        exp = mlflow.get_experiment_by_name(name)
        if exp is not None:
            return exp.experiment_id  # type: ignore[no-any-return]

        ags_tags = {
            "platform": "ags",
            "managed_by": "dataset_manager",
            **(tags or {}),
        }
        exp_id = mlflow.create_experiment(name, tags=ags_tags)
        logger.info(
            "experiment_created",
            extra={"name": name, "experiment_id": exp_id},
        )
        return exp_id  # type: ignore[no-any-return]

    def get_experiment_metadata(self, name: str) -> Optional[dict[str, Any]]:
        """Fetch experiment metadata by name.

        Args:
            name: Experiment name.

        Returns:
            Dict with experiment metadata, or None if not found.
        """
        exp = mlflow.get_experiment_by_name(name)
        if exp is None:
            return None
        return {
            "experiment_id": exp.experiment_id,
            "name": exp.name,
            "artifact_location": exp.artifact_location,
            "lifecycle_stage": exp.lifecycle_stage,
            "tags": dict(exp.tags),
        }

    def get_best_run(
        self,
        experiment_name: str,
        metric: str = "val_map50",
        ascending: bool = False,
    ) -> Optional[dict[str, Any]]:
        """Find the best run in an experiment by a given metric.

        Args:
            experiment_name: Experiment to search.
            metric:          Metric name to rank by.
            ascending:       If True, lower is better (e.g., loss).

        Returns:
            Dict with run info and metrics, or None if no runs found.
        """
        exp = mlflow.get_experiment_by_name(experiment_name)
        if exp is None:
            return None

        order = "ASC" if ascending else "DESC"
        runs = mlflow.search_runs(
            experiment_ids=[exp.experiment_id],
            order_by=[f"metrics.{metric} {order}"],
            max_results=1,
            output_format="list",
        )
        if not runs:
            return None

        best = runs[0]
        return {
            "run_id": best.info.run_id,
            "run_name": best.info.run_name,
            "status": best.info.status,
            "metrics": dict(best.data.metrics),
            "params": dict(best.data.params),
            "tags": dict(best.data.tags),
        }

    def delete_experiment(self, name: str) -> bool:
        """Soft-delete an experiment by name.

        Args:
            name: Experiment name.

        Returns:
            True if deleted, False if not found.
        """
        exp = mlflow.get_experiment_by_name(name)
        if exp is None:
            return False
        self._client.delete_experiment(exp.experiment_id)
        logger.info("experiment_deleted", extra={"name": name})
        return True
