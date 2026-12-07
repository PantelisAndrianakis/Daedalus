import threading
from pathlib import Path

from pypdf import PdfReader

NAME: str = "read_pdf"
DESCRIPTION: str = "Extract text from one local PDF page. Scanned images require separate OCR."
PARAMETERS: dict = {
	"path": ("string", "Absolute PDF path, up to 20 MB"),
	"page": ("integer?", "Page number starting at 1"),
	"offset": ("integer?", "Characters to skip on this page, default 0"),
}

def run(path: Path, args: dict, stop: threading.Event, snapshots: dict[Path, bytes]) -> str:
	page: int = args.get("page", 1)
	offset: int = args.get("offset", 0)
	if not path.is_file() or path.stat().st_size > 20000000:
		raise ValueError("Expected a regular PDF file up to 20 MB.")

	with path.open("rb") as stream:
		if stream.read(5) != b"%PDF-":
			raise ValueError("Expected a PDF header.")

		stream.seek(0)
		reader: PdfReader = PdfReader(stream)
		count: int = len(reader.pages)
		if not 1 <= page <= count or offset < 0:
			raise ValueError(f"Use page 1 to {count} and a nonnegative offset.")

		text: str = reader.pages[page - 1].extract_text()
		return f"Page {page} of {count}, offset {offset} of {len(text)} characters\n" + text[offset:offset + 6000]
