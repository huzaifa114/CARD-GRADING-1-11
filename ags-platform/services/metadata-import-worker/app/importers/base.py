import csv
import io
from abc import ABC, abstractmethod
from typing import Any

from app.core.security_utils import sanitize_csv_value


class BaseMetadataImporter(ABC):
    """
    Abstract base class for metadata importers.
    Supports CSV parsing, field mapping, and validation.
    """
    
    def __init__(self, mapping: dict[str, str]):
        self.mapping = mapping

    def parse_csv(self, content: bytes) -> list[dict[str, Any]]:
        """Parses CSV bytes into a list of dictionaries."""
        text_content = content.decode("utf-8-sig") # Handle BOM
        reader = csv.DictReader(io.StringIO(text_content))
        return list(reader)

    def normalize(self, row: dict[str, Any]) -> dict[str, Any]:
        """Maps raw row data to internal CardIdentity fields."""
        normalized = {}
        for internal_field, external_field in self.mapping.items():
            value = row.get(external_field)
            normalized[internal_field] = sanitize_csv_value(value)
        
        # Store original row as raw metadata
        normalized["raw_metadata_json"] = {k: sanitize_csv_value(v) for k, v in row.items()}
        return normalized

    @abstractmethod
    def validate(self, normalized_data: dict[str, Any]) -> bool:
        """Validates the normalized data."""
        pass

    def process(self, content: bytes) -> list[dict[str, Any]]:
        """Complete pipeline: parse -> normalize -> validate."""
        rows = self.parse_csv(content)
        results = []
        for row in rows:
            normalized = self.normalize(row)
            if self.validate(normalized):
                results.append(normalized)
        return results
