from __future__ import annotations

from enum import Enum


class ScanStatus(str, Enum):
    UPLOADED = "uploaded"
    VALIDATED = "validated"
    QUEUED = "queued"
    PREPROCESSING = "preprocessing"
    ALIGNED = "aligned"
    INFERENCING = "inferencing"
    AI_COMPLETED = "ai_completed"
    AI_FAILED = "ai_failed"
    GRADING = "grading"
    REVIEWED = "reviewed"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"
    REPORT_GENERATED = "report_generated"


class UserRole(str, Enum):
    SUPER_ADMIN = "super_admin"
    ORG_ADMIN = "org_admin"
    GRADER = "grader"
    REVIEWER = "reviewer"
    OPERATOR = "operator"
    READONLY_AUDITOR = "readonly_auditor"


class JobStatus(str, Enum):
    DISPATCHED = "dispatched"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"
    RETRYING = "retrying"
    DEAD = "dead"
    CANCELLED = "cancelled"


class ReportType(str, Enum):
    GRADING_CERTIFICATE = "grading_certificate"
    DETAILED_REPORT = "detailed_report"
    SUMMARY_CERTIFICATE = "summary_certificate"
    SLAB_LABEL = "slab_label"


class ReportStatus(str, Enum):
    PENDING = "pending"
    GENERATING = "generating"
    COMPLETED = "completed"
    FAILED = "failed"


class ExportStatus(str, Enum):
    PENDING = "pending"
    PROCESSING = "processing"
    COMPLETED = "completed"
    FAILED = "failed"


class ExportType(str, Enum):
    GRADING_RESULTS = "grading_results"
    SUBMISSIONS = "submissions"
    CARDS = "cards"
    REPORTS = "reports"
    AUDIT_LOGS = "audit_logs"


class ScanSource(str, Enum):
    API = "api"
    FTP = "ftp"
    FOLDER = "folder"
    MANUAL = "manual"
    KEYENCE_EXPORT = "keyence_export"


class MetadataImportStatus(str, Enum):
    UPLOADED = "uploaded"
    IMPORTING = "importing"
    COMPLETED = "completed"
    COMPLETED_WITH_ERRORS = "completed_with_errors"
    FAILED = "failed"
