from dataclasses import dataclass
from pathlib import Path

from fpdf import FPDF

TITLE_SIZE = 14
HEADING_SIZE = 11
BODY_SIZE = 8
SECTION_GAP = 4
FONT = "DejaVu"
FONT_DIR = Path(__file__).resolve().parents[1] / "assets" / "fonts"
FONT_FILES = {"": "DejaVuSans.ttf", "B": "DejaVuSans-Bold.ttf"}
CONTROL_CHARACTERS = dict.fromkeys(range(32))
MAX_ROWS_PER_SECTION = 5000
ROW_HEIGHT = 5
CELL_PADDING = 2
ELLIPSIS = ".."


@dataclass(frozen=True)
class PdfSection:
    heading: str | None
    headers: tuple[str, ...]
    rows: list[tuple[str, ...]]
    column_widths: tuple[int, ...]


def _printable(text: str) -> str:
    return text.translate(CONTROL_CHARACTERS)


def _truncation_note(shown: int, total: int) -> str:
    return f"Showing the first {shown} of {total} rows. Use the CSV or XLSX export for the full data."


def _fit(pdf: FPDF, text: str, width: float) -> str:
    limit = width - CELL_PADDING
    if pdf.get_string_width(text) <= limit:
        return text
    while text and pdf.get_string_width(text + ELLIPSIS) > limit:
        text = text[:-1]
    return text + ELLIPSIS


def _render_row(pdf: FPDF, values: tuple[str, ...], widths: list[float], bold: bool) -> None:
    pdf.set_font(FONT, style="B" if bold else "", size=BODY_SIZE)
    for value, width in zip(values, widths):
        pdf.cell(width, ROW_HEIGHT, _fit(pdf, _printable(value), width), border=1)
    pdf.ln(ROW_HEIGHT)


def _render_section(pdf: FPDF, section: PdfSection) -> None:
    if section.heading:
        pdf.set_font(FONT, style="B", size=HEADING_SIZE)
        pdf.cell(text=_printable(section.heading), new_x="LMARGIN", new_y="NEXT")
    scale = pdf.epw / sum(section.column_widths)
    widths = [width * scale for width in section.column_widths]
    _render_row(pdf, section.headers, widths, True)
    for values in section.rows[:MAX_ROWS_PER_SECTION]:
        if pdf.will_page_break(ROW_HEIGHT):
            pdf.add_page()
            _render_row(pdf, section.headers, widths, True)
        _render_row(pdf, values, widths, False)
    if len(section.rows) > MAX_ROWS_PER_SECTION:
        pdf.set_font(FONT, style="", size=BODY_SIZE)
        pdf.cell(text=_truncation_note(MAX_ROWS_PER_SECTION, len(section.rows)), new_x="LMARGIN", new_y="NEXT")
    pdf.ln(SECTION_GAP)


def render_sections(title: str, sections: list[PdfSection]) -> bytes:
    pdf = FPDF(orientation="L", format="A4")
    for style, filename in FONT_FILES.items():
        pdf.add_font(FONT, style=style, fname=str(FONT_DIR / filename))
    pdf.add_page()
    pdf.set_font(FONT, style="B", size=TITLE_SIZE)
    pdf.cell(text=_printable(title), new_x="LMARGIN", new_y="NEXT")
    for section in sections:
        _render_section(pdf, section)
    return bytes(pdf.output())


def render_table(title: str, headers: tuple[str, ...], rows: list[tuple[str, ...]], column_widths: tuple[int, ...]) -> bytes:
    return render_sections(title, [PdfSection(None, headers, rows, column_widths)])
