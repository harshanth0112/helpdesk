import os
import re
import logging
from typing import List, Dict, Any, Optional

logger = logging.getLogger(__name__)

DEFAULT_PDF_PATH = os.path.join(
    os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))),
    "knowledge_base",
    "Smart_IT_Helpdesk_Knowledge_Base.pdf"
)


class DocumentLoader:
    def __init__(self, pdf_path: Optional[str] = None):
        self.pdf_path = pdf_path or DEFAULT_PDF_PATH

    def load_pdf(self) -> List[Dict[str, Any]]:
        """
        Extract text page by page from the PDF knowledge base.
        Returns a list of dicts: [{"page_number": int, "text": str}]
        """
        if not os.path.exists(self.pdf_path):
            raise FileNotFoundError(
                f"Knowledge base PDF not found at {self.pdf_path}. "
                "Please place 'Smart_IT_Helpdesk_Knowledge_Base.pdf' in the knowledge_base directory."
            )

        pages = []
        try:
            import pdfplumber
            with pdfplumber.open(self.pdf_path) as pdf:
                for idx, page in enumerate(pdf.pages):
                    text = page.extract_text() or ""
                    # Normalize common cid/unicode artifacts
                    text = text.replace("(cid:127)", "•")
                    pages.append({"page_number": idx + 1, "text": text.strip()})
        except Exception as e:
            logger.error(f"Failed to read PDF with pdfplumber: {e}")
            # Fallback to PyPDF2 or pypdf if available
            try:
                import pypdf
                reader = pypdf.PdfReader(self.pdf_path)
                for idx, page in enumerate(reader.pages):
                    text = page.extract_text() or ""
                    text = text.replace("(cid:127)", "•")
                    pages.append({"page_number": idx + 1, "text": text.strip()})
            except Exception as e2:
                logger.error(f"Failed to read PDF with pypdf fallback: {e2}")
                raise RuntimeError(f"Could not extract text from {self.pdf_path}: {e2}")

        return pages
