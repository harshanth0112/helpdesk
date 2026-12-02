# Extracts page text from the bundled knowledge PDF for indexing_service.py and text_chunker.py. The
# output pairs stripped text with one-based page numbers for later citations.

import logging
import os
from typing import Any

logger = logging.getLogger(__name__)

DEFAULT_PDF_PATH = os.path.join(
    os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))),
    "knowledge_base",
    "Smart_IT_Helpdesk_Knowledge_Base.pdf"
)


# Reads the Knowledge Base PDF and outputs page-numbered text dicts for TextChunker.
class DocumentLoader:
    # Store the target PDF path, defaulting to the bundled knowledge_base PDF.
    def __init__(self, pdf_path: str | None = None):
        self.pdf_path = pdf_path or DEFAULT_PDF_PATH

    # Extract text page by page using pdfplumber with pypdf fallback.
    def load_pdf(self) -> list[dict[str, Any]]:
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
            # Primary extractor: pdfplumber preserves layout and bullet characters better than pypdf.
            # Normalize "(cid:127)" glyph artifacts into standard bullets before TextChunker.chunk_pages runs.
            import pdfplumber
            with pdfplumber.open(self.pdf_path) as pdf:
                for idx, page in enumerate(pdf.pages):
                    text = page.extract_text() or ""
                    text = text.replace("(cid:127)", "•")
                    pages.append({"page_number": idx + 1, "text": text.strip()})
        # Retry extraction with pypdf if pdfplumber fails.
        except Exception as e:
            logger.error(f"Failed to read PDF with pdfplumber: {e}")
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
