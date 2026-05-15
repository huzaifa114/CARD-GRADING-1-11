from __future__ import annotations

from app.inference.schema import DefectType

# Map YOLO class names (from model.names) to DefectType categories
# model.names reported: {0: 'Card', 1: 'Corner Wear', 2: 'Edge Wear', 3: 'Scratch'}

CLASS_MAPPING: dict[str, DefectType] = {
    "Card": DefectType.UNKNOWN,  # Usually filtered out or used for card localization
    "Corner Wear": DefectType.CORNER,
    "Edge Wear": DefectType.EDGE,
    "Scratch": DefectType.SURFACE,
}

# If the model returns IDs instead of names, we can also map IDs
ID_MAPPING: dict[int, DefectType] = {
    0: DefectType.UNKNOWN,
    1: DefectType.CORNER,
    2: DefectType.EDGE,
    3: DefectType.SURFACE,
}

def get_defect_type(class_name: str) -> DefectType:
    """Return the DefectType for a given class name."""
    return CLASS_MAPPING.get(class_name, DefectType.UNKNOWN)

def get_defect_type_by_id(class_id: int) -> DefectType:
    """Return the DefectType for a given class ID."""
    return ID_MAPPING.get(class_id, DefectType.UNKNOWN)
