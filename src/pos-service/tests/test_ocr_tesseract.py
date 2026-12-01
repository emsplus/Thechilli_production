"""Free, local OCR (AI_OCR_PROVIDER=tesseract, 2026-12-01): a rule-based reader of tesseract's word boxes, not a trained
model. The pure functions (group_words, parse_line, parse_header) are tested here with synthetic data, no real tesseract
call needed. One end-to-end test renders a tiny invoice with Pillow and reads it with the real tesseract binary; it is
skipped (not failed) on a machine where tesseract is not installed, so this file never blocks a CI runner without it."""
import os

os.environ.setdefault("ENV", "development")

from datetime import date
from decimal import Decimal

import pytest

from app.services import ai_providers
from app.services.ocr_tesseract import (
    Word,
    _as_decimal,
    group_words,
    parse_header,
    parse_line,
)


def test_accounting_format_negative_amount_is_actually_negative():
    """A credit/discount line printed as "(50.00)" must parse as -50.00, not 50.00 with the parens just stripped."""
    assert _as_decimal("(50.00)") == Decimal("-50.00")
    assert _as_decimal("₹(1,234.50)") == Decimal("-1234.50")
    assert _as_decimal("50.00") == Decimal("50.00")  # unaffected: no parens, no sign flip


# ---------------------------------------------------------------------------------------------------------- group_words
def _data(rows: list[tuple[int, int, int, int, str, int]]) -> dict[str, list]:
    """rows: (block, par, line, left, text, conf) -> the shape pytesseract.image_to_data returns."""
    out: dict[str, list] = {k: [] for k in ("block_num", "par_num", "line_num", "left", "text", "conf")}
    for b, p, l, left, text, conf in rows:
        out["block_num"].append(b); out["par_num"].append(p); out["line_num"].append(l)
        out["left"].append(left); out["text"].append(text); out["conf"].append(conf)
    return out


def test_group_words_keeps_reading_order_and_drops_blanks():
    data = _data([
        (1, 1, 1, 50, "Basmati", 90), (1, 1, 1, 10, "2", 88), (1, 1, 1, 200, "", -1),  # blank: a line marker, not a word
        (1, 1, 2, 30, "Total", 80), (1, 1, 2, 10, "", -1),
    ])
    lines = group_words(data)
    assert len(lines) == 2
    assert [w.text for w in lines[0]] == ["2", "Basmati"]  # sorted left to right, not insertion order
    assert [w.text for w in lines[1]] == ["Total"]


def test_group_words_separates_different_lines_and_blocks():
    data = _data([(1, 1, 1, 0, "A", 90), (1, 2, 1, 0, "B", 90), (2, 1, 1, 0, "C", 90)])
    assert len(group_words(data)) == 3  # (block,par,line) all distinct


# ---------------------------------------------------------------------------------------------------------- parse_line
def _w(text: str, left: int, conf: float = 90) -> Word:
    return Word(text, left, conf)


def test_parse_line_three_numbers_is_qty_rate_amount():
    line = [_w("Basmati", 0), _w("Rice", 40), _w("2", 200), _w("1200", 240), _w("2400.00", 300)]
    l = parse_line(line)
    assert l is not None
    assert l.description == "Basmati Rice"
    assert (l.quantity, l.unit_price, l.line_total) == (Decimal(2), Decimal(1200), Decimal("2400.00"))
    assert l.confidence > Decimal("0.7")  # arithmetic matches, good word confidence


def test_parse_line_two_numbers_defaults_quantity_to_one_lower_confidence():
    line = [_w("Cheese", 0), _w("320", 100), _w("320.00", 150)]
    l = parse_line(line)
    assert l is not None
    assert l.quantity == Decimal(1)
    assert l.unit_price == Decimal(320) and l.line_total == Decimal("320.00")
    assert l.confidence <= Decimal("0.6")


def test_parse_line_one_number_is_the_weakest_guess():
    line = [_w("Chilli", 0), _w("Powder", 60), _w("150.00", 150)]
    l = parse_line(line)
    assert l is not None
    assert l.quantity == Decimal(1) and l.unit_price == l.line_total == Decimal("150.00")
    assert l.confidence <= Decimal("0.4")


def test_parse_line_arithmetic_mismatch_lowers_confidence():
    line = [_w("Oil", 0), _w("3", 100), _w("900", 150), _w("5000.00", 220)]  # 3*900 != 5000
    l = parse_line(line)
    assert l is not None
    assert l.confidence <= Decimal("0.45")


@pytest.mark.parametrize("words", [
    [_w("Grand", 0), _w("Total", 60), _w("7035.00", 150)],
    [_w("CGST", 0), _w("@", 60), _w("2.5%", 90), _w("167.50", 150)],
    [_w("Invoice", 0), _w("No:", 70), _w("INV-45", 130)],
    [_w("Ph:", 0), _w("9876543210", 60)],
    [_w("GSTIN:", 0), _w("27ABCDE1234F1Z5", 80)],
])
def test_parse_line_never_reads_a_header_or_footer_row_as_a_product(words):
    assert parse_line(words) is None


def test_parse_line_too_short_or_no_trailing_number_is_not_a_product_line():
    assert parse_line([_w("Thank", 0), _w("you", 50)]) is None  # no numbers at all
    assert parse_line([_w("100", 0)]) is None  # a single token, nothing to describe it


# ---------------------------------------------------------------------------------------------------------- parse_header
INVOICE_TEXT = """Shree Krishna Traders
123, Main Market, Mumbai
GSTIN: 27ABCDE1234F1Z5
Ph: 9876543210

Invoice No: INV-2026-0045
Date: 27/11/2026

Item                  Qty   Rate   Amount
Basmati Rice 25kg      2    1200   2400.00
Refined Oil 15L        3     900   2700.00

Sub Total                         5100.00
CGST @ 2.5%                        127.50
SGST @ 2.5%                        127.50
Grand Total                       5355.00
"""


def test_parse_header_reads_gstin_date_phone_invoice_number():
    h = parse_header(INVOICE_TEXT)
    assert h["supplier_vat_number"] == "27ABCDE1234F1Z5"
    assert h["invoice_date"] == date(2026, 11, 27)
    assert h["invoice_date_text"] == "27/11/2026"
    assert h["supplier_phone"] == "9876543210"
    assert h["invoice_number"] == "INV-2026-0045"
    assert h["supplier_name"] == "Shree Krishna Traders"


def test_parse_header_totals_and_tax_lines_and_stock_purchase_default():
    h = parse_header(INVOICE_TEXT)
    assert h["net"] == Decimal("5100.00")
    assert h["total"] == Decimal("5355.00")
    assert h["vat"] == Decimal("255.00")  # CGST + SGST
    assert len(h["tax_lines"]) == 2
    assert h["document_type"] == "stock_purchase"


def test_parse_header_grand_total_wins_over_an_earlier_total_looking_line():
    text = "Total Qty 10\nGrand Total                 999.00\n"
    assert parse_header(text)["total"] == Decimal("999.00")


def test_parse_header_recognises_an_expense_bill():
    h = parse_header("Maharashtra State Electricity Board\nUnits consumed: 540 KWH\nGrand Total 4500.00\n")
    assert h["document_type"] == "expense"
    assert h["expense_category"] == "Utilities"


def test_parse_header_empty_text_is_other_not_stock_purchase():
    assert parse_header("")["document_type"] == "other"


def test_parse_header_gstin_is_case_insensitive_and_uppercased():
    assert parse_header("gstin: 27abcde1234f1z5")["supplier_vat_number"] == "27ABCDE1234F1Z5"


# -------------------------------------------------------------------------------------------- provider plumbing (no OCR)
def test_ocr_provider_explicit_tesseract_needs_no_key(monkeypatch):
    monkeypatch.setattr(ai_providers.settings, "ai_ocr_provider", "tesseract")
    assert ai_providers.ocr_provider() == "tesseract"


def test_ocr_provider_auto_falls_back_to_tesseract_with_no_ai_keys(monkeypatch):
    monkeypatch.setattr(ai_providers.settings, "ai_ocr_provider", "auto")
    monkeypatch.setattr(ai_providers.settings, "gemini_api_key", "")
    monkeypatch.setattr(ai_providers.settings, "xai_api_key", "")
    monkeypatch.setattr(ai_providers.settings, "grok_api_key", "")
    assert ai_providers.ocr_provider() == "tesseract"


def test_status_scan_configured_reflects_whether_tesseract_actually_works(monkeypatch):
    """status()'s scan.configured must not just assume tesseract works because the provider is set to it -- it has to
    ask tesseract_available(), the same check startup_warnings() already uses, or a missing binary/language pack on
    this server reads as 'all good' right up until a real scan fails."""
    monkeypatch.setattr(ai_providers.settings, "ai_ocr_provider", "tesseract")
    monkeypatch.setattr(ai_providers, "tesseract_available", lambda: None)
    assert ai_providers.status()["scan"]["configured"] is True
    monkeypatch.setattr(ai_providers, "tesseract_available", lambda: "the `tesseract` program could not be run")
    assert ai_providers.status()["scan"]["configured"] is False


def test_other_ocr_never_falls_back_away_from_tesseract():
    assert ai_providers.other_ocr("tesseract") is None


def test_other_ocr_never_falls_back_to_tesseract_from_a_cloud_choice(monkeypatch):
    # explicitly choosing gemini/xai must keep failing loudly (a configuration problem), not silently degrade to a much
    # less accurate free reader the owner never asked for
    monkeypatch.setattr(ai_providers, "gemini_key", lambda: "k")
    assert ai_providers.other_ocr("xai") in ("gemini", None)
    assert ai_providers.other_ocr("gemini") != "tesseract"


# -------------------------------------------------------------------------------------- end to end (skipped without tesseract)
def test_extract_reads_a_rendered_invoice_end_to_end():
    if ai_providers.tesseract_available():
        pytest.skip("tesseract (or its eng language pack) is not installed on this machine")
    from io import BytesIO

    from PIL import Image, ImageDraw, ImageFont

    from app.services.ocr_tesseract import TesseractExtractor
    img = Image.new("RGB", (700, 260), "white")
    d = ImageDraw.Draw(img)
    font = ImageFont.load_default(size=24)  # tesseract reads PIL's tiny default bitmap font poorly; a real size is needed
    for i, ln in enumerate(["Test Kitchen Supplies", "GSTIN: 27ABCDE1234F1Z5",
                            "Basmati Rice 2 1200 2400.00", "Grand Total 2400.00"]):
        d.text((10, 10 + i * 35), ln, fill="black", font=font)
    buf = BytesIO(); img.save(buf, "PNG")
    ex = TesseractExtractor().extract(buf.getvalue(), "image/png")
    assert ex.supplier_vat_number == "27ABCDE1234F1Z5"
    assert ex.total == Decimal("2400.00")
    assert len(ex.lines) >= 1
