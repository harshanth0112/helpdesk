# Groups extracted page text into passages using document headings. Indexing turns each passage title,
# parent section, content and source pages into a KnowledgeChunk row.

import re
from typing import Any


# Splits page-level PDF text into section-aware chunks with title, section, and page metadata.
class TextChunker:
    """
    Splits IT Helpdesk PDF text into meaningful, searchable topic-based chunks,
    preserving section titles, article headers, and source metadata.
    """

    # Recognize numbered article headings and explicit Section headings.
    SECTION_PATTERN = re.compile(
        r"(?:^|\n)(?P<header>(?:\d+(?:\.\d+)*\s+[A-Z][^\n]+|Section\s+\d+[:\s][^\n]+))",
        re.MULTILINE
    )

    # Turn page-number and text records into passages that indexing_service.py can store with their
    # article title, parent section and source pages.
    def chunk_pages(self, pages: list[dict[str, Any]]) -> list[dict[str, Any]]:
        full_text_blocks = []
        for p in pages:
            full_text_blocks.append((p["page_number"], p["text"]))

        chunks = []
        current_title = "Overview & Introduction"
        current_section = "General"
        current_text = []
        current_pages = []

        for page_num, text in full_text_blocks:
            lines = text.split("\n")
            for line in lines:
                clean_line = line.strip()
                if not clean_line:
                    continue

                # A heading can finish the previous passage, even across a page break.
                match = self.SECTION_PATTERN.match(clean_line)
                if match:
                    content_str = "\n".join(current_text).strip()
                    if content_str and len(content_str) > 50:
                        # Keep unique page numbers so citations can point back to the PDF.
                        chunks.append({
                            "title": current_title,
                            "section": current_section,
                            "content": content_str,
                            "pages": sorted(list(set(current_pages))),
                        })
                        current_text = []
                        current_pages = []

                    header = match.group("header").strip()
                    # Top-level headings (e.g. "1 Network" or "Section 1") start a new parent section and title;
                    # sub-headings (e.g. "1.1 Wi-Fi") update only the article title within that section.
                    if re.match(r"^\d+\s+[A-Za-z]", header) or header.startswith("Section"):
                        current_section = header
                        current_title = header
                    else:
                        current_title = header
                    current_pages.append(page_num)
                    current_text.append(clean_line)
                else:
                    current_pages.append(page_num)
                    current_text.append(clean_line)

        content_str = "\n".join(current_text).strip()
        # The final passage has no following heading to trigger a save.
        if content_str and len(content_str) > 30:
            chunks.append({
                "title": current_title,
                "section": current_section,
                "content": content_str,
                "pages": sorted(list(set(current_pages))),
            })

        return chunks
