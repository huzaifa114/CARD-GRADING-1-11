from typing import Any

from app.domain.metadata.base import BaseMetadataImporter


class GenericCSVImporter(BaseMetadataImporter):
    """
    Generic CSV importer that requires a custom mapping.
    """
    
    def __init__(self, mapping: dict[str, str]):
        super().__init__(mapping)

    def validate(self, normalized_data: dict[str, Any]) -> bool:
        # Require at least player_name or external_id
        return bool(normalized_data.get("player_name") or normalized_data.get("external_id"))
