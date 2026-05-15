"""AGS MLOps Client — MLflow tracking, model registry, experiment management.

This package provides passive MLOps infrastructure:
  - MLflow experiment and run tracking
  - Model version registration and lifecycle management
  - Training artifact storage references

NO inference or AI grading is triggered by this package.
All operations are logging/registry operations only.
"""
from mlops_client.experiment import ExperimentManager
from mlops_client.mlflow_client import AgsMLflowClient
from mlops_client.model_registry import ModelRegistryClient

__all__ = ["AgsMLflowClient", "ExperimentManager", "ModelRegistryClient"]
