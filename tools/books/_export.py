import io
import os
import re
import uuid
from datetime import datetime, timezone
from html import escape
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

from ._book import child

def export(name: str, path: Path, args: dict, meta: dict, chapters: list[tuple[int, str, str]]) -> str:
	title: str = meta["title"]
	author: str = meta["author"]
	language: str = escape(meta["language"])
	formatName: str = args.get("format", "md").lower()
	identifier: str = str(uuid.uuid4())
	buffer: io.BytesIO = io.BytesIO()
	font: Path = Path(os.environ.get("WINDIR", "C:/Windows")) / "Fonts/arial.ttf" if os.name == "nt" else Path("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf")
	if name == "cover_design":
		from PIL import Image, ImageDraw, ImageFont
		image = Image.new("RGB", (1600, 2560), args.get("background", "#102339"))
		draw = ImageDraw.Draw(image)
		accent: str = args.get("accent", "#efbf73")
		draw.rectangle((65, 65, 1535, 2495), outline=accent, width=4)
		for index in range(24):
			radius: int = 490 - index * 17
			center: int = 1450 + index * 10
			draw.ellipse((800 - radius, center - radius, 800 + radius, center + radius), outline=accent, width=5)
		for text, y, size, height in ((title, 510, 136, 730), (author, 2220, 65, 350)):
			for points in range(size, 15, -4):
				face = ImageFont.truetype(str(font), points)
				lines: list[str] = []
				line: str = ""
				for word in text.split():
					candidate: str = (line + " " + word).strip()
					if line and face.getlength(candidate) > 1300:
						lines.append(line)
						line = word
					else:
						line = candidate
				lines.append(line)
				label: str = "\n".join(lines)
				left, top, right, bottom = draw.multiline_textbbox((800, y), label, font=face, anchor="mm", align="center")
				if right - left <= 1300 and bottom - top <= height:
					draw.multiline_text((800, y), label, font=face, fill="white", anchor="mm", align="center")
					break
			else:
				raise ValueError("Title or author is too long to fit the cover.")
		image.save(buffer, "PNG")
		target: Path = child(path, f"illustrations/cover-{identifier}.png")
	else:
		if not chapters:
			raise ValueError("Write a chapter before exporting.")
		if formatName not in ("md", "html", "epub", "docx", "pdf"):
			raise ValueError("Choose md, html, epub, docx or pdf.")
		target = child(path, f"exports/manuscript-{identifier}.{formatName}")
		sections: list = [(title, [author] if author else [])]
		for index, heading, body in chapters:
			sections.append((heading, re.split(r"\n\s*\n", body)))
		if formatName == "md":
			parts: list[str] = []
			for index, (heading, paragraphs) in enumerate(sections):
				parts.append(("# " if index == 0 else "## ") + heading)
				parts.extend(paragraphs)
			buffer.write(("\n\n".join(parts) + "\n").encode())
		elif formatName == "docx":
			from docx import Document
			document = Document()
			document.core_properties.title = title
			document.core_properties.author = author
			for index, (heading, paragraphs) in enumerate(sections):
				if index:
					document.add_page_break()
				document.add_heading(heading, level=min(index, 1))
				for paragraph in paragraphs:
					document.add_paragraph(paragraph)
			document.save(buffer)
		elif formatName == "pdf":
			from reportlab.lib.styles import ParagraphStyle
			from reportlab.pdfbase import pdfmetrics
			from reportlab.pdfbase.ttfonts import TTFont
			from reportlab.platypus import PageBreak, Paragraph, SimpleDocTemplate
			pdfmetrics.registerFont(TTFont("BookFont", str(font)))
			head = ParagraphStyle("Heading", fontName="BookFont", fontSize=21, leading=28, spaceAfter=24)
			normal = ParagraphStyle("Body", fontName="BookFont", fontSize=11, leading=17, spaceAfter=10)
			story: list = []
			for index, (heading, paragraphs) in enumerate(sections):
				if index:
					story.append(PageBreak())
				story.append(Paragraph(escape(heading), head))
				for paragraph in paragraphs:
					story.append(Paragraph(escape(paragraph).replace("\n", "<br/>"), normal))
			SimpleDocTemplate(buffer, title=title, author=author).build(story)
		else:
			header: str = f'<html xmlns="http://www.w3.org/1999/xhtml" xmlns:epub="http://www.idpf.org/2007/ops" lang="{language}"><head><meta charset="utf-8"/><title>{escape(title)}</title></head><body>'
			content: list[str] = [header]
			links: list[str] = []
			for index, (heading, paragraphs) in enumerate(sections):
				content.append(f'<h1 id="s{index}">{escape(heading)}</h1>')
				links.append(f'<li><a href="book.xhtml#s{index}">{escape(heading)}</a></li>')
				for paragraph in paragraphs:
					content.append("<p>" + escape(paragraph).replace("\n", "<br/>") + "</p>")
			content.append("</body></html>")
			if formatName == "html":
				buffer.write(("<!DOCTYPE html>" + "".join(content)).encode())
			else:
				stamp: str = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
				with ZipFile(buffer, "w") as archive:
					archive.writestr("mimetype", "application/epub+zip")
					archive.writestr("META-INF/container.xml", '<container version="1.0" xmlns="urn:oasis:names:tc:opendocument:xmlns:container"><rootfiles><rootfile full-path="package.opf" media-type="application/oebps-package+xml"/></rootfiles></container>')
					archive.writestr("package.opf", f'<package xmlns="http://www.idpf.org/2007/opf" version="3.0" unique-identifier="id"><metadata xmlns:dc="http://purl.org/dc/elements/1.1/"><dc:identifier id="id">urn:uuid:{identifier}</dc:identifier><dc:title>{escape(title)}</dc:title><dc:creator>{escape(author)}</dc:creator><dc:language>{language}</dc:language><meta property="dcterms:modified">{stamp}</meta></metadata><manifest><item id="book" href="book.xhtml" media-type="application/xhtml+xml"/><item id="nav" href="nav.xhtml" media-type="application/xhtml+xml" properties="nav"/></manifest><spine><itemref idref="book"/></spine></package>')
					archive.writestr("book.xhtml", "".join(content), ZIP_DEFLATED)
					archive.writestr("nav.xhtml", header + '<nav epub:type="toc"><ol>' + "".join(links) + "</ol></nav></body></html>")
	with target.open("xb") as stream:
		stream.write(buffer.getvalue())
	return str(target)
