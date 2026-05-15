from typing import Any

from app.domain.metadata.base import BaseMetadataImporter


class KronozioCSVImporter(BaseMetadataImporter):
    """
    Importer for Kronozio CSV exports.
    """
    
    DEFAULT_MAPPING = {
        "player_name": "Player",
        "year": "Year",
        "set_name": "Set",
        "card_number": "Card #",
        "variation": "Variation",
        "sport": "Sport",
        "manufacturer": "Manufacturer",
        "external_id": "Kronozio ID",
        "language": "Language"
    }

    def __init__(self, mapping: dict[str, str] = None):
        super().__init__(mapping or self.DEFAULT_MAPPING)

    def validate(self, normalized_data: dict[str, Any]) -> bool:
        # Basic validation: player_name and external_id should probably be present
        return bool(normalized_data.get("player_name") and normalized_data.get("external_id"))
