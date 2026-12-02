from pathlib import Path
import pytesseract
from PIL import Image

def extract(path):
    suffix=Path(path).suffix.lower()
    if suffix=='.txt': return Path(path).read_text(encoding='utf-8')
    if suffix in ('.png','.jpg','.jpeg'): return pytesseract.image_to_string(Image.open(path))
    from docling.document_converter import DocumentConverter
    return DocumentConverter().convert(path).document.export_to_markdown()
