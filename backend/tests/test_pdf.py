import io
import zlib

from fontTools.ttLib import TTFont

from app.services.pdf import FONT_DIR, FONT_FILES, MAX_ROWS_PER_SECTION, PdfSection, render_sections, render_table

SAMPLE = "Привет Əhməd ğ ı ö ş ü ç € Ə"
SFNT_HEADER = b"\x00\x01\x00\x00"


def embedded_fonts(pdf: bytes) -> list[TTFont]:
    fonts = []
    for marker in pdf.split(b"stream\r\n")[1:] + pdf.split(b"stream\n")[1:]:
        try:
            data = zlib.decompressobj().decompress(marker)
        except zlib.error:
            continue
        if data.startswith(SFNT_HEADER):
            fonts.append(TTFont(io.BytesIO(data)))
    return fonts


def test_vendored_fonts_cover_cyrillic_azerbaijani_and_euro():
    for filename in FONT_FILES.values():
        cmap = TTFont(FONT_DIR / filename).getBestCmap()
        assert {character for character in SAMPLE if character != " "} <= {chr(code) for code in cmap}


def test_pdf_embeds_unicode_font_and_glyphs():
    pdf = render_table(SAMPLE, ("Дата", "Məbləğ €"), [(SAMPLE, "12,00 €")], (3, 1))
    assert pdf.startswith(b"%PDF")
    assert b"DejaVu" in pdf
    fonts = embedded_fonts(pdf)
    assert fonts and max(font["maxp"].numGlyphs for font in fonts) > len(set(SAMPLE) - {" "})


def test_pdf_strips_control_characters():
    assert render_table("T", ("A",), [("x\x00y\x01",)], (1,)).startswith(b"%PDF")


def test_pdf_caps_rows_with_message():
    rows = [(f"row{index}",) for index in range(MAX_ROWS_PER_SECTION + 5)]
    pdf = render_sections("T", [PdfSection(None, ("A",), rows, (1,))])
    short = render_sections("T", [PdfSection(None, ("A",), rows[:MAX_ROWS_PER_SECTION], (1,))])
    assert len(pdf) > len(short)
    assert pdf.count(b"/Type /Page\n") == short.count(b"/Type /Page\n")
