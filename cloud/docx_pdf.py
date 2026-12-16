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


def _para_text_with_syms(para) -> str:
    # include w:sym (e.g. Greek sigma) and normal text
    W = '{http://schemas.openxmlformats.org/wordprocessingml/2006/main}'
    parts = []
    for node in para._p.iter():
        tag = node.tag.split('}')[-1]
        if tag == 't' and node.text:
            parts.append(node.text)
        elif tag == 'sym':
            ch = node.get(W + 'char')
            if ch:
                try:
                    parts.append(chr(int(ch, 16)))
                except ValueError:
                    pass
        elif tag in ('br', 'cr'):
            parts.append('\n')
        elif tag == 'tab':
            parts.append('\t')
    return ''.join(parts).strip()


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
    runs = [r for r in (paragraph.runs or []) if (r.text or "").strip()]
    bold = bool(runs) and all(r.bold is True for r in runs)
    size = next((float(r.font.size.pt) for r in runs if r.font.size), 11.0)
    return max(7.0, min(size, 26.0)), max(10, int(size * 1.35) + 2), "bold" if bold else "normal" 


def _run_rgb(run):
    try:
        color = run.font.color
        if color is not None and color.rgb is not None:
            rgb = str(color.rgb)
            if len(rgb) == 6:
                return tuple(int(rgb[i:i+2], 16) / 255.0 for i in (0, 2, 4))
    except Exception:
        pass
    return None


def _hex_rgb(value: str | None):
    if not value:
        return None
    v = str(value).strip().lstrip('#')
    if len(v) == 6 and v.lower() != 'auto':
        try:
            return tuple(int(v[i:i+2], 16) / 255.0 for i in (0, 2, 4))
        except ValueError:
            return None
    return None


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
        from docx.text.paragraph import Paragraph as DocxParagraph
        from docx.table import Table as DocxTable
        from reportlab.lib import colors
        from reportlab.lib.enums import TA_CENTER, TA_JUSTIFY, TA_LEFT, TA_RIGHT
        from reportlab.lib.pagesizes import A4
        from reportlab.lib.styles import ParagraphStyle
        from reportlab.lib.units import mm
        from reportlab.platypus import (
            Image,
            KeepTogether,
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
    doc = SimpleDocTemplate(
        output, pagesize=A4,
        leftMargin=18 * mm, rightMargin=18 * mm,
        topMargin=16 * mm, bottomMargin=16 * mm,
        title=title or "Lesson",
    )

    style_cache: dict[tuple, ParagraphStyle] = {}

    def style_for(font_size: float, leading: int, weight: str, align: str, shaped: bool, color=None):
        color = color or (0, 0, 0)
        key = (round(font_size,2), leading, weight, align, shaped, tuple(round(c,4) for c in color))
        if key not in style_cache:
            rtl = align == "right" and not shaped
            amap = {"left": TA_LEFT, "right": TA_RIGHT, "center": TA_CENTER, "justify": TA_JUSTIFY}
            style_cache[key] = ParagraphStyle(
                f"s{len(style_cache)}",
                fontName=bold_font if weight == "bold" else regular,
                fontSize=font_size,
                leading=leading,
                spaceBefore=1,
                spaceAfter=3,
                textColor=colors.Color(*color),
                wordWrap="RTL" if rtl else None,
                alignment=amap.get(align, TA_LEFT),
            )
        return style_cache[key]

    def para_markup(para) -> str:
        parts = []
        W = '{http://schemas.openxmlformats.org/wordprocessingml/2006/main}'
        for node in para._p.iter():
            tag = node.tag.split('}')[-1]
            if tag == 'r':
                run_obj = None
                for run in para.runs:
                    if run._r is node:
                        run_obj = run
                        break
                txt = ''
                for child in node:
                    ctag = child.tag.split('}')[-1]
                    if ctag == 't' and child.text:
                        txt += child.text
                    elif ctag == 'sym':
                        ch = child.get(W + 'char')
                        if ch:
                            try:
                                txt += chr(int(ch, 16))
                            except ValueError:
                                pass
                    elif ctag in ('br','cr'):
                        txt += '\n'
                    elif ctag == 'tab':
                        txt += '    '
                if not txt:
                    continue
                rendered, _ = _display_text(_escape(txt))
                if run_obj is not None:
                    if run_obj.bold:
                        rendered = f"<b>{rendered}</b>"
                    if run_obj.italic:
                        rendered = f"<i>{rendered}</i>"
                    rgb = _run_rgb(run_obj)
                    if rgb:
                        rendered = f'<font color="#{int(rgb[0]*255):02X}{int(rgb[1]*255):02X}{int(rgb[2]*255):02X}">{rendered}</font>'
                parts.append(rendered)
        return ''.join(parts).strip()

    def visual_paragraph(para, force_center=False):
        raw = _para_text_with_syms(para)
        if not raw:
            return None
        markup = para_markup(para) or _escape(raw)
        size, leading, weight = _paragraph_style(para)
        is_ar = _arabic_ratio(raw) > 0.3
        align = "center" if force_center else ("right" if is_ar else "left")
        has_markup = '<b>' in markup or '<font' in markup
        st_weight = "normal" if has_markup else weight
        _, shaped = _display_text(raw)
        if is_ar and not shaped:
            markup, shaped = _display_text(_escape(raw))
            if weight == 'bold':
                markup = f"<b>{markup}</b>"
        return Paragraph(markup, style_for(size, leading, st_weight, align, shaped))

    def cell_paragraphs(cell):
        out = []
        for para in cell.paragraphs:
            vp = visual_paragraph(para)
            if vp is not None:
                out.append(vp)
        return out or [Paragraph("&nbsp;", style_for(10, 13, "normal", "left", False))]

    def cell_fill(cell):
        try:
            tc = cell._tc
            tcPr = tc.tcPr
            if tcPr is None:
                return None
            W = '{http://schemas.openxmlformats.org/wordprocessingml/2006/main}'
            shd = None
            for el in tcPr.iter(W + 'shd'):
                shd = el
                break
            if shd is None:
                return None
            return _hex_rgb(shd.get(W + 'fill'))
        except Exception:
            return None

    story = []
    seen_texts = set()
    try:
        for element in document.element.body.iterchildren():
            tag = element.tag.split("}")[-1]
            if tag == "p":
                para = DocxParagraph(element, document)
                raw = _para_text_with_syms(para)
                norm = raw.strip()
                if norm and norm in seen_texts:
                    continue
                if norm:
                    seen_texts.add(norm)
                vp = visual_paragraph(para)
                if vp is not None:
                    story.append(vp)
            elif tag == "tbl":
                table = DocxTable(element, document)
                rows = []
                row_fills = []
                max_cols = 0
                for row in table.rows:
                    cells = []
                    fills = []
                    for cell in row.cells:
                        fills.append(cell_fill(cell))
                        flow = []
                        flow.extend(cell_paragraphs(cell))
                        W = '{http://schemas.openxmlformats.org/wordprocessingml/2006/main}'
                        for tx in cell._tc.iter(W + 'txbxContent'):
                            for p_el in tx.iter(W + 'p'):
                                p_obj = DocxParagraph(p_el, cell)
                                raw = _para_text_with_syms(p_obj)
                                if not raw:
                                    continue
                                norm = raw.strip()
                                if norm in seen_texts:
                                    continue
                                vp = visual_paragraph(p_obj, force_center=True)
                                if vp is not None:
                                    flow.append(vp)
                                    seen_texts.add(norm)
                        dedup = []
                        seen_local = set()
                        for item in flow:
                            key = getattr(item, 'getPlainText', lambda: str(id(item)))()
                            if key in seen_local:
                                continue
                            seen_local.add(key)
                            dedup.append(item)
                        cells.append(dedup or [Paragraph("&nbsp;", style_for(10,13,'normal','left',False))])
                    rows.append(cells)
                    row_fills.append(fills)
                    max_cols = max(max_cols, len(cells))
                if rows:
                    for r in rows:
                        while len(r) < max_cols:
                            r.append([Paragraph("&nbsp;", style_for(10,13,'normal','left',False))])
                    for rf in row_fills:
                        while len(rf) < max_cols:
                            rf.append(None)
                    col_w = (174 * mm) / max(1, max_cols)
                    pdf_table = Table(rows, colWidths=[col_w] * max_cols)
                    ts = [
                        ('VALIGN', (0,0), (-1,-1), 'MIDDLE'),
                        ('LEFTPADDING', (0,0), (-1,-1), 8),
                        ('RIGHTPADDING', (0,0), (-1,-1), 8),
                        ('TOPPADDING', (0,0), (-1,-1), 8),
                        ('BOTTOMPADDING', (0,0), (-1,-1), 10),
                        ('BOX', (0,0), (-1,-1), 0.75, colors.Color(0.4,0.4,0.4)),
                        ('INNERGRID', (0,0), (-1,-1), 0.5, colors.Color(0.6,0.6,0.6)),
                    ]
                    for ri, rf in enumerate(row_fills):
                        for ci, fill in enumerate(rf[:max_cols]):
                            if fill:
                                ts.append(('BACKGROUND', (ci,ri), (ci,ri), colors.Color(*fill)))
                    pdf_table.setStyle(TableStyle(ts))
                    story.append(KeepTogether(pdf_table))
                    story.append(Spacer(1, 10))
            elif tag == "br":
                story.append(PageBreak())
    except ConversionError:
        raise
    except Exception as exc:
        raise ConversionError(f"?chec de lecture du contenu DOCX : {exc}") from exc

    if not story:
        W = '{http://schemas.openxmlformats.org/wordprocessingml/2006/main}'
        seen = set()
        for t in document.element.body.iter(W + 't'):
            if t.text and t.text.strip():
                norm = t.text.strip()
                if norm in seen: continue
                seen.add(norm)
                rendered, shaped = _display_text(_escape(norm))
                align = "right" if _arabic_ratio(norm) > 0.3 else "left"
                story.append(Paragraph(rendered, style_for(11, 15, 'normal', align, shaped)))
    if not story:
        raise ConversionError("Le document DOCX ne contient aucun texte ? convertir.")

    for width, height, stream in _image_streams(document):
        max_w, max_h = 170 * mm, 220 * mm
        scale = min(1.0, max_w / max(1,width), max_h / max(1,height))
        try:
            story.append(Spacer(1, 4))
            story.append(Image(stream, width=width * scale, height=height * scale))
        except Exception:
            continue

    try:
        doc.build(story)
    except Exception as exc:
        raise ConversionError(f"?chec de g?n?ration du PDF : {exc}") from exc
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


