import re
from typing import List, Dict, Any


class TextChunker:
    """
    Splits IT Helpdesk PDF text into meaningful, searchable topic-based chunks,
    preserving section titles, article headers, and source metadata.
    """

    # Matches section headers like: "1. Account and Access Issues", "1.2 Multi-factor authentication (MFA) problem", "Section 3: Hardware", etc.
    SECTION_PATTERN = re.compile(
        r"(?:^|\n)(?P<header>(?:\d+(?:\.\d+)*\s+[A-Z][^\n]+|Section\s+\d+[:\s][^\n]+))",
        re.MULTILINE
    )

    def chunk_pages(self, pages: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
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

                # Check if this line looks like a major section or article header
                match = self.SECTION_PATTERN.match(clean_line)
                if match:
                    # Flush previous chunk if non-empty
                    content_str = "\n".join(current_text).strip()
                    if content_str and len(content_str) > 50:
                        chunks.append({
                            "title": current_title,
                            "section": current_section,
                            "content": content_str,
                            "pages": sorted(list(set(current_pages))),
                        })
                        current_text = []
                        current_pages = []

                    header = match.group("header").strip()
                    # Identify if main section (e.g., "1. Account Issues") or sub-article ("1.1 Password Reset")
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

        # Flush final chunk
        content_str = "\n".join(current_text).strip()
        if content_str and len(content_str) > 30:
            chunks.append({
                "title": current_title,
                "section": current_section,
                "content": content_str,
                "pages": sorted(list(set(current_pages))),
            })

        return chunks
