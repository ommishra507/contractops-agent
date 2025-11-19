# backend/app/tools/pdf2text.py
import os

# Try to import PyMuPDF (fitz)
try:
    import fitz  # PyMuPDF
except Exception:
    fitz = None


def pdf_to_text(path: str) -> str:
    if not os.path.exists(path):
        return ""

    # Prefer PyMuPDF for accurate extraction
    if fitz:
        try:
            doc = fitz.open(path)
            text = []
            for page in doc:
                text.append(page.get_text())
            return "\n".join(text)
        except Exception:
            pass  # fallback if PyMuPDF fails

    # Fallback: try raw UTF-8 decode (not accurate for real PDFs)
    try:
        with open(path, "rb") as f:
            data = f.read()
            return data.decode("utf-8", errors="ignore")
    except Exception:
        return ""
