import io
from typing import Any

from observability.logging import get_logger
from PIL import Image, ImageDraw, ImageFont

logger = get_logger(__name__)


class OverlayEngine:
    """Generates visual overlays for grading reports."""

    COLORS = {
        "Corner Wear": (255, 0, 0),  # Red
        "Edge Wear": (255, 165, 0),  # Orange
        "Scratch": (255, 255, 0),  # Yellow
        "Surface": (0, 255, 0),  # Green
        "Card": (0, 0, 255),  # Blue (rarely used for overlay)
    }

    def generate_defect_overlay(
        self, image_bytes: bytes, detections: list[dict[str, Any]]
    ) -> bytes:
        """Draw bounding boxes and labels onto an image."""
        try:
            img = Image.open(io.BytesIO(image_bytes)).convert("RGB")
            draw = ImageDraw.Draw(img)

            # Load font
            try:
                font = ImageFont.load_default()
            except Exception:
                font = None

            for det in detections:
                class_name = det.get("class_name", "Defect")
                color = self.COLORS.get(class_name, (255, 255, 255))

                # BBox coordinates (normalized or absolute?)
                # Assuming absolute for now based on Phase 5 storage
                x = det.get("bbox_x", 0)
                y = det.get("bbox_y", 0)
                w = det.get("bbox_w", 0)
                h = det.get("bbox_h", 0)
                conf = det.get("confidence", 0)

                if w > 0 and h > 0:
                    # Draw rectangle
                    draw.rectangle([x, y, x + w, y + h], outline=color, width=3)

                    # Draw label
                    label = f"{class_name} ({conf:.2f})"
                    if font:
                        draw.text((x, y - 10), label, fill=color, font=font)
                    else:
                        draw.text((x, y - 10), label, fill=color)

            output = io.BytesIO()
            img.save(output, format="PNG")
            return output.getvalue()
        except Exception as e:
            logger.error("overlay_generation_failed", error=str(e))
            raise
