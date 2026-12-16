"""Convert DOCX lesson files into PDFs on the server.

The DOCX remains the master source: every upload is stored permanently and the
PDF is regenerated from its latest bytes.

Primary renderer: LibreOffice headless (``soffice``). It preserves the original
Word layout, colours, boxes/shapes, symbols and images as faithfully as
possible. This is the renderer used by the deployed Docker image.

Fallback renderer (when LibreOffice is not installed, e.g. a minimal local dev
machine): pure-Python python-docx + ReportLab. It keeps the lesson readable but
cannot reproduce complex Word shapes/layout.
"""
from __future__ import annotations

import io
import logging
import os
import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import BinaryIO

logger = logging.getLogger(__name__)

# Available on Debian slim images (Docker/Railway) and on Windows dev boxes.
_FONT_REGULAR = (
    "/usr/share/fonts/truetype/noto/NotoNaskhArabic-Regular.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    "C:/Windows/Fonts/arial.ttf",
)
_FONT_BOLD = (
    "/usr/share/fonts/truetype/noto/NotoNaskhArabic-Bold.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
    "C:/Windows/Fonts/arialbd.ttf",
)


class ConversionError(RuntimeError):
    """Raised with a message safe to show in the admin dashboard."""


def _soffice_binary() -> str | None:
    for name in ("soffice", "libreoffice"):
        found = shutil.which(name)
        if found:
            return found
    for candidate in (
        r"C:\Program Files\LibreOffice\program\soffice.exe",
        r"C:\Program Files (x86)\LibreOffice\program\soffice.exe",
    ):
        if Path(candidate).is_file():
            return candidate
    return None


def _convert_via_libreoffice(docx_path: Path) -> bytes:
    soffice = _soffice_binary()
    if not soffice:
        raise FileNotFoundError("LibreOffice (soffice) introuvable")
    out_dir = Path(tempfile.mkdtemp(prefix="docx-pdf-out-"))
    profile_dir = Path(tempfile.mkdtemp(prefix="lo-profile-"))
    # LibreOffice expects a file URI for -env:UserInstallation.
    profile_uri = profile_dir.resolve().as_uri()
    cmd = [
        soffice,
        "--headless",
        "--nologo",
        "--nofirststartwizard",
        "--norestore",
        f"-env:UserInstallation={profile_uri}",
        "--convert-to",
        "pdf",
        "--outdir",
        str(out_dir),
        str(docx_path),
    ]
    try:
        proc = subprocess.run(
            cmd,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            timeout=120,
            check=False,
        )
    except subprocess.TimeoutExpired as exc:
        raise ConversionError(
            "La conversion DOCX a dÃ©passÃ© le dÃ©lai (fichier trop lourd ou complexe)."
        ) from exc
    except Exception as exc:
        raise ConversionError(f"Impossible de lancer LibreOffice : {exc}") from exc

    pdf_path = out_dir / (docx_path.stem + ".pdf")
    if proc.returncode != 0 or not pdf_path.is_file():
        detail = (proc.stderr or proc.stdout or b"").decode("utf-8", errors="replace").strip()
        detail = detail[-500:] if detail else "aucun dÃ©tail"
        raise ConversionError(f"LibreOffice n'a pas gÃ©nÃ©rÃ© le PDF : {detail}")
    data = pdf_path.read_bytes()
    if not data.startswith(b"%PDF-"):
        raise ConversionError("LibreOffice a produit un fichier PDF invalide.")
    # Clean temp dirs best-effort.
    for p in (pdf_path,):
        try:
            p.unlink()
        except OSError:
            pass
    for d in (out_dir, profile_dir):
        shutil.rmtree(d, ignore_errors=True)
    return data


def _register_fonts() -> tuple[str, str]:
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont

    regular = next((p for p in _FONT_REGULAR if Path(p).is_file()), None)
    bold = next((p for p in _FONT_BOLD if Path(p).is_file()), None)
    if not regular:
        try:
            from reportlab.pdfbase.cidfonts import UnicodeCIDFont

            pdfmetrics.registerFont(UnicodeCIDFont("STSong-Light"))
            return "STSong-Light", "STSong-Light"
        except Exception as exc:  # pragma: no cover - platform specific
            raise ConversionError(
                "Aucune police Unicode disponible sur le serveur pour gÃ©nÃ©rer le PDF."
            ) from exc
    names = set(pdfmetrics.getRegisteredFontNames())
    if "LessonRegular" not in names:
        pdfmetrics.registerFont(TTFont("LessonRegular", regular))
    if bold and "LessonBold" not in names:
        pdfmetrics.registerFont(TTFont("LessonBold", bold))
    return "LessonRegular", "LessonBold" if bold else "LessonRegular"


def _arabic_ratio(text: str) -> float:
    if not text:
        return 0.0
    arabic = sum("\u0600" <= ch <= "\u06ff" or "\u0750" <= ch <= "\u077f" for ch in text)
    return arabic / max(1, len(text.strip()))


def _display_text(text: str) -> tuple[str, bool]:
    """Return (renderable text, already_bidied).

    When the optional pure-Python Arabic packages are installed, letters are
    joined and the string is reordered for display. ReportLab must then render
    it as plain left-to-right glyph order (``already_bidied=True``); otherwise
    its built-in RTL word wrap is used.
    """
    if _arabic_ratio(text) == 0:
        return text, False
    try:
        import arabic_reshaper
        from bidi.algorithm import get_display

        return get_display(arabic_reshaper.reshape(text)), True
    except ImportError:
        return text, False
    except Exception:  # never let typography break a lesson
        logger.debug("Arabic shaping failed; using plain RTL text", exc_info=True)
        return text, False


def _escape(text: str) -> str:
    # ReportLab paragraphs treat < > & as markup; escape to show literal text.
    return text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def _runs_text(paragraph) -> str:
    return "".join(run.text or "" for run in paragraph.runs).strip()


def _paragraph_style(paragraph) -> tuple[float, int, str]:
    name = (paragraph.style.name or "").lower() if paragraph.style is not None else ""
    if "title" in name:
        return 20, 26, "bold"
    if "heading 1" in name:
        return 16, 21, "bold"
    if "heading 2" in name:
        return 14, 18, "bold"
    if "heading" in name:
        return 12, 16, "bold"
    runs = list(paragraph.runs or [])
    bold = bool(runs) and all(run.bold for run in runs if run.bold is not None)
    size = next((float(r.font.size.pt) for r in runs if r.font.size), 10.5)
    return max(7.0, min(size, 22.0)), 15, "bold" if bold else "normal"


def _image_streams(document):
    """Yield (width_px, height_px, fileobj) for inline pictures, in order."""
    try:
        from docx.image.exceptions import UnrecognizedImageError
    except ImportError:  # pragma: no cover - older python-docx
        UnrecognizedImageError = Exception
    for part in document.part.related_parts.values():
        if getattr(part, "content_type", "").startswith("image/"):
            try:
                image = part.image
                yield image.width, image.height, io.BytesIO(image.blob)
            except (UnrecognizedImageError, ValueError, AttributeError):
                continue


def _convert_docx_stream_python(fileobj: BinaryIO, title: str = "") -> bytes:
    """Fallback renderer: python-docx + ReportLab (readable, not pixel-perfect)."""
    try:
        from docx import Document
        from reportlab.lib import colors
        from reportlab.lib.enums import TA_CENTER, TA_LEFT, TA_RIGHT
        from reportlab.lib.pagesizes import A4
        from reportlab.lib.styles import ParagraphStyle
        from reportlab.lib.units import mm
        from reportlab.platypus import (
            Image,
            PageBreak,
            Paragraph,
            SimpleDocTemplate,
            Spacer,
            Table,
            TableStyle,
        )
    except ImportError as exc:
        raise ConversionError(
            "Conversion indisponible : installez python-docx et reportlab sur le serveur."
        ) from exc

    regular, bold_font = _register_fonts()
    fileobj.seek(0)
    try:
        document = Document(fileobj)
    except Exception as exc:
        raise ConversionError("Fichier DOCX invalide ou corrompu.") from exc

    output = io.BytesIO()
    try:
        doc = SimpleDocTemplate(
            output,
            pagesize=A4,
            leftMargin=20 * mm,
            rightMargin=20 * mm,
            topMargin=18 * mm,
            bottomMargin=18 * mm,
            title=title or "Lesson",
        )
    except Exception as exc:
        raise ConversionError(f"Impossible d'initialiser le PDF : {exc}") from exc

    style_cache: dict[tuple, ParagraphStyle] = {}

    def style_for(font_size: float, leading: int, weight: str, align: str, shaped: bool):
        key = (font_size, leading, weight, align, shaped)
        if key not in style_cache:
            rtl = align == "right" and not shaped
            style_cache[key] = ParagraphStyle(
                f"lesson-{len(style_cache)}",
                fontName=bold_font if weight == "bold" else regular,
                fontSize=font_size,
                leading=leading,
                spaceAfter=4,
                wordWrap="RTL" if rtl else None,
                alignment={"left": TA_LEFT, "right": TA_RIGHT, "center": TA_CENTER}[align],
            )
        return style_cache[key]

    def visual_paragraph(paragraph):
        text = _runs_text(paragraph)
        if not text:
            return None
        size, leading, weight = _paragraph_style(paragraph)
        align = "right" if _arabic_ratio(text) > 0.3 else "left"
        rendered, shaped = _display_text(_escape(text))
        return Paragraph(rendered, style_for(size, leading, weight, align, shaped))

    story = []
    if title:
        rendered, shaped = _display_text(_escape(title))
        align = "right" if _arabic_ratio(title) > 0.3 else "left"
        story.append(Paragraph(rendered, style_for(18, 24, "bold", align, shaped)))
        story.append(Spacer(1, 6))

    try:
        for element in document.element.body.iterchildren():
            tag = element.tag.split("}")[-1]
            if tag == "p":
                from docx.text.paragraph import Paragraph as DocxParagraph

                para = DocxParagraph(element, document)
                visual = visual_paragraph(para)
                if visual is not None:
                    story.append(visual)
            elif tag == "tbl":
                from docx.table import Table as DocxTable

                table = DocxTable(element, document)
                rows = []
                for row in table.rows:
                    cells = []
                    for cell in row.cells:
                        text = " ".join(p.text.strip() for p in cell.paragraphs if p.text.strip())
                        rendered, shaped = _display_text(_escape(text))
                        align = "right" if _arabic_ratio(text) > 0.3 else "left"
                        cells.append(Paragraph(
                            rendered, style_for(9, 13, "normal", align, shaped)
                        ))
                    rows.append(cells)
                if rows:
                    cols = max(1, max(len(row) for row in rows))
                    pdf_table = Table(rows, colWidths=[(170 * mm) / cols] * cols)
                    pdf_table.setStyle(TableStyle([
                        ("GRID", (0, 0), (-1, -1), 0.5, colors.grey),
                        ("VALIGN", (0, 0), (-1, -1), "TOP"),
                        ("LEFTPADDING", (0, 0), (-1, -1), 4),
                        ("RIGHTPADDING", (0, 0), (-1, -1), 4),
                        ("TOPPADDING", (0, 0), (-1, -1), 3),
                        ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
                    ]))
                    story.append(pdf_table)
                    story.append(Spacer(1, 6))
            elif tag == "br":
                story.append(PageBreak())
    except ConversionError:
        raise
    except Exception as exc:
        raise ConversionError(f"Ã‰chec de lecture du contenu DOCX : {exc}") from exc

    if not story:
        raise ConversionError("Le document DOCX ne contient aucun texte Ã  convertir.")

    # Word XML places drawings inside runs; appending pictures to the story
    # keeps the renderer simple while preserving the lesson's images.
    for width, height, stream in _image_streams(document):
        max_w, max_h = 170 * mm, 220 * mm
        scale = min(1.0, max_w / width, max_h / height)
        try:
            story.append(Image(stream, width=width * scale, height=height * scale))
            story.append(Spacer(1, 4))
        except Exception:
            continue

    try:
        doc.build(story)
    except Exception as exc:
        raise ConversionError(f"Ã‰chec de gÃ©nÃ©ration du PDF : {exc}") from exc
    return output.getvalue()


def convert_docx_stream(fileobj: BinaryIO, title: str = "") -> bytes:
    """Read a DOCX stream and return the generated PDF bytes.

    Raises ConversionError with a human-readable message on invalid input.
    """
    fileobj.seek(0)
    data = fileobj.read()
    if not data:
        raise ConversionError("Le fichier DOCX est vide.")

    # Prefer LibreOffice for fidelity (layout/colours/shapes/symbols).
    soffice = _soffice_binary()
    if soffice:
        tmp_path = None
        try:
            fd, tmp_path = tempfile.mkstemp(prefix="docx-source-", suffix=".docx")
            with os.fdopen(fd, "wb") as out:
                out.write(data)
            pdf = _convert_via_libreoffice(Path(tmp_path))
            logger.info("DOCX converted with LibreOffice (%s bytes)", len(pdf))
            return pdf
        except ConversionError:
            # LibreOffice is installed but failed: surface the real error so the
            # admin can retry/fix, rather than publishing a degraded PDF.
            raise
        except Exception:
            logger.exception("LibreOffice conversion failed unexpectedly")
            raise
        finally:
            if tmp_path:
                try:
                    os.unlink(tmp_path)
                except OSError:
                    pass

    # Fallback for environments without LibreOffice (local dev only).
    logger.warning("LibreOffice not found; using fallback DOCX->PDF renderer (reduced fidelity)")
    return _convert_docx_stream_python(io.BytesIO(data), title)


def convert_docx_file(path: str | Path, title: str = "") -> bytes:
    with open(path, "rb") as handle:
        return convert_docx_stream(handle, title)


def write_temp_docx(fileobj: BinaryIO) -> str:
    fd, path = tempfile.mkstemp(prefix="docx-source-", suffix=".docx")
    try:
        with os.fdopen(fd, "wb") as out:
            fileobj.seek(0)
            while True:
                chunk = fileobj.read(256 * 1024)
                if not chunk:
                    break
                out.write(chunk)
        return path
    except Exception:
        try:
            os.unlink(path)
        except OSError:
            pass
        raise


