from __future__ import annotations

from typing import Any, Optional

from .kronozio import KronozioCSVImporter
from .cdp import CDPCSVImporter
from .generic import GenericCSVImporter

def get_importer(source: str, mapping: Optional[dict] = None) -> Any:
    if source == "kronozio_csv":
        return KronozioCSVImporter(mapping)
    elif source == "cdp_csv":
        return CDPCSVImporter(mapping)
    elif source == "generic_csv":
        if not mapping:
            raise ValueError("Mapping required for generic CSV import")
        return GenericCSVImporter(mapping)
    else:
        raise ValueError(f"Unsupported import source: {source}")
