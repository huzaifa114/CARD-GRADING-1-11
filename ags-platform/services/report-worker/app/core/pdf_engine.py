import uuid
from typing import Any

from jinja2 import Environment, FileSystemLoader
from observability.logging import get_logger
from weasyprint import HTML

logger = get_logger(__name__)


class PDFEngine:
    def __init__(self, template_dir: str):
        self.template_dir = template_dir
        self.env = Environment(loader=FileSystemLoader(template_dir))

    def render_to_pdf(self, template_name: str, context: dict[str, Any]) -> bytes:
        """Render a Jinja2 template and convert to PDF bytes."""
        try:
            template = self.env.get_template(template_name)
            html_content = template.render(**context)

            # We can pass CSS explicitly if needed
            pdf_bytes = HTML(string=html_content, base_url=self.template_dir).write_pdf()
            return pdf_bytes
        except Exception as e:
            logger.error("pdf_render_failed", template=template_name, error=str(e))
            raise

    @staticmethod
    def generate_verification_code() -> str:
        """Generate a unique, URL-safe verification code."""
        return uuid.uuid4().hex[:12].upper()
