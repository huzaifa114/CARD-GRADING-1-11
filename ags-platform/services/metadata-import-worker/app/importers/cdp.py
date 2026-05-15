from typing import Any

from app.domain.metadata.base import BaseMetadataImporter


class CDPCSVImporter(BaseMetadataImporter):
    """
    Importer for Card Dealer Pro (CDP) CSV exports.
    """
    
    DEFAULT_MAPPING = {
        "player_name": "Player Name",
        "year": "Year",
        "set_name": "Set Name",
        "card_number": "Card Number",
        "variation": "Parallel/Variety",
        "sport": "Sport",
        "manufacturer": "Manufacturer",
        "external_id": "CDP ID",
        "language": "Language"
    }

    def __init__(self, mapping: dict[str, str] = None):
        super().__init__(mapping or self.DEFAULT_MAPPING)

    def validate(self, normalized_data: dict[str, Any]) -> bool:
        return bool(normalized_data.get("player_name") and normalized_data.get("external_id"))
