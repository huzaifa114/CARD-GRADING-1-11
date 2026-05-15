"""MLflow tracking client wrapper for AGS platform.

Provides a clean interface over the mlflow SDK for:
  - Starting and ending training runs
  - Logging metrics, parameters, and artifacts
  - Tagging runs with AGS-specific metadata

All operations are passive logging — no inference is triggered.
"""
from __future__ import annotations

import logging
from collections.abc import Generator
from contextlib import contextmanager
from typing import Any, Optional

import mlflow

logger = logging.getLogger(__name__)


class AgsMLflowClient:
    """High-level MLflow client for AGS platform experiment tracking.

    Args:
        tracking_uri: MLflow tracking server URI.
        default_experiment: Default experiment name to use.
    """

    def __init__(
        self,
        tracking_uri: str,
        default_experiment: str = "ags-card-grader",
    ) -> None:
        self.tracking_uri = tracking_uri
        self.default_experiment = default_experiment
        mlflow.set_tracking_uri(tracking_uri)
        logger.info("mlflow_client_initialized", extra={"tracking_uri": tracking_uri})

    def set_experiment(self, name: str) -> str:
        """Ensure experiment exists and return its ID.

        Args:
            name: Experiment name.

        Returns:
            MLflow experiment ID string.
        """
        exp = mlflow.set_experiment(name)
        return exp.experiment_id  # type: ignore[no-any-return]

    @contextmanager
    def start_run(
        self,
        run_name: Optional[str] = None,
        experiment_name: Optional[str] = None,
        tags: Optional[dict[str, str]] = None,
    ) -> Generator[mlflow.ActiveRun, None, None]:
        """Context manager that starts a MLflow run and ends it on exit.

        Args:
            run_name:        Human-readable name for the run.
            experiment_name: Experiment to log under (uses default if None).
            tags:            Dict of string tags to attach to the run.

        Yields:
            mlflow.ActiveRun context.
        """
        exp_name = experiment_name or self.default_experiment
        self.set_experiment(exp_name)

        ags_tags = {"platform": "ags", "phase": "5", **(tags or {})}

        with mlflow.start_run(run_name=run_name, tags=ags_tags) as run:
            logger.info(
                "mlflow_run_started",
                extra={"run_id": run.info.run_id, "experiment": exp_name},
            )
            yield run
            logger.info(
                "mlflow_run_ended",
                extra={"run_id": run.info.run_id},
            )

    def log_metrics(self, metrics: dict[str, float], step: Optional[int] = None) -> None:
        """Log a dictionary of metrics to the active run.

        Args:
            metrics: Dict of metric_name → float value.
            step:    Optional training step number.
        """
        mlflow.log_metrics(metrics, step=step)

    def log_params(self, params: dict[str, Any]) -> None:
        """Log a dictionary of parameters to the active run.

        Args:
            params: Dict of param_name → value.
        """
        # Convert all values to strings for MLflow compatibility
        str_params = {k: str(v) for k, v in params.items()}
        mlflow.log_params(str_params)

    def log_artifact(self, local_path: str, artifact_path: Optional[str] = None) -> None:
        """Log a local file as an artifact in the active run.

        Args:
            local_path:    Path to local file to upload.
            artifact_path: Optional subdirectory within the artifact store.
        """
        mlflow.log_artifact(local_path, artifact_path=artifact_path)

    def set_tag(self, key: str, value: str) -> None:
        """Set a single tag on the active run."""
        mlflow.set_tag(key, value)

    def get_run(self, run_id: str) -> mlflow.entities.Run:
        """Fetch a completed run by ID.

        Args:
            run_id: MLflow run UUID string.

        Returns:
            mlflow.entities.Run object.
        """
        client = mlflow.tracking.MlflowClient(tracking_uri=self.tracking_uri)
        return client.get_run(run_id)

    def list_runs(
        self,
        experiment_name: Optional[str] = None,
        max_results: int = 50,
    ) -> list[mlflow.entities.Run]:
        """List recent runs for an experiment.

        Args:
            experiment_name: Experiment to query (uses default if None).
            max_results:     Maximum number of runs to return.

        Returns:
            List of mlflow.entities.Run objects.
        """
        exp_name = experiment_name or self.default_experiment
        exp = mlflow.get_experiment_by_name(exp_name)
        if exp is None:
            return []
        return mlflow.search_runs(  # type: ignore[no-any-return]
            experiment_ids=[exp.experiment_id],
            max_results=max_results,
            output_format="list",
        )
