import fitz  # PyMuPDF


def extract_text_from_pdf(file_bytes: bytes) -> str:
    """Extract plain text from a PDF byte buffer using PyMuPDF."""
    if not file_bytes:
        return ""
    pages = []
    with fitz.open(stream=file_bytes, filetype="pdf") as doc:
        for page in doc:
            text = page.get_text("text").strip()
            if text:
                pages.append(text)
    return "\n\n".join(pages).strip()
