"""PowerPoint export of a CV.

A PPTX is the most faithful "editable elsewhere" file we can produce: every text
box, rule and image arrives as a separate object, so the same file can be edited
in PowerPoint, LibreOffice or imported into Canva as an editable design.

The geometry is not guessed in millimetres: ``src/index.css`` lays the sheet out
at 794 x 1123 CSS pixels (A4 at 96 dpi), so every measurement below is quoted in
those pixels and converted once, here. That keeps the deck and the on-screen
Modern Blue preview in step, and it is why a change to the CSS should be copied
into the constants rather than eyeballed after a render.

Canva re-lays out an imported deck and drops small standalone objects, so every
bullet and reference number is text inside its own block, never a 4 px shape.
Modern Blue, Navy Circle and Slate Rail each have their own slide builder here.
The portrait is a picture-filled shape sitting in the navy mat: Canva imports an
image-filled shape as a frame, so the photo can still be moved and cropped after
the import instead of arriving as one flat picture.
"""

from __future__ import annotations

import io
import math
from collections.abc import Sequence
from datetime import date
from functools import lru_cache
from pathlib import Path
from typing import NamedTuple

from PIL import Image, ImageDraw, ImageFont, ImageOps, UnidentifiedImageError
from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_SHAPE
from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
from pptx.oxml.ns import qn
from pptx.oxml.xmlchemy import OxmlElement
from pptx.util import Mm, Pt

from .schemas import CVOut
from .util import long_date

# --------------------------------------------------------------------- palette
NAVY_RGB = (0x10, 0x2B, 0x50)
NAVY = RGBColor(*NAVY_RGB)
INK = RGBColor(0x2D, 0x3D, 0x52)
MUTED = RGBColor(0x5A, 0x6B, 0x80)
SOFT = RGBColor(0x46, 0x5A, 0x72)  # "Company:" line under a role
ROLE = RGBColor(0x2B, 0x3D, 0x55)  # "Position applied for" line
LABEL = RGBColor(0x4C, 0x5F, 0x78)  # the regular "Position applied for:" label
DATE = RGBColor(0x33, 0x46, 0x5D)  # date prefix inside a role heading
SIDEBAR = RGBColor(0xE9, 0xF1, 0xF8)
BAND = RGBColor(0xDB, 0xE7, 0xF4)
RULE = RGBColor(0xB9, 0xCD, 0xE0)
CERT_LINE = RGBColor(0xCC, 0xD8, 0xE4)
CERT_BG = RGBColor(0xF4, 0xF8, 0xFC)
FOOTER = RGBColor(0x8B, 0x97, 0xA7)
WHITE = RGBColor(0xFF, 0xFF, 0xFF)

# Slate Rail (`.cv-muth`): a slate rail, near-black headings, muted grey lines.
MUTH_RAIL = RGBColor(0xBC, 0xC6, 0xD6)
MUTH_PHOTO_BG = (0xE8, 0xED, 0xF4)
MUTH_INK = RGBColor(0x1D, 0x1C, 0x21)
MUTH_HEAD = RGBColor(0x17, 0x16, 0x1A)
MUTH_MUTED = RGBColor(0x55, 0x54, 0x5A)
MUTH_BODY = RGBColor(0x33, 0x32, 0x3A)
MUTH_SPINE = RGBColor(0xC6, 0xCC, 0xD7)
MUTH_DOT = RGBColor(0x8F, 0x9A, 0xA9)

# -------------------------------------------------------------------- geometry
# Everything here is CSS pixels (the 794-wide sheet); `_mm` converts to the
# slide. Values follow `.cv-modern` in src/index.css.
PX_PER_MM = 794 / 210


def _mm(px: float) -> Mm:
    return Mm(px / PX_PER_MM)


def _pt(px: float) -> Pt:
    # 1 CSS px is 0.75 pt at the 96 dpi the sheet is measured at.
    return Pt(px * 0.75)


PAGE_W = 794
PAGE_H = 1123
PAD_LEFT = 12
PAD_TOP = 12
PAD_RIGHT = 22
PAD_BOTTOM = 20

# `.cv-muth` (Slate Rail), CSS px. The rail is 246 wide with a 130px arch; the
# main column starts at 314 and is 444 wide.
M_RAIL_LEFT = 26
M_RAIL_W = 246
M_RAIL_ARCH = 130
M_TAB_W = 66
M_TAB_H = 218
M_PHOTO = 188
M_PHOTO_TOP = 69
M_RAIL_PAD_LEFT = 37
M_RAIL_PAD_RIGHT = 26
M_MAIN_LEFT = 314
M_MAIN_W = 444
M_MAIN_TOP = 130

CARD_W = 236
CARD_RADIUS = 22
CARD_PAD = 14
GUTTER = 22

MAIN_LEFT = PAD_LEFT + CARD_W + GUTTER  # 270
MAIN_W = PAGE_W - PAD_RIGHT - MAIN_LEFT  # 502
MAIN_PAD_TOP = 18
HEAD_PAD_TOP = 16
HEAD_PAD_BOTTOM = 24

PHOTO_H = 200
PHOTO_PAD = 6
PHOTO_RADIUS = 14
PHOTO_INNER_RADIUS = 9

BAND_H = 26
BAND_GAP = 8  # h3 margin-bottom
SECTION_GAP = 14  # .cv-section margin-bottom
ASIDE_PAD_BOTTOM = 16  # aside sections carry a rule and 16px of space
ITEM_GAP = 11  # main .cv-item margin-bottom
BULLET_INDENT = 17  # ul padding-left 14 + li padding-left 3

# `.cv-certificate-page`: a 26/28px margin, one band, then a 3 x 2 grid.
CERT_PAD_TOP = 26
CERT_PAD_X = 28
CERT_GAP = 12
CERT_PAD_BOTTOM = 28
CERT_PER_PAGE = 4

NAME_SIZE = 40
ROLE_SIZE = 13
BAND_SIZE = 12
ENTRY_SIZE = 13
BODY_SIZE = 11.3
CONTACT_SIZE = 11.2
REF_SIZE = 10.8
# Short courses print the name, then the year on the next line at 82%.
COURSE_YEAR_SIZE = BODY_SIZE * 0.82
COURSE_YEAR_LINE = COURSE_YEAR_SIZE * 1.4
COURSE_GAP = 6  # between two entries
COURSE_YEAR_GAP = 3  # between a name and its year

NAME_LINE = NAME_SIZE * 1.05
ROLE_LINE = ROLE_SIZE * 1.5
BAND_LINE = BAND_SIZE * 1.5
ENTRY_LINE = ENTRY_SIZE * 1.35
BODY_LINE = BODY_SIZE * 1.55
CONTACT_LINE = CONTACT_SIZE * 1.55
REF_LINE = REF_SIZE * 1.5
LANG_ROW = 5 + 16.8 + 5

Run = tuple[str, bool, RGBColor]

# ------------------------------------------------------------- Navy Circle spec
# `.cv-navy` in src/index.css: a hard-stop rail at 286px, a 158px head, and
# 937px columns. Every number is that stylesheet in CSS pixels.
NAVY_RAIL = RGBColor(0x14, 0x34, 0x4F)
NAVY_HEAD_LINE = RGBColor(0x14, 0x34, 0x4F)
NAVY_ROLE_TEXT = RGBColor(0x4A, 0x60, 0x76)
NAVY_BODY_TEXT = RGBColor(0x33, 0x46, 0x5A)
NAVY_SIDE_TEXT = RGBColor(0xEA, 0xF2, 0xFA)
NAVY_SIDE_SOFT = RGBColor(0xC6, 0xD9, 0xEA)
NAVY_CONTACT_TEXT = RGBColor(0xDB, 0xEA, 0xF7)
NAVY_HEAD_RULE = RGBColor(0xD7, 0xE1, 0xEB)
NAVY_SPINE = RGBColor(0xCF, 0xDC, 0xE8)
# rgba(255,255,255,.18) and .22 painted over #14344f, flattened for PPTX.
NAVY_HAIRLINE = RGBColor(0x3E, 0x59, 0x6F)
NAVY_LANG_RULE = RGBColor(0x48, 0x61, 0x75)
NAVY_FOOTER_TEXT = RGBColor(0xB9, 0xC9, 0xD8)
NAVY_PHOTO_BACK = (0xDB, 0xE7, 0xF3)

NAVY_RAIL_W = 286
NAVY_HEAD_H = 158
NAVY_ASIDE_PAD = 22
NAVY_ASIDE_W = NAVY_RAIL_W - NAVY_ASIDE_PAD * 2  # 242
NAVY_MAIN_LEFT = NAVY_RAIL_W + 26  # 312
NAVY_MAIN_W = PAGE_W - NAVY_RAIL_W - 26 - 30  # 452
NAVY_FLOOR = NAVY_HEAD_H + 937 - 18  # 1077: the columns' own bottom padding

NAVY_PHOTO = 118
NAVY_PHOTO_RING = 4

N_NAME = 31
N_ROLE = 14
N_H3 = 11.5
N_H3_SIDE = 12
N_H4 = 11
N_BODY = 9.5
N_SIDE = 9
N_SKILL = 8.5

N_NAME_LINE = N_NAME * 1.15
N_ROLE_LINE = N_ROLE * 1.45
N_H3_LINE = N_H3 * 1.15
N_H3_SIDE_LINE = N_H3_SIDE * 1.15
N_H4_LINE = N_H4 * 1.35
N_BODY_LINE = N_BODY * 1.5
N_PROFILE_LINE = N_BODY * 1.6
N_SIDE_LINE = N_SIDE * 1.5
N_LANG_ROW = 5 + N_SIDE * 1.15 + 5 + 1
N_REF_LINE = N_SIDE * 1.15 + 3



def _sentence_list(items: list[str]) -> str:
    """"A, B and C." — the rule the preview and the print view share."""
    if not items:
        return ""
    if len(items) == 1:
        return f"{items[0]}."
    return f"{', '.join(items[:-1])} and {items[-1]}."


def _clean(value: str | None) -> str:
    return (value or "").strip()


# ------------------------------------------------------------------- measuring
# The deck is Arial, which Liberation Sans matches metric for metric, so PIL can
# predict the browser's line breaks and every block reserves the height it will
# really paint. Without a usable font the estimate is rough but never crashes.
_FONT_PATHS = {
    False: (
        "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",
        "/usr/share/fonts/liberation-sans-fonts/LiberationSans-Regular.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    ),
    True: (
        "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
        "/usr/share/fonts/liberation-sans-fonts/LiberationSans-Bold.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
    ),
}


@lru_cache(maxsize=32)
def _font(size: int, bold: bool) -> ImageFont.FreeTypeFont | None:
    for path in _FONT_PATHS[bold]:
        if Path(path).exists():
            try:
                return ImageFont.truetype(path, size)
            except OSError:  # pragma: no cover - unreadable system font
                continue
    return None


def _text_width(text: str, size: float, bold: bool = False) -> float:
    font = _font(max(1, round(size * 4)), bold)
    if font is None:  # pragma: no cover - no system font in the image
        return len(text) * size * (0.55 if bold else 0.52)
    return font.getlength(text) / 4


def _wrap(text: str, width: float, size: float, bold: bool = False) -> list[str]:
    words = text.split()
    if not words:
        return []
    lines: list[str] = []
    current = words[0]
    for word in words[1:]:
        candidate = f"{current} {word}"
        if _text_width(candidate, size, bold) <= width:
            current = candidate
        else:
            lines.append(current)
            current = word
    lines.append(current)
    return lines


def _line_count(text: str, width: float, size: float, bold: bool = False) -> int:
    """How many lines a (possibly multi-line) string paints at this width."""
    total = 0
    for chunk in text.split("\n"):
        total += max(1, len(_wrap(chunk, width, size, bold)))
    return total


# --------------------------------------------------------------------- shapes
def _strip_theme_style(shape) -> None:
    """Drop <p:style>, whose effectRef paints a drop shadow in LibreOffice and
    Canva even though every fill and line is set explicitly."""
    element = shape._element
    for child in list(element):
        if child.tag.endswith("}style"):
            element.remove(child)


def _rect(slide, *, left, top, width, height, fill, line=None):
    shape = slide.shapes.add_shape(
        MSO_SHAPE.RECTANGLE, _mm(left), _mm(top), _mm(width), _mm(height)
    )
    _strip_theme_style(shape)
    shape.fill.solid()
    shape.fill.fore_color.rgb = fill
    if line is None:
        shape.line.fill.background()
    else:
        shape.line.color.rgb = line
        shape.line.width = _pt(1)
    shape.shadow.inherit = False
    return shape


def _round_rect(slide, *, left, top, width, height, fill, radius):
    shape = slide.shapes.add_shape(
        MSO_SHAPE.ROUNDED_RECTANGLE, _mm(left), _mm(top), _mm(width), _mm(height)
    )
    _strip_theme_style(shape)
    shape.fill.solid()
    shape.fill.fore_color.rgb = fill
    shape.line.fill.background()
    shape.shadow.inherit = False
    try:
        # pptx wants the radius as a share of the shorter side.
        shape.adjustments[0] = min(0.5, radius / min(width, height))
    except (IndexError, ValueError):  # pragma: no cover - older python-pptx
        pass
    return shape


def _ellipse(slide, *, left, top, width, height, fill, line=None, line_width=1.0):
    shape = slide.shapes.add_shape(
        MSO_SHAPE.OVAL, _mm(left), _mm(top), _mm(width), _mm(height)
    )
    _strip_theme_style(shape)
    shape.fill.solid()
    shape.fill.fore_color.rgb = fill
    if line is None:
        shape.line.fill.background()
    else:
        shape.line.color.rgb = line
        shape.line.width = _pt(line_width)
    shape.shadow.inherit = False
    return shape


def _freeform(slide, points: Sequence[tuple[float, float]], *, fill):
    """A filled polygon whose coordinates are CSS pixels.

    The Slate Rail has a single rounded corner on the rail and another on the
    top-right tab; a rounded rectangle rounds all four, so the outline is drawn
    directly. Coordinates stay in px and the builder scales them to EMU.
    """
    builder = slide.shapes.build_freeform(points[0][0], points[0][1], scale=9525)
    builder.add_line_segments(list(points[1:]), close=True)
    shape = builder.convert_to_shape()
    _strip_theme_style(shape)
    shape.fill.solid()
    shape.fill.fore_color.rgb = fill
    shape.line.fill.background()
    shape.shadow.inherit = False
    return shape


def _hanging(paragraph, millimetres) -> None:
    """Bullet glyph at the margin, wrapped lines aligned after it."""
    props = paragraph._p.get_or_add_pPr()
    props.set("marL", str(int(millimetres)))
    props.set("indent", str(int(-millimetres)))


def _style_run(run, *, size, bold, color, italic=False, spacing=0.0) -> None:
    run.font.name = "Arial"
    run.font.size = _pt(size)
    run.font.bold = bold
    run.font.italic = italic
    run.font.color.rgb = color
    if spacing:
        # Character spacing counts hundredths of a point.
        run._r.get_or_add_rPr().set("spc", str(round(spacing * 0.75 * 100)))


def _text(
    slide,
    *,
    left,
    top,
    width,
    height,
    paragraphs: Sequence[str | Sequence[Run]],
    size,
    color=INK,
    line=None,
    bold=False,
    italic=False,
    align=PP_ALIGN.LEFT,
    anchor=MSO_ANCHOR.TOP,
    spacing=0.0,
    caps=False,
):
    """One text box; each entry of ``paragraphs`` is a line, and a line may be a
    list of runs so a label stays regular while its value is bold."""
    line_height = line if line is not None else size * 1.22
    # A browser splits the leading evenly above and below the glyphs; PowerPoint
    # and LibreOffice pin the descender to the bottom of an exact line box. Lift
    # the box by the half-leading they disagree about so both land on the CSS
    # baseline.
    top = top - (line_height - 1.117 * size) / 2
    box = slide.shapes.add_textbox(_mm(left), _mm(top), _mm(width), _mm(height))
    frame = box.text_frame
    frame.word_wrap = True
    frame.margin_left = 0
    frame.margin_right = 0
    frame.margin_top = 0
    frame.margin_bottom = 0
    frame.vertical_anchor = anchor
    for index, spec in enumerate(paragraphs):
        paragraph = frame.paragraphs[0] if index == 0 else frame.add_paragraph()
        paragraph.alignment = align
        paragraph.line_spacing = _pt(line_height)
        paragraph.space_before = Pt(0)
        paragraph.space_after = Pt(0)
        runs: Sequence[Run] = [(spec, bold, color)] if isinstance(spec, str) else spec
        for text, run_bold, run_color in runs:
            if not text:
                continue
            run = paragraph.add_run()
            run.text = text.upper() if caps else text
            _style_run(run, size=size, bold=run_bold, color=run_color,
                       italic=italic, spacing=spacing)
    return box


def _section_title(slide, *, left, top, width, title, share: float = 0.42) -> float:
    """Navy chip on a light band; returns the top of the section's content.

    Every main chip is the same width as "Work experience" (42%); the sidebar's
    chips are wider (85% of the inner card), as in the reference.
    """
    chip_w = width * share
    _rect(slide, left=left, top=top, width=width, height=BAND_H, fill=BAND)
    _rect(slide, left=left, top=top, width=chip_w, height=BAND_H, fill=NAVY)
    _text(
        slide,
        left=left + 10,
        top=top,
        width=chip_w - 20,
        height=BAND_H,
        paragraphs=[title],
        size=BAND_SIZE,
        bold=True,
        color=WHITE,
        line=BAND_LINE,
        anchor=MSO_ANCHOR.MIDDLE,
        spacing=0.2,
    )
    return top + BAND_H + BAND_GAP


def _footer(slide, page: int, total: int, *, navy: bool = False) -> None:
    """`.cv-paper footer`: 7px grey page number at the bottom-left."""
    _text(slide, left=18, top=PAGE_H - 16, width=200, height=8.4,
          paragraphs=[f"Page {page} of {total}"], size=7,
          color=NAVY_FOOTER_TEXT if navy else FOOTER, line=8.4)


def _certificate_grid(slide, images: Sequence[bytes], *, top: float, width: float) -> None:
    """Four documents, 2 across x 2 down, each letterboxed in its own cell."""
    grid_top = top + CERT_GAP
    grid_h = PAGE_H - CERT_PAD_BOTTOM - grid_top
    cell_w = (width - CERT_GAP) / 2
    cell_h = (grid_h - CERT_GAP) / 2
    for index, data in enumerate(images):
        left = CERT_PAD_X + (index % 2) * (cell_w + CERT_GAP)
        cell_top = grid_top + (index // 2) * (cell_h + CERT_GAP)
        _rect(slide, left=left, top=cell_top, width=cell_w, height=cell_h,
              fill=CERT_BG, line=CERT_LINE)
        try:
            with Image.open(io.BytesIO(data)) as image:
                source_w, source_h = image.size
        except (UnidentifiedImageError, OSError):
            continue
        # `object-fit: contain` inside the 1px border.
        scale = min((cell_w - 2) / source_w, (cell_h - 2) / source_h)
        drawn_w = source_w * scale
        drawn_h = source_h * scale
        slide.shapes.add_picture(
            io.BytesIO(data),
            _mm(left + (cell_w - drawn_w) / 2),
            _mm(cell_top + (cell_h - drawn_h) / 2),
            _mm(drawn_w),
            _mm(drawn_h),
        )


def _certificate_slide(prs, images: Sequence[bytes], *, page: int, total: int,
                       navy: bool = False) -> None:
    """One appendix sheet: the Certificates band and four photos, 2 across x 2."""
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    width = PAGE_W - CERT_PAD_X * 2
    if navy:
        # `.cv-navy.cv-certificate-page`: white sheet, a full-width navy chip.
        chip_h = N_H3 * 1.15 + 10
        _rect(slide, left=CERT_PAD_X, top=CERT_PAD_TOP, width=width, height=chip_h,
              fill=NAVY_RAIL)
        _text(slide, left=CERT_PAD_X + 10, top=CERT_PAD_TOP + 5, width=width - 20,
              height=N_H3 * 1.15, paragraphs=["Certificates"], size=N_H3, bold=True,
              color=WHITE, line=N_H3 * 1.15, spacing=1.1, caps=True)
        content_top = CERT_PAD_TOP + chip_h + 8
    else:
        content_top = _section_title(slide, left=CERT_PAD_X, top=CERT_PAD_TOP,
                                     width=width, title="Certificates")
    _certificate_grid(slide, images, top=content_top, width=width)
    _footer(slide, page, total, navy=navy)


# ---------------------------------------------------------------------- icons
_ICON_DIR = Path(__file__).resolve().parent / "assets" / "icons"


_PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"


@lru_cache(maxsize=16)
def _icon_png(name: str, white: bool = False) -> bytes | None:
    try:
        data = (_ICON_DIR / f"{name}.png").read_bytes()
    except OSError:  # pragma: no cover - asset stripped from the deploy
        return None
    # A file can exist and still be unreadable: an un-smudged Git LFS pointer or
    # a truncated copy. PowerPoint export must lose the glyph, not the document.
    if not data.startswith(_PNG_SIGNATURE):
        return None
    if not white:
        return data
    # The glyph is the alpha channel, so a white silhouette keeps the
    # antialiased edges. Needed on the navy rail, where a navy glyph is invisible.
    try:
        with Image.open(io.BytesIO(data)) as opened:
            icon = opened.convert("RGBA")
            solid = Image.new("L", icon.size, 255)
            recoloured = Image.merge("RGBA", (solid, solid, solid, icon.getchannel("A")))
            buffer = io.BytesIO()
            recoloured.save(buffer, format="PNG", optimize=True)
            return buffer.getvalue()
    except (UnidentifiedImageError, OSError):  # pragma: no cover - corrupt asset
        return data


def _icon(slide, name: str, *, left, top, size=12, white=False) -> bool:
    data = _icon_png(name, white)
    if data is None:
        return False
    try:
        slide.shapes.add_picture(
            io.BytesIO(data), _mm(left), _mm(top), _mm(size), _mm(size)
        )
    except (UnidentifiedImageError, OSError, ValueError):
        # Same rule as above: a damaged icon must not abort the whole export.
        return False
    return True


# ---------------------------------------------------------------------- photo
def _photo_png(
    data: bytes,
    cv: CVOut,
    width: int,
    height: int,
    *,
    bg: tuple[int, int, int] = NAVY_RGB,
    radius: int = PHOTO_INNER_RADIUS,
) -> bytes:
    """The portrait only: crop, zoom and rounded corners, no mat.

    The site renders the picture with `object-fit: cover`, an object-position
    from the crop slider and `transform: scale(zoom)`; this reproduces exactly
    that. The navy mat is a separate shape so Canva can keep the picture inside
    it as an editable frame.
    """
    zoom = min(3.0, max(0.5, float(cv.photo_zoom or 1.0)))
    pos_x = min(100.0, max(0.0, float(cv.photo_position_x)))
    pos_y = min(100.0, max(0.0, float(cv.photo_position_y)))

    with Image.open(io.BytesIO(data)) as opened:
        image = ImageOps.exif_transpose(opened)
        if image.mode in ("RGBA", "LA", "P"):
            rgba = image.convert("RGBA")
            flat = Image.new("RGB", rgba.size, (255, 255, 255))
            flat.paste(rgba, mask=rgba.getchannel("A"))
            image = flat
        else:
            image = image.convert("RGB")

    # object-fit: cover, then object-position, then scale about the box centre.
    cover = max(width / image.width, height / image.height)
    base_w = image.width * cover
    base_h = image.height * cover
    centre_x = (width - base_w) * pos_x / 100 + base_w / 2
    centre_y = (height - base_h) * pos_y / 100 + base_h / 2
    drawn_w = base_w * zoom
    drawn_h = base_h * zoom
    drawn_x = centre_x - drawn_w / 2
    drawn_y = centre_y - drawn_h / 2

    scale = 3  # ~290 dpi at the printed size
    # The mat sits behind the portrait, so a zoom below 1 shows the same frame
    # the browser shows around a scaled-down image.
    inner = Image.new("RGB", (round(width * scale), round(height * scale)), bg)
    scaled = image.resize(
        (max(1, round(drawn_w * scale)), max(1, round(drawn_h * scale))),
        Image.Resampling.LANCZOS,
    )
    inner.paste(scaled, (round(drawn_x * scale), round(drawn_y * scale)))

    mask = Image.new("L", inner.size, 0)
    ImageDraw.Draw(mask).rounded_rectangle(
        (0, 0, inner.width - 1, inner.height - 1),
        radius=round(radius * scale),
        fill=255,
    )
    canvas = Image.new("RGBA", inner.size, (0, 0, 0, 0))
    canvas.paste(inner, (0, 0), mask)

    buffer = io.BytesIO()
    canvas.save(buffer, format="PNG", optimize=True)
    return buffer.getvalue()


def _picture_frame(
    slide,
    data: bytes,
    *,
    left,
    top,
    width,
    height,
    radius=0.0,
    shape_type=MSO_SHAPE.ROUNDED_RECTANGLE,
    name: str = "Portrait",
):
    """A rounded shape filled with a picture, not a picture plus a mat.

    Canva imports an image-filled shape as a frame, which is what lets the
    portrait be dragged and zoomed inside its navy border after the import.
    python-pptx has no picture-fill API, so the `<a:blipFill>` is written by
    hand in the position the schema expects (after the geometry, before `ln`).
    """
    if shape_type is MSO_SHAPE.ROUNDED_RECTANGLE:
        shape = _round_rect(slide, left=left, top=top, width=width, height=height,
                            fill=WHITE, radius=radius)
    else:
        shape = slide.shapes.add_shape(
            shape_type, _mm(left), _mm(top), _mm(width), _mm(height)
        )
        _strip_theme_style(shape)
        shape.fill.solid()
        shape.fill.fore_color.rgb = WHITE
        shape.line.fill.background()
        shape.shadow.inherit = False
    shape.name = name
    # An empty text body would import into Canva as a stray text layer.
    text_body = shape._element.find(qn("p:txBody"))
    if text_body is not None:
        shape._element.remove(text_body)
    _image_part, rel_id = slide.part.get_or_add_image_part(io.BytesIO(data))

    sp_pr = shape._element.spPr
    for tag in ("a:noFill", "a:solidFill", "a:gradFill", "a:pattFill", "a:blipFill"):
        for existing in sp_pr.findall(qn(tag)):
            sp_pr.remove(existing)

    blip_fill = OxmlElement("a:blipFill")
    blip_fill.set("rotWithShape", "1")
    blip = OxmlElement("a:blip")
    blip.set(qn("r:embed"), rel_id)
    blip_fill.append(blip)
    stretch = OxmlElement("a:stretch")
    stretch.append(OxmlElement("a:fillRect"))
    blip_fill.append(stretch)
    sp_pr.insert_element_before(
        blip_fill, "a:ln", "a:effectLst", "a:effectDag", "a:scene3d", "a:sp3d", "a:extLst"
    )
    return shape


# --------------------------------------------------------------------- content
class _Entry(NamedTuple):
    heading: str
    runs: list[Run]
    company: str
    bullets: list[str]


def _approved_english(experience) -> str:
    """Only reviewed English may be printed, exactly as the preview decides."""
    source = _clean(experience.description_km)
    english = _clean(experience.description_en)
    if not source:
        return english
    return english if _clean(experience.source_snapshot) == source else ""


def _experience_entries(cv: CVOut) -> list[_Entry]:
    entries: list[_Entry] = []
    for item in cv.experiences:
        start = _clean(item.start)
        end = "Present" if item.current else _clean(item.end)
        period = f"{start}–{end}" if start and end else start or end
        title = _clean(item.title_en) or _clean(item.title_km)
        company = _clean(item.company)
        location = _clean(item.location)
        split = bool(title) and bool(company)
        role = ", ".join(part for part in (title, "" if split else company, location) if part)
        heading = f"{period} | {role}" if period and role else period or role
        bullets = [
            line.strip(" -•\t")
            for line in _approved_english(item).splitlines()
            if line.strip()
        ]
        if heading or company or bullets:
            runs: list[Run] = []
            if period:
                runs.append((f"{period} | ", True, DATE))
            if role:
                runs.append((role, True, NAVY))
            entries.append(
                _Entry(heading, runs, company if split else "", bullets)
            )
    return entries


def _entry_height(entry: _Entry, width: float) -> float:
    """Height of one job block, so a long CV stops instead of painting past A4."""
    height = 0.0
    if entry.runs:
        height += _line_count(entry.heading, width, ENTRY_SIZE) * ENTRY_LINE
    if entry.company:
        height += 5 + _line_count(f"Company: {entry.company}", width, BODY_SIZE) * BODY_LINE
    if entry.bullets:
        height += 5
        for index, bullet in enumerate(entry.bullets):
            height += _line_count(bullet, width - BULLET_INDENT, BODY_SIZE) * BODY_LINE
            if index < len(entry.bullets) - 1:
                height += 4
    return height


def _education_lines(cv: CVOut) -> list[tuple[str, str]]:
    lines: list[tuple[str, str]] = []
    for item in cv.education:
        start = _clean(item.start)
        end = _clean(item.end)
        period = f"{start}–{end}" if start and end and start != end else start or end
        school = _clean(item.institution)
        program = _clean(item.field) or _clean(item.level)
        detail = _clean(item.description)
        head = " — ".join(part for part in (school, program) if part)
        if detail:
            sentence = detail if school and school.lower() in detail.lower() else (
                ". ".join(part for part in (head, detail) if part)
            )
        else:
            sentence = head or "School"
        lines.append((period, sentence))
    return lines


def _course_lines(cv: CVOut) -> list[tuple[str, str]]:
    """``(name — provider, year)``. The year prints on its own line under the name."""
    lines: list[tuple[str, str]] = []
    for item in cv.certificates:
        name = _clean(item.name) or _clean(item.organization)
        if not name:
            continue
        provider = _clean(item.organization)
        body = f"{name} — {provider}" if provider and provider != name else name
        lines.append((body, _clean(item.date)))
    return lines


def _reference_line(reference) -> str:
    relationship = _clean(reference.relationship)
    organization = _clean(reference.organization)
    if not organization:
        return relationship
    if not relationship:
        return organization
    if organization.lower() in relationship.lower():
        return relationship
    return f"{relationship} · {organization}"


def _contact_rows(cv: CVOut) -> list[tuple[str, list[tuple[str, bool]]]]:
    rows: list[tuple[str, list[tuple[str, bool]]]] = []
    phone = _clean(cv.phone)
    if phone:
        parts = [(phone, False)]
        if cv.phone_telegram:
            parts.append(("(Telegram)", True))
        rows.append(("phone", parts))
    email = _clean(cv.email)
    if email:
        rows.append(("mail", [(email, False)]))
    birth = _clean(long_date(cv.birth_date))
    if birth:
        rows.append(("calendar", [(birth, False)]))
    address = _clean(cv.address_en) or _clean(cv.address_km)
    if address:
        rows.append(("pin", [(address, False)]))
    return rows


# ----------------------------------------------------------------------- build
def build_cv_pptx(
    cv: CVOut,
    photo_bytes: bytes | None = None,
    certificate_images: Sequence[bytes] | None = None,
    template: str = "",
) -> bytes:
    """Render the CV as an A4 PPTX and return the file bytes.

    ``template`` decides the layout. Modern Blue, Navy Circle and Slate Rail are
    drawn here; the remaining templates keep the Modern Blue deck, which the
    export dialog states plainly, because a wrong-but-close deck is better than
    a PowerPoint file that silently loses a volunteer's sections.
    """
    prs = Presentation()
    # Exact A4: 1123 CSS px is 297.018 mm, and a deck must be a true A4 sheet.
    prs.slide_width = Mm(210)
    prs.slide_height = Mm(297)
    style = (template or _clean(cv.template)).strip().lower()

    if style == "navy":
        slide = _navy_slide(prs, cv, photo_bytes)
    elif style == "muth":
        slide = _muth_slide(prs, cv, photo_bytes)
    else:
        slide = _modern_slide(prs, cv, photo_bytes)

    # ------------------------------------------------------- certificate appendix
    appendix = list(certificate_images or [])
    if appendix:
        sheets = [
            appendix[start : start + CERT_PER_PAGE]
            for start in range(0, len(appendix), CERT_PER_PAGE)
        ]
        total = len(sheets) + 1
        _footer(slide, 1, total, navy=style == "navy")
        for index, images in enumerate(sheets, start=2):
            _certificate_slide(prs, images, page=index, total=total, navy=style == "navy")

    buffer = io.BytesIO()
    prs.save(buffer)
    return buffer.getvalue()


def _modern_slide(prs, cv: CVOut, photo_bytes: bytes | None):
    """`.cv-modern`: rounded sidebar card, navy section bands."""
    slide = prs.slides.add_slide(prs.slide_layouts[6])  # blank

    aside_left = PAD_LEFT + CARD_PAD
    aside_w = CARD_W - CARD_PAD * 2
    main_w = MAIN_W
    card_h = PAGE_H - PAD_TOP - PAD_BOTTOM

    # ------------------------------------------------------------- sidebar card
    _round_rect(slide, left=PAD_LEFT, top=PAD_TOP, width=CARD_W, height=card_h,
                fill=SIDEBAR, radius=CARD_RADIUS)
    # The hairline belongs to the card: it runs 6px past it at top and bottom.
    _rect(slide, left=PAD_LEFT + CARD_W + 7, top=PAD_TOP - 6, width=1,
          height=card_h + 12, fill=RULE)

    # ---------------------------------------------------------------- masthead
    name = _clean(cv.name_en) or _clean(cv.name_km) or "Candidate"
    position = _clean(cv.position_en) or _clean(cv.position_km)

    name_top = PAD_TOP + HEAD_PAD_TOP
    _text(
        slide,
        left=MAIN_LEFT,
        top=name_top,
        width=main_w,
        height=NAME_LINE + 4,
        paragraphs=[name],
        size=NAME_SIZE,
        bold=True,
        color=NAVY,
        line=NAME_LINE,
        spacing=0.8,
        caps=True,
    )

    block_bottom = name_top + NAME_LINE
    if position:
        role_top = block_bottom + 12
        _text(
            slide,
            left=MAIN_LEFT,
            top=role_top,
            width=main_w,
            height=ROLE_LINE + 3,
            paragraphs=[[("Position applied for: ", False, LABEL), (position, True, NAVY)]],
            size=ROLE_SIZE,
            color=ROLE,
            line=ROLE_LINE,
        )
        block_bottom = role_top + ROLE_LINE

    head_bottom = block_bottom + HEAD_PAD_BOTTOM
    # Two-tone rule: a short heavy stroke continuing as a hairline.
    _rect(slide, left=MAIN_LEFT, top=head_bottom, width=main_w, height=1, fill=NAVY)
    _rect(slide, left=MAIN_LEFT, top=head_bottom - 1, width=70, height=4, fill=NAVY)

    # ------------------------------------------------------------- sidebar body
    side_top = PAD_TOP + CARD_PAD
    photo_drawn = False
    if photo_bytes:
        inner_w = aside_w - PHOTO_PAD * 2
        inner_h = PHOTO_H - PHOTO_PAD * 2
        try:
            portrait = _photo_png(photo_bytes, cv, inner_w, inner_h)
        except Exception:  # noqa: BLE001 - a broken image must not break the export
            portrait = None
        if portrait:
            # Mat and portrait stay separate: the big navy shape survives any
            # importer, and the picture-filled shape is what Canva turns into a
            # frame the photo can be moved inside.
            mat = _round_rect(slide, left=aside_left, top=side_top, width=aside_w,
                              height=PHOTO_H, fill=NAVY, radius=PHOTO_RADIUS)
            mat.name = "Portrait mat"
            # White keyline between the navy mat and the photo, as in the CSS.
            keyline = 3
            frame = _round_rect(slide, left=aside_left + PHOTO_PAD,
                                top=side_top + PHOTO_PAD, width=inner_w,
                                height=inner_h, fill=WHITE,
                                radius=PHOTO_INNER_RADIUS)
            frame.name = "Portrait keyline"
            _picture_frame(slide, portrait, left=aside_left + PHOTO_PAD + keyline,
                           top=side_top + PHOTO_PAD + keyline,
                           width=inner_w - keyline * 2,
                           height=inner_h - keyline * 2,
                           radius=PHOTO_INNER_RADIUS - 1)
            side_top += PHOTO_H + 16
            photo_drawn = True

    aside_first_top = side_top

    def close_aside(top: float, *, rule: bool = True) -> float:
        # Every aside section carries 16px of padding; only the last one drops
        # its hairline (`.cv-section:last-child { border-bottom: 0 }`).
        top += ASIDE_PAD_BOTTOM
        if not rule:
            return top
        _rect(slide, left=aside_left, top=top, width=aside_w, height=1, fill=RULE)
        return top + 1 + SECTION_GAP

    contact = _contact_rows(cv)
    if contact:
        side_top = _section_title(slide, left=aside_left, top=side_top,
                                  width=aside_w, share=0.85, title="Contact")
        # Without the glyph files the text can still start at the card edge.
        indent = 12 + 8 if _icon_png("phone") is not None else 0
        text_left = aside_left + indent
        text_w = aside_w - indent
        for index, (icon, parts) in enumerate(contact):
            _icon(slide, icon, left=aside_left, top=side_top + 2)
            row_top = side_top
            for text, italic in parts:
                count = 1 if italic else _line_count(text, text_w, CONTACT_SIZE)
                _text(slide, left=text_left, top=row_top, width=text_w,
                      height=count * CONTACT_LINE, paragraphs=[text],
                      size=CONTACT_SIZE, line=CONTACT_LINE, italic=italic)
                row_top += count * CONTACT_LINE
            side_top = row_top + (10 if index < len(contact) - 1 else 0)
        side_top = close_aside(side_top)

    languages = [item for item in cv.languages if _clean(item.name)][:4]
    if languages:
        side_top = _section_title(slide, left=aside_left, top=side_top,
                                  width=aside_w, share=0.85, title="Languages")
        for item in languages:
            _text(slide, left=aside_left, top=side_top + 5, width=aside_w * 0.6,
                  height=16.8, paragraphs=[_clean(item.name)], size=CONTACT_SIZE,
                  bold=True, line=16.8)
            proficiency = _clean(item.proficiency)
            if proficiency:
                _text(slide, left=aside_left, top=side_top + 5, width=aside_w,
                      height=16.8, paragraphs=[proficiency], size=CONTACT_SIZE,
                      color=MUTED, line=16.8, align=PP_ALIGN.RIGHT)
            side_top += LANG_ROW
        side_top = close_aside(side_top)

    references = [item for item in cv.references if _clean(item.name)][:3]
    if references:
        side_top = _section_title(slide, left=aside_left, top=side_top,
                                  width=aside_w, share=0.85, title="References")
        for index, item in enumerate(references, start=1):
            # The number rides in the name's own text box with a hanging indent:
            # a 16px-wide standalone box is small enough for Canva to drop.
            headings: Sequence[Run] = [
                (f"{index}-\t", True, NAVY),
                (_clean(item.name), True, NAVY),
            ]
            paragraphs: list[Sequence[Run]] = [headings]
            detail = _reference_line(item)
            if detail:
                paragraphs.append([(detail, False, MUTED)])
            phone = _clean(item.phone)
            if phone:
                paragraphs.append([(phone, False, MUTED)])
            email = _clean(item.email)
            if email:
                paragraphs.append([(email, False, MUTED)])
            box = _text(slide, left=aside_left, top=side_top, width=aside_w,
                        height=REF_LINE, paragraphs=[headings], size=REF_SIZE,
                        line=REF_LINE)
            _hanging(box.text_frame.paragraphs[0], _mm(16))
            line_top = side_top + REF_LINE + 1  # `.cv-ref` is a 1px-gap column
            for paragraph in paragraphs[1:]:
                _text(slide, left=aside_left + 16, top=line_top, width=aside_w - 16,
                      height=REF_LINE, paragraphs=[paragraph], size=REF_SIZE,
                      line=REF_LINE)
                line_top += REF_LINE + 1
            side_top += len(paragraphs) * REF_LINE + (len(paragraphs) - 1) + 11
        side_top = close_aside(side_top, rule=False)

    # --------------------------------------------------------------------- main
    cursor = head_bottom + 1 + MAIN_PAD_TOP
    # With a portrait, the first main section starts on the Contact line.
    if photo_drawn:
        cursor = max(cursor, aside_first_top)
    floor = PAGE_H - PAD_BOTTOM

    def fits(top: float, height: float) -> bool:
        return top + height <= floor

    profile = (
        (_clean(cv.profile_en) or _clean(cv.profile_km)) if cv.profile_enabled else ""
    )
    if profile:
        count = _line_count(profile, main_w, BODY_SIZE)
        height = BAND_H + BAND_GAP + count * BODY_LINE
        if fits(cursor, height + SECTION_GAP):
            cursor = _section_title(slide, left=MAIN_LEFT, top=cursor,
                                    width=main_w, title="About me")
            _text(slide, left=MAIN_LEFT, top=cursor, width=main_w,
                  height=count * BODY_LINE, paragraphs=[profile], size=BODY_SIZE,
                  line=BODY_LINE)
            cursor += count * BODY_LINE + SECTION_GAP

    entries = _experience_entries(cv)
    if entries:
        cursor = _section_title(slide, left=MAIN_LEFT, top=cursor,
                                width=main_w, title="Work experience")
        for index, entry in enumerate(entries):
            if not fits(cursor, _entry_height(entry, main_w) + 4):
                break
            if entry.runs:
                count = _line_count(entry.heading, main_w, ENTRY_SIZE)
                _text(slide, left=MAIN_LEFT, top=cursor, width=main_w,
                      height=count * ENTRY_LINE, paragraphs=[entry.runs],
                      size=ENTRY_SIZE, line=ENTRY_LINE, bold=True, color=NAVY)
                cursor += count * ENTRY_LINE
            if entry.company:
                company = f"Company: {entry.company}"
                count = _line_count(company, main_w, BODY_SIZE)
                cursor += 5
                _text(slide, left=MAIN_LEFT, top=cursor, width=main_w,
                      height=count * BODY_LINE,
                      paragraphs=[[("Company: ", True, NAVY), (entry.company, False, SOFT)]],
                      size=BODY_SIZE, color=SOFT, line=BODY_LINE)
                cursor += count * BODY_LINE
            if entry.bullets:
                cursor += 5
                for bullet_index, bullet in enumerate(entry.bullets):
                    count = _line_count(bullet, main_w - BULLET_INDENT, BODY_SIZE)
                    box = _text(slide, left=MAIN_LEFT, top=cursor, width=main_w,
                                height=count * BODY_LINE,
                                paragraphs=["•\t" + bullet], size=BODY_SIZE,
                                line=BODY_LINE)
                    _hanging(box.text_frame.paragraphs[0], _mm(BULLET_INDENT))
                    cursor += count * BODY_LINE
                    if bullet_index < len(entry.bullets) - 1:
                        cursor += 4
            if index < len(entries) - 1:
                cursor += ITEM_GAP
        cursor += SECTION_GAP

    def bullet_block(title: str, lines: list[tuple[str, str]]) -> None:
        nonlocal cursor
        if not lines:
            return
        texts = [f"{period}: {sentence}" if period else sentence for period, sentence in lines]
        heights = [_line_count(text, main_w - 14, BODY_SIZE) * BODY_LINE + 2 for text in texts]
        total = BAND_H + BAND_GAP + sum(heights) + (len(lines) - 1) * 4
        if not fits(cursor, total):
            return
        cursor = _section_title(slide, left=MAIN_LEFT, top=cursor,
                                width=main_w, title=title)
        for index, ((period, sentence), height) in enumerate(zip(lines, heights)):
            # A text bullet, not a 4px oval: Canva's importer discards shapes
            # that small, which is why the dots went missing on the re-import.
            runs: list[Run] = [("•\t", False, NAVY)]
            if period:
                runs.append((f"{period}: ", True, NAVY))
            runs.append((sentence, False, INK))
            box = _text(slide, left=MAIN_LEFT, top=cursor + 1, width=main_w,
                        height=height - 2, paragraphs=[runs], size=BODY_SIZE,
                        line=BODY_LINE)
            _hanging(box.text_frame.paragraphs[0], _mm(14))
            cursor += height
            if index < len(lines) - 1:
                cursor += 4
        cursor += SECTION_GAP

    def course_block(title: str, lines: list[tuple[str, str]]) -> None:
        """Name line, then the year under it in smaller grey — no bullet."""
        nonlocal cursor
        if not lines:
            return

        def entry_height(body: str, year: str) -> float:
            height = _line_count(body, main_w, BODY_SIZE) * BODY_LINE
            if year:
                height += COURSE_YEAR_GAP
                height += _line_count(year, main_w, COURSE_YEAR_SIZE) * COURSE_YEAR_LINE
            return height

        # The heading goes down even when the list is long, and entries stop at
        # the page edge one by one — the same way Work experience degrades. A
        # single failed fit test used to drop the whole section silently.
        if not fits(cursor, BAND_H + BAND_GAP):
            return
        cursor = _section_title(slide, left=MAIN_LEFT, top=cursor,
                                width=main_w, title=title)
        first = True
        for body, year in lines:
            height = entry_height(body, year) + (0 if first else COURSE_GAP)
            if not fits(cursor, height):
                break
            if not first:
                cursor += COURSE_GAP
            count = _line_count(body, main_w, BODY_SIZE)
            _text(slide, left=MAIN_LEFT, top=cursor, width=main_w,
                  height=count * BODY_LINE, paragraphs=[body], size=BODY_SIZE,
                  line=BODY_LINE, bold=True, color=NAVY)
            cursor += count * BODY_LINE
            if year:
                year_count = _line_count(year, main_w, COURSE_YEAR_SIZE)
                cursor += COURSE_YEAR_GAP
                _text(slide, left=MAIN_LEFT, top=cursor, width=main_w,
                      height=year_count * COURSE_YEAR_LINE, paragraphs=[year],
                      size=COURSE_YEAR_SIZE, line=COURSE_YEAR_LINE, color=LABEL)
                cursor += year_count * COURSE_YEAR_LINE
            first = False
        cursor += SECTION_GAP

    bullet_block("Education", _education_lines(cv))
    course_block("Short courses", _course_lines(cv))

    skills = [_clean(skill) for skill in cv.skills_en if _clean(skill)]
    note = _clean(cv.skills_note_en)
    if skills:
        text = _sentence_list(skills)
        count = _line_count(text, main_w, BODY_SIZE)
        note_count = _line_count(note, main_w, BODY_SIZE) if note else 0
        height = count * BODY_LINE + (5 + note_count * BODY_LINE if note else 0)
        if fits(cursor, BAND_H + BAND_GAP + height):
            cursor = _section_title(slide, left=MAIN_LEFT, top=cursor,
                                    width=main_w, title="Soft skills")
            _text(slide, left=MAIN_LEFT, top=cursor, width=main_w,
                  height=count * BODY_LINE, paragraphs=[text], size=BODY_SIZE,
                  line=BODY_LINE)
            if note:
                _text(slide, left=MAIN_LEFT, top=cursor + count * BODY_LINE + 5,
                      width=main_w, height=note_count * BODY_LINE,
                      paragraphs=[note], size=BODY_SIZE, color=SOFT, line=BODY_LINE)

    # The appendix and the save belong to `build_cv_pptx`: both templates share
    # the same certificate sheets and the same file wrapper.
    return slide


def _navy_slide(prs, cv: CVOut, photo_bytes: bytes | None):
    """`.cv-navy`: a full-height navy rail, a circular portrait, flat rules.

    The rail is one rectangle behind everything rather than a gradient: the CSS
    stop is at 286px with no bleed, so a flat shape is the same picture.
    """
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    _rect(slide, left=0, top=0, width=NAVY_RAIL_W, height=PAGE_H, fill=NAVY_RAIL)

    # ------------------------------------------------------------------ masthead
    name = _clean(cv.name_en) or _clean(cv.name_km) or "Candidate"
    position = _clean(cv.position_en) or _clean(cv.position_km)
    block_h = N_NAME_LINE + (8 + N_ROLE_LINE if position else 0)
    inner_h = NAVY_HEAD_H - 30 - 18  # padding: 30px top, 18px bottom
    top = 30 + max(0.0, (inner_h - block_h) / 2)
    _text(
        slide,
        left=NAVY_MAIN_LEFT,
        top=top,
        width=NAVY_MAIN_W,
        height=N_NAME_LINE + 4,
        paragraphs=[name],
        size=N_NAME,
        bold=True,
        color=NAVY_HEAD_LINE,
        line=N_NAME_LINE,
        spacing=0.3,
        caps=True,
    )
    if position:
        # The label is hidden in this template: only the position itself prints.
        _text(
            slide,
            left=NAVY_MAIN_LEFT,
            top=top + N_NAME_LINE + 8,
            width=NAVY_MAIN_W,
            height=N_ROLE_LINE + 2,
            paragraphs=[position],
            size=N_ROLE,
            bold=True,
            color=NAVY_ROLE_TEXT,
            line=N_ROLE_LINE,
        )

    # --------------------------------------------------------------------- rail
    aside_left = NAVY_ASIDE_PAD
    aside_w = NAVY_ASIDE_W
    cursor = float(NAVY_HEAD_H)

    if photo_bytes:
        portrait: bytes | None
        inner_size = NAVY_PHOTO - NAVY_PHOTO_RING * 2
        try:
            portrait = _photo_png(
                photo_bytes,
                cv,
                inner_size,
                inner_size,
                bg=NAVY_PHOTO_BACK,
                radius=inner_size // 2,
            )
        except Exception:  # noqa: BLE001 - a broken image must not break the export
            portrait = None
        if portrait:
            ring_left = (NAVY_RAIL_W - NAVY_PHOTO) / 2
            ring_top = cursor + 2  # `margin: 2px auto 22px`
            # The 4px white ring is its own oval: the picture frame is filled
            # with a blip, so anything transparent in the photo shows this ring.
            _ellipse(slide, left=ring_left, top=ring_top, width=NAVY_PHOTO,
                     height=NAVY_PHOTO, fill=WHITE)
            _picture_frame(
                slide,
                portrait,
                left=ring_left + NAVY_PHOTO_RING,
                top=ring_top + NAVY_PHOTO_RING,
                width=inner_size,
                height=inner_size,
                shape_type=MSO_SHAPE.OVAL,
                name="Portrait",
            )
            cursor = ring_top + NAVY_PHOTO + 22

    def side_title(top: float, title: str) -> float:
        """White heading with no rule; 6px padding + the h3's 8px margin."""
        _text(
            slide,
            left=aside_left,
            top=top,
            width=aside_w,
            height=N_H3_SIDE_LINE,
            paragraphs=[title],
            size=N_H3_SIDE,
            bold=True,
            color=WHITE,
            line=N_H3_SIDE_LINE,
            spacing=1.1,
            caps=True,
        )
        return top + N_H3_SIDE_LINE + 6 + 8

    def side_close(bottom: float) -> float:
        """13px of section padding, a white hairline, then the 18px margin."""
        line = bottom + 13
        _rect(slide, left=aside_left, top=line, width=aside_w, height=1,
              fill=NAVY_HAIRLINE)
        return line + 1 + 18

    contact = _contact_rows(cv)
    if contact:
        cursor = side_title(cursor, "Contact")
        indent = 12 + 7  # glyph plus the 7px flex gap
        text_w = aside_w - indent
        for index, (icon, parts) in enumerate(contact):
            _icon(slide, icon, left=aside_left, top=cursor + 2, white=True)
            row_top = cursor
            for text, italic in parts:
                count = 1 if italic else _line_count(text, text_w, N_SIDE)
                _text(slide, left=aside_left + indent, top=row_top, width=text_w,
                      height=count * N_SIDE_LINE, paragraphs=[text], size=N_SIDE,
                      color=NAVY_CONTACT_TEXT, line=N_SIDE_LINE, italic=italic)
                row_top += count * N_SIDE_LINE
            cursor = row_top + (10 if index < len(contact) - 1 else 0)
        cursor = side_close(cursor)

    languages = [item for item in cv.languages if _clean(item.name)][:4]
    if languages:
        cursor = side_title(cursor, "Languages")
        for item in languages:
            _text(slide, left=aside_left, top=cursor + 5, width=aside_w * 0.6,
                  height=N_SIDE * 1.15 + 2, paragraphs=[_clean(item.name)],
                  size=N_SIDE, bold=True, color=NAVY_SIDE_TEXT, line=N_SIDE * 1.15)
            proficiency = _clean(item.proficiency)
            if proficiency:
                _text(slide, left=aside_left, top=cursor + 5, width=aside_w,
                      height=N_SIDE * 1.15 + 2, paragraphs=[proficiency], size=N_SIDE,
                      color=NAVY_SIDE_SOFT, line=N_SIDE * 1.15, align=PP_ALIGN.RIGHT)
            _rect(slide, left=aside_left, top=cursor + N_LANG_ROW - 1, width=aside_w,
                  height=1, fill=NAVY_LANG_RULE)
            cursor += N_LANG_ROW
        cursor = side_close(cursor)

    references = [item for item in cv.references if _clean(item.name)][:3]
    if references:
        cursor = side_title(cursor, "References")
        for item in references:
            lines: list[Sequence[Run]] = [[(_clean(item.name), True, WHITE)]]
            detail = _reference_line(item)
            if detail:
                lines.append([(detail, False, NAVY_SIDE_SOFT)])
            if _clean(item.phone):
                lines.append([(_clean(item.phone), False, NAVY_SIDE_SOFT)])
            if _clean(item.email):
                lines.append([(_clean(item.email), False, NAVY_SIDE_SOFT)])
            top = cursor + 10  # `.cv-ref { margin: 10px 2px }`
            _text(slide, left=aside_left, top=top, width=aside_w,
                  height=len(lines) * N_REF_LINE, paragraphs=lines, size=N_SIDE,
                  line=N_REF_LINE)
            cursor = top + len(lines) * N_REF_LINE + 10
        cursor = side_close(cursor)

    # --------------------------------------------------------------------- main
    main_left = NAVY_MAIN_LEFT
    main_w = NAVY_MAIN_W
    cursor = float(NAVY_HEAD_H + 4)  # `main { padding: 4px 30px 18px 26px }`
    floor = float(NAVY_FLOOR)

    def fits(top: float, height: float) -> bool:
        return top + height <= floor

    def main_title(top: float, title: str) -> float:
        """Navy heading over a #d7e1eb rule; padding 6px, margin 8px."""
        _text(slide, left=main_left, top=top, width=main_w, height=N_H3_LINE,
              paragraphs=[title], size=N_H3, bold=True, color=NAVY_HEAD_LINE,
              line=N_H3_LINE, spacing=1.1, caps=True)
        line = top + N_H3_LINE + 6
        _rect(slide, left=main_left, top=line, width=main_w, height=1,
              fill=NAVY_HEAD_RULE)
        return line + 1 + 8

    profile = (
        (_clean(cv.profile_en) or _clean(cv.profile_km)) if cv.profile_enabled else ""
    )
    if profile:
        count = _line_count(profile, main_w, N_BODY)
        height = N_H3_LINE + 7 + 8 + count * N_PROFILE_LINE
        if fits(cursor, height + 18):
            cursor = main_title(cursor, "About me")
            _text(slide, left=main_left, top=cursor, width=main_w,
                  height=count * N_PROFILE_LINE, paragraphs=[profile], size=N_BODY,
                  color=NAVY_BODY_TEXT, line=N_PROFILE_LINE)
            cursor += count * N_PROFILE_LINE + 18

    entries = _experience_entries(cv)
    if entries:
        cursor = main_title(cursor, "Work experience")
        for index, entry in enumerate(entries):
            height = 0.0
            if entry.heading:
                height += _line_count(entry.heading, main_w - 22, N_H4) * N_H4_LINE
            if entry.bullets:
                height += 2
                for bullet in entry.bullets:
                    height += _line_count(bullet, main_w - 22 - BULLET_INDENT, N_BODY) * N_BODY_LINE
                height += 2 * (len(entry.bullets) - 1)
            if not fits(cursor, height + 10):
                break
            item_top = cursor
            # `border-left: 2px solid #cfdce8` on every item but the last.
            if index < len(entries) - 1:
                _rect(slide, left=main_left + 4, top=item_top, width=2,
                      height=height, fill=NAVY_SPINE)
            # The 10px ring dot rides on the spine, not in its own shape layer.
            _ellipse(slide, left=main_left - 4, top=item_top + 4, width=10, height=10,
                     fill=WHITE, line=NAVY_HEAD_LINE, line_width=2)
            text_left = main_left + 22  # 4px margin + 2px border + 18px padding
            text_w = main_w - 22
            if entry.heading:
                count = _line_count(entry.heading, text_w, N_H4)
                _text(slide, left=text_left, top=cursor, width=text_w,
                      height=count * N_H4_LINE, paragraphs=[entry.runs],
                      size=N_H4, bold=True, color=NAVY_HEAD_LINE, line=N_H4_LINE)
                cursor += count * N_H4_LINE
            if entry.bullets:
                cursor += 2
                for bullet_index, bullet in enumerate(entry.bullets):
                    count = _line_count(bullet, text_w - BULLET_INDENT, N_BODY)
                    box = _text(slide, left=text_left, top=cursor, width=text_w,
                                height=count * N_BODY_LINE,
                                paragraphs=["•\t" + bullet], size=N_BODY,
                                color=NAVY_BODY_TEXT, line=N_BODY_LINE)
                    _hanging(box.text_frame.paragraphs[0], _mm(BULLET_INDENT))
                    cursor += count * N_BODY_LINE
                    if bullet_index < len(entry.bullets) - 1:
                        cursor += 2
            if index < len(entries) - 1:
                cursor += 10  # `.cv-item` margin-bottom
        cursor += 18

    def bullet_block(title: str, lines: list[tuple[str, str]]) -> None:
        nonlocal cursor
        if not lines:
            return
        texts = [f"{period}: {sentence}" if period else sentence for period, sentence in lines]
        heights = [_line_count(text, main_w - 14, N_BODY) * N_BODY_LINE + 2 for text in texts]
        total = N_H3_LINE + 7 + 8 + sum(heights) + (len(lines) - 1) * 0
        if not fits(cursor, total):
            return
        cursor = main_title(cursor, title)
        for index, ((period, sentence), height) in enumerate(zip(lines, heights)):
            runs: list[Run] = [("•\t", False, NAVY_HEAD_LINE)]
            if period:
                runs.append((f"{period}: ", True, RGBColor(0x17, 0x20, 0x33)))
            runs.append((sentence, False, NAVY_BODY_TEXT))
            box = _text(slide, left=main_left, top=cursor + 1, width=main_w,
                        height=height - 2, paragraphs=[runs], size=N_BODY,
                        line=N_BODY_LINE)
            _hanging(box.text_frame.paragraphs[0], _mm(14))
            cursor += height
            if index < len(lines) - 1:
                cursor += 0
        cursor += 18

    def course_block(title: str, lines: list[tuple[str, str]]) -> None:
        """Name line, then the year under it in smaller grey — no bullet."""
        nonlocal cursor
        if not lines:
            return
        year_size = N_BODY * 0.82
        year_line = year_size * 1.4

        def entry_height(body: str, year: str) -> float:
            height = _line_count(body, main_w, N_BODY) * N_BODY_LINE
            if year:
                height += 3 + _line_count(year, main_w, year_size) * year_line
            return height

        if not fits(cursor, N_H3_LINE + 7 + 8):
            return
        cursor = main_title(cursor, title)
        first = True
        for body, year in lines:
            height = entry_height(body, year) + (0 if first else 6)
            if not fits(cursor, height):
                break
            if not first:
                cursor += 6
            count = _line_count(body, main_w, N_BODY)
            _text(slide, left=main_left, top=cursor, width=main_w,
                  height=count * N_BODY_LINE, paragraphs=[body], size=N_BODY,
                  line=N_BODY_LINE, bold=True, color=NAVY_HEAD_LINE)
            cursor += count * N_BODY_LINE
            if year:
                year_count = _line_count(year, main_w, year_size)
                cursor += 3
                _text(slide, left=main_left, top=cursor, width=main_w,
                      height=year_count * year_line, paragraphs=[year],
                      size=year_size, line=year_line, color=RGBColor(0x5A, 0x6B, 0x80))
                cursor += year_count * year_line
            first = False
        cursor += 18

    bullet_block("Education", _education_lines(cv))
    course_block("Short courses", _course_lines(cv))

    skills = [_clean(skill) for skill in cv.skills_en if _clean(skill)]
    note = _clean(cv.skills_note_en)
    if skills:
        text = _sentence_list(skills)
        count = _line_count(text, main_w, N_SKILL)
        note_count = _line_count(note, main_w, 12) if note else 0
        height = count * (N_SKILL * 1.5) + (5 + note_count * 13.8 if note else 0)
        if fits(cursor, N_H3_LINE + 15 + height):
            cursor = main_title(cursor, "Soft skills")
            _text(slide, left=main_left, top=cursor, width=main_w,
                  height=count * (N_SKILL * 1.5), paragraphs=[text], size=N_SKILL,
                  color=NAVY_BODY_TEXT, line=N_SKILL * 1.5)
            if note:
                _text(slide, left=main_left, top=cursor + count * (N_SKILL * 1.5) + 5,
                      width=main_w, height=note_count * 13.8, paragraphs=[note],
                      size=12, color=NAVY_BODY_TEXT, line=13.8)

    return slide


def _muth_slide(prs, cv: CVOut, photo_bytes: bytes | None):
    """`.cv-muth` (Slate Rail): arched slate rail, circled portrait, timeline."""
    slide = prs.slides.add_slide(prs.slide_layouts[6])  # blank

    # ------------------------------------------------------------- background
    rail_x = M_RAIL_LEFT
    rail_right = rail_x + M_RAIL_W
    arch = M_RAIL_ARCH
    steps = 14
    points: list[tuple[float, float]] = [(rail_x, PAGE_H), (rail_x, arch)]
    for index in range(steps + 1):
        angle = math.pi + (math.pi / 2) * index / steps
        points.append(
            (rail_x + arch + arch * math.cos(angle), arch + arch * math.sin(angle))
        )
    points += [(rail_right, 0), (rail_right, PAGE_H)]
    _freeform(slide, points, fill=MUTH_RAIL)

    # top-right tab: `border-radius: 0 0 0 66px` on a 66 x 218 box.
    tab_left = PAGE_W - M_TAB_W
    tab: list[tuple[float, float]] = [(tab_left, 0), (PAGE_W, 0), (PAGE_W, M_TAB_H)]
    for index in range(steps + 1):
        angle = (math.pi / 2) * index / steps
        tab.append(
            (tab_left + M_TAB_W * math.cos(angle), M_TAB_H - M_TAB_W * math.sin(angle))
        )
    tab.append((tab_left, 0))
    _freeform(slide, tab, fill=MUTH_RAIL)

    # ---------------------------------------------------------------- portrait
    if photo_bytes:
        try:
            portrait = _photo_png(
                photo_bytes, cv, int(M_PHOTO), int(M_PHOTO),
                bg=MUTH_PHOTO_BG, radius=int(M_PHOTO / 2),
            )
        except Exception:  # noqa: BLE001 - a broken image must not break the export
            portrait = None
        if portrait:
            _picture_frame(
                slide, portrait,
                left=rail_x + (M_RAIL_W - M_PHOTO) / 2,
                top=M_PHOTO_TOP,
                width=M_PHOTO,
                height=M_PHOTO,
                shape_type=MSO_SHAPE.OVAL,
                name="Portrait",
            )

    # -------------------------------------------------------------------- rail
    rail_left = rail_x + M_RAIL_PAD_LEFT  # 63
    rail_w = M_RAIL_W - M_RAIL_PAD_LEFT - M_RAIL_PAD_RIGHT  # 183
    rail_floor = PAGE_H - 40
    rail_y = 295.0

    def rail_title(top: float, title: str) -> float:
        # h3: 16px/1.1, 7px padding, 2px rule, 14px margin.
        _text(slide, left=rail_left, top=top, width=rail_w, height=17.6,
              paragraphs=[title], size=16, bold=True, color=MUTH_INK,
              line=17.6, caps=True, spacing=0.7)
        _rect(slide, left=rail_left, top=top + 24.6, width=rail_w, height=2,
              fill=MUTH_INK)
        return top + 40.6

    contact = _contact_rows(cv)
    if contact:
        rail_y = rail_title(rail_y, "Contact")
        text_left = rail_left + 21
        text_w = rail_w - 21
        for index, (icon, parts) in enumerate(contact):
            _icon(slide, icon, left=rail_left, top=rail_y + 2, size=13)
            row_top = rail_y
            for text, italic in parts:
                count = 1 if italic else _line_count(text, text_w, 12.5)
                _text(slide, left=text_left, top=row_top, width=text_w,
                      height=count * 18.75, paragraphs=[text], size=12.5,
                      color=MUTH_BODY, line=18.75, italic=italic)
                row_top += count * 18.75
            rail_y = row_top + (14 if index < len(contact) - 1 else 0)
        rail_y += 28

    education = [
        item
        for item in cv.education
        if _clean(item.institution) or _clean(item.field) or _clean(item.level)
    ]
    if education and rail_y < rail_floor:
        rail_y = rail_title(rail_y, "Education")
        for item in education:
            institution = _clean(item.institution)
            period = " - ".join(
                part for part in (_clean(item.start), _clean(item.end)) if part
            )
            detail = _clean(item.field) or _clean(item.level)
            if institution:
                # Measured uppercase: the box prints `caps=True`, and capitals
                # are wider, which is how a two-line school name used to overlap
                # its year.
                count = _line_count(institution.upper(), rail_w, 12, bold=True)
                _text(slide, left=rail_left, top=rail_y, width=rail_w,
                      height=count * 16.2, paragraphs=[institution], size=12,
                      bold=True, color=MUTH_INK, line=16.2, caps=True)
                rail_y += count * 16.2
            if period:
                _text(slide, left=rail_left, top=rail_y, width=rail_w,
                      height=16.9, paragraphs=[period], size=12.5, bold=True,
                      color=MUTH_INK, line=16.9)
                rail_y += 16.9
            if detail:
                count = _line_count(detail, rail_w, 12.5)
                _text(slide, left=rail_left, top=rail_y, width=rail_w,
                      height=count * 16.9, paragraphs=[detail], size=12.5,
                      color=MUTH_BODY, line=16.9)
                rail_y += count * 16.9
            rail_y += 14
        rail_y += 14  # last `.muth-edu` margin is 0; 28px body gap replaces it

    skills = [_clean(skill) for skill in cv.skills_en if _clean(skill)]
    if skills and rail_y < rail_floor:
        rail_y = rail_title(rail_y, "Soft skills")
        for index, skill in enumerate(skills):
            box = _text(
                slide, left=rail_left, top=rail_y, width=rail_w, height=16.9,
                paragraphs=[[("•\t", False, MUTH_INK), (skill, False, MUTH_BODY)]],
                size=12.5, line=16.9,
            )
            _hanging(box.text_frame.paragraphs[0], _mm(16))
            rail_y += 16.9 + (7 if index < len(skills) - 1 else 0)
        rail_y += 28

    languages = [item for item in cv.languages if _clean(item.name)]
    if languages and rail_y < rail_floor:
        rail_y = rail_title(rail_y, "Languages")
        for index, item in enumerate(languages):
            label = _clean(item.name)
            proficiency = _clean(item.proficiency)
            text = f"{label} ({proficiency})" if proficiency else label
            box = _text(
                slide, left=rail_left, top=rail_y, width=rail_w, height=16.9,
                paragraphs=[[("•\t", False, MUTH_INK), (text, False, MUTH_BODY)]],
                size=12.5, line=16.9,
            )
            _hanging(box.text_frame.paragraphs[0], _mm(16))
            rail_y += 16.9 + (7 if index < len(languages) - 1 else 0)

    # -------------------------------------------------------------------- main
    main_left = M_MAIN_LEFT
    main_w = M_MAIN_W
    # The site lets the main column run to the sheet edge; only the page
    # number at the very bottom needs a clear strip.
    floor = PAGE_H - 14

    def fits(top: float, height: float) -> bool:
        return top + height <= floor

    def main_title(top: float, title: str) -> float:
        # h2: 17px/1.1, 9px padding, 3px rule, 24px margin.
        _text(slide, left=main_left, top=top, width=main_w, height=18.7,
              paragraphs=[title], size=17, bold=True, color=MUTH_HEAD,
              line=18.7, caps=True, spacing=0.9)
        _rect(slide, left=main_left, top=top + 27.7, width=main_w, height=3,
              fill=MUTH_HEAD)
        return top + 54.7

    name = _clean(cv.name_en) or _clean(cv.name_km) or "Candidate"
    position = _clean(cv.position_en) or _clean(cv.position_km)

    count = _line_count(name.upper(), main_w, 37, bold=True)
    _text(slide, left=main_left, top=M_MAIN_TOP, width=main_w,
          height=count * 40.7, paragraphs=[name], size=37, bold=True,
          color=MUTH_INK, line=40.7, caps=True, spacing=0.6)
    y = M_MAIN_TOP + count * 40.7
    if position:
        y += 10
        count = _line_count(position.upper(), 410, 18)
        _text(slide, left=main_left, top=y, width=410, height=count * 24.3,
              paragraphs=[position], size=18, color=MUTH_MUTED, line=24.3,
              caps=True, spacing=0.4)
        y += count * 24.3
    y += 17
    _rect(slide, left=main_left, top=y, width=66, height=5, fill=MUTH_RAIL)
    y += 5

    profile = (
        (_clean(cv.profile_en) or _clean(cv.profile_km)) if cv.profile_enabled else ""
    )
    if profile:
        y += 34
        if fits(y, 54.7):
            y = main_title(y, "About me")
            count = _line_count(profile, main_w, 12.5)
            if fits(y, count * 20):
                _text(slide, left=main_left, top=y, width=main_w,
                      height=count * 20, paragraphs=[profile], size=12.5,
                      color=MUTH_INK, line=20)
                y += count * 20

    jobs: list[dict] = []
    for item in cv.experiences:
        role = _clean(item.title_en) or _clean(item.title_km)
        company = _clean(item.company)
        location = _clean(item.location)
        org = " | ".join(part for part in (company, location) if part)
        start = _clean(item.start)
        end = "Present" if item.current else _clean(item.end)
        period = f"{start} - {end}" if start and end else start or end
        bullets: list[str] = []
        for line in _approved_english(item).splitlines():
            text = line.strip()
            if text.startswith(("- ", "• ")):
                text = text[2:].strip()
            elif text.startswith(("-", "•")):
                text = text[1:].strip()
            if text:
                bullets.append(text)
        if not (org or role or bullets):
            continue
        height = 17.55
        if org and role:
            height += 16.9
        for bullet in bullets:
            height += _line_count(bullet, main_w - 22 - 18, 12) * 23.4
        if bullets:
            height += 10
        jobs.append(
            {"org": org, "role": role, "period": period, "bullets": bullets,
             "height": height}
        )

    if jobs:
        y += 34
        if fits(y, 54.7):
            y = main_title(y, "Work experience")
            top = y
            drawn: list[dict] = []
            for index, job in enumerate(jobs):
                if not fits(y, job["height"]):
                    break
                drawn.append(job)
                y += job["height"] + (26 if index < len(jobs) - 1 else 0)
            if drawn:
                already_last = len(drawn) == len(jobs)
                spine_bottom = (y if already_last else y - 26) - 8
                _rect(slide, left=main_left + 2, top=top + 8, width=2,
                      height=max(0, spine_bottom - (top + 8)), fill=MUTH_SPINE)
                cursor = top
                for index, job in enumerate(drawn):
                    _ellipse(slide, left=main_left - 1, top=cursor + 1,
                             width=10, height=10, fill=MUTH_DOT, line=WHITE,
                             line_width=2)
                    head = job["org"] or job["role"]
                    if head:
                        _text(slide, left=main_left + 22, top=cursor,
                              width=main_w - 22 - 130, height=17.55,
                              paragraphs=[head], size=13, bold=True,
                              color=MUTH_HEAD, line=17.55)
                    if job["period"]:
                        _text(slide, left=main_left + main_w - 130, top=cursor,
                              width=130, height=17.55,
                              paragraphs=[job["period"]], size=13, bold=True,
                              color=MUTH_HEAD, line=17.55,
                              align=PP_ALIGN.RIGHT)
                    cursor += 17.55
                    if job["org"] and job["role"]:
                        _text(slide, left=main_left + 22, top=cursor,
                              width=main_w - 22, height=16.9,
                              paragraphs=[job["role"]], size=12.5,
                              color=MUTH_BODY, line=16.9)
                        cursor += 16.9
                    if job["bullets"]:
                        cursor += 10
                        for bullet in job["bullets"]:
                            count = _line_count(bullet, main_w - 22 - 18, 12)
                            box = _text(
                                slide, left=main_left + 22, top=cursor,
                                width=main_w - 22, height=count * 23.4,
                                paragraphs=[[("•\t", False, MUTH_DOT),
                                             (bullet, False, MUTH_BODY)]],
                                size=12, line=23.4,
                            )
                            _hanging(box.text_frame.paragraphs[0], _mm(18))
                            cursor += count * 23.4
                    if index < len(drawn) - 1:
                        cursor += 26
                y = cursor

    courses = _course_lines(cv)
    if courses:
        y += 34
        if fits(y, 54.7):
            y = main_title(y, "Training and courses")
            for body, year in courses:
                height = _line_count(body, main_w, 12, bold=True) * 16.8
                year_height = 1 + 14 if year else 0
                if not fits(y, height + year_height + 6):
                    break
                _text(slide, left=main_left, top=y, width=main_w, height=height,
                      paragraphs=[body], size=12, bold=True, color=MUTH_HEAD,
                      line=16.8)
                y += height
                if year:
                    _text(slide, left=main_left, top=y + 1, width=main_w,
                          height=14, paragraphs=[year], size=10,
                          color=MUTH_MUTED, line=14)
                    y += 15
                y += 6

    references = [
        item
        for item in cv.references
        if _clean(item.name) or _clean(item.relationship) or _clean(item.phone)
    ]
    if references:
        y += 34
        if fits(y, 54.7):
            y = main_title(y, "Reference")
            col_w = (main_w - 22) / 2
            index = 0
            while index < len(references):
                pair = references[index : index + 2]
                heights: list[float] = []
                for item in pair:
                    detail = _reference_line(item)
                    phone = _clean(item.phone)
                    email = _clean(item.email)
                    height = 12.5 * 1.5
                    if detail:
                        height += _line_count(detail, col_w, 12) * 18
                    if phone:
                        height += 18
                    if email:
                        height += _line_count(email, col_w, 12) * 18
                    heights.append(height)
                row_height = max(heights)
                if not fits(y, row_height):
                    break
                for column, item in enumerate(pair):
                    left = main_left + column * (col_w + 22)
                    top = y
                    _text(slide, left=left, top=top, width=col_w,
                          height=18.75, paragraphs=[_clean(item.name)],
                          size=12.5, bold=True, color=MUTH_HEAD, line=18.75)
                    top += 18.75
                    detail = _reference_line(item)
                    if detail:
                        count = _line_count(detail, col_w, 12)
                        _text(slide, left=left, top=top, width=col_w,
                              height=count * 18, paragraphs=[detail], size=12,
                              color=MUTH_BODY, line=18)
                        top += count * 18
                    phone = _clean(item.phone)
                    if phone:
                        _text(slide, left=left, top=top, width=col_w, height=18,
                              paragraphs=[phone], size=12, color=MUTH_BODY,
                              line=18)
                        top += 18
                    email = _clean(item.email)
                    if email:
                        count = _line_count(email, col_w, 12)
                        _text(slide, left=left, top=top, width=col_w,
                              height=count * 18, paragraphs=[email], size=12,
                              color=MUTH_BODY, line=18)
                        top += count * 18
                y += row_height + 12
                index += 2

    return slide


def pptx_filename(name: str) -> str:
    # ASCII only: the name travels in a Content-Disposition header, which is
    # latin-1; a Khmer name would raise there.
    slug = "".join(
        ch if ch.isascii() and (ch.isalnum() or ch in " -_") else "" for ch in (name or "")
    ).strip()
    slug = "-".join(slug.split()) or "KhmerCV"
    return f"{slug}-CV-{date.today().isoformat()}.pptx"
