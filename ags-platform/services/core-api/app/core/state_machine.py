from __future__ import annotations

from typing import Set

from shared_schemas.enums import JobStatus, ScanStatus


class StateMachine:
    """
    Formal state transition validator for Scans and Jobs.
    Prevents illegal transitions (e.g., COMPLETED -> QUEUED).
    """

    SCAN_TRANSITIONS: dict[ScanStatus, Set[ScanStatus]] = {
        ScanStatus.UPLOADED: {ScanStatus.VALIDATED, ScanStatus.FAILED, ScanStatus.CANCELLED},
        ScanStatus.VALIDATED: {ScanStatus.QUEUED, ScanStatus.FAILED, ScanStatus.CANCELLED},
        ScanStatus.QUEUED: {ScanStatus.PREPROCESSING, ScanStatus.FAILED, ScanStatus.CANCELLED},
        ScanStatus.PREPROCESSING: {ScanStatus.ALIGNED, ScanStatus.FAILED, ScanStatus.CANCELLED},
        ScanStatus.ALIGNED: {ScanStatus.GRADING, ScanStatus.FAILED, ScanStatus.CANCELLED},
        ScanStatus.GRADING: {
            ScanStatus.COMPLETED,
            ScanStatus.FAILED,
            ScanStatus.INFERENCING,
            ScanStatus.CANCELLED,
        },
        ScanStatus.INFERENCING: {
            ScanStatus.AI_COMPLETED,
            ScanStatus.AI_FAILED,
            ScanStatus.COMPLETED,
            ScanStatus.CANCELLED,
        },
        ScanStatus.AI_COMPLETED: {ScanStatus.REVIEWED, ScanStatus.COMPLETED},
        ScanStatus.AI_FAILED: {
            ScanStatus.INFERENCING,
            ScanStatus.FAILED,
            ScanStatus.COMPLETED,
            ScanStatus.CANCELLED,
        },
        ScanStatus.REVIEWED: {ScanStatus.COMPLETED},
        ScanStatus.COMPLETED: {ScanStatus.REPORT_GENERATED},
        ScanStatus.FAILED: {
            ScanStatus.QUEUED,
            ScanStatus.INFERENCING,
        },  # Allow retries from some states
        ScanStatus.CANCELLED: set(),  # Terminal
        ScanStatus.REPORT_GENERATED: set(),  # Terminal
    }

    JOB_TRANSITIONS: dict[JobStatus, Set[JobStatus]] = {
        JobStatus.DISPATCHED: {
            JobStatus.RUNNING,
            JobStatus.FAILED,
            JobStatus.DEAD,
            JobStatus.CANCELLED,
        },
        JobStatus.RUNNING: {
            JobStatus.COMPLETED,
            JobStatus.FAILED,
            JobStatus.RETRYING,
            JobStatus.CANCELLED,
        },
        JobStatus.RETRYING: {
            JobStatus.RUNNING,
            JobStatus.FAILED,
            JobStatus.DEAD,
            JobStatus.CANCELLED,
        },
        JobStatus.COMPLETED: set(),
        JobStatus.FAILED: {JobStatus.RETRYING, JobStatus.DEAD},
        JobStatus.DEAD: set(),
        JobStatus.CANCELLED: set(),
    }

    @classmethod
    def validate_scan_transition(cls, current: ScanStatus, next_status: ScanStatus) -> bool:
        if current == next_status:
            return True
        return next_status in cls.SCAN_TRANSITIONS.get(current, set())

    @classmethod
    def validate_job_transition(cls, current: JobStatus, next_status: JobStatus) -> bool:
        if current == next_status:
            return True
        return next_status in cls.JOB_TRANSITIONS.get(current, set())
