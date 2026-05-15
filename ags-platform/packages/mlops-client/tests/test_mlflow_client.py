"""Tests for mlops_client.mlflow_client — mocked MLflow SDK."""
from __future__ import annotations

from unittest.mock import MagicMock, patch


class TestAgsMLflowClient:
    """Tests for AgsMLflowClient with mocked mlflow SDK."""

    @patch("mlops_client.mlflow_client.mlflow")
    def test_initialization_sets_tracking_uri(self, mock_mlflow: MagicMock) -> None:
        from mlops_client.mlflow_client import AgsMLflowClient

        AgsMLflowClient(tracking_uri="http://localhost:5000")
        mock_mlflow.set_tracking_uri.assert_called_once_with("http://localhost:5000")

    @patch("mlops_client.mlflow_client.mlflow")
    def test_set_experiment_calls_mlflow(self, mock_mlflow: MagicMock) -> None:
        from mlops_client.mlflow_client import AgsMLflowClient

        mock_exp = MagicMock()
        mock_exp.experiment_id = "exp-123"
        mock_mlflow.set_experiment.return_value = mock_exp

        client = AgsMLflowClient(tracking_uri="http://localhost:5000")
        exp_id = client.set_experiment("test-experiment")

        mock_mlflow.set_experiment.assert_called_with("test-experiment")
        assert exp_id == "exp-123"

    @patch("mlops_client.mlflow_client.mlflow")
    def test_log_metrics_delegates_to_mlflow(self, mock_mlflow: MagicMock) -> None:
        from mlops_client.mlflow_client import AgsMLflowClient

        client = AgsMLflowClient(tracking_uri="http://localhost:5000")
        client.log_metrics({"val_map50": 0.85, "val_map95": 0.62}, step=10)

        mock_mlflow.log_metrics.assert_called_once_with(
            {"val_map50": 0.85, "val_map95": 0.62}, step=10
        )

    @patch("mlops_client.mlflow_client.mlflow")
    def test_log_params_converts_to_str(self, mock_mlflow: MagicMock) -> None:
        from mlops_client.mlflow_client import AgsMLflowClient

        client = AgsMLflowClient(tracking_uri="http://localhost:5000")
        client.log_params({"epochs": 100, "lr": 0.001})

        mock_mlflow.log_params.assert_called_once_with({"epochs": "100", "lr": "0.001"})

    @patch("mlops_client.mlflow_client.mlflow")
    def test_set_tag_delegates(self, mock_mlflow: MagicMock) -> None:
        from mlops_client.mlflow_client import AgsMLflowClient

        client = AgsMLflowClient(tracking_uri="http://localhost:5000")
        client.set_tag("phase", "5")

        mock_mlflow.set_tag.assert_called_once_with("phase", "5")

    @patch("mlops_client.mlflow_client.mlflow")
    def test_start_run_context_manager(self, mock_mlflow: MagicMock) -> None:
        from mlops_client.mlflow_client import AgsMLflowClient

        mock_exp = MagicMock()
        mock_exp.experiment_id = "exp-1"
        mock_mlflow.set_experiment.return_value = mock_exp

        mock_run = MagicMock()
        mock_run.info.run_id = "run-abc"
        mock_mlflow.start_run.return_value.__enter__ = MagicMock(return_value=mock_run)
        mock_mlflow.start_run.return_value.__exit__ = MagicMock(return_value=False)

        client = AgsMLflowClient(tracking_uri="http://localhost:5000")
        with client.start_run(run_name="test-run") as run:
            assert run.info.run_id == "run-abc"
