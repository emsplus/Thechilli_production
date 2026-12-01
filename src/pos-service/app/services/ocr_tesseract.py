"""Free, local invoice OCR: the `tesseract` binary (via pytesseract) reads the pixels, and the functions below guess the
header fields and the product-line columns from where the words sit on the page. This is NOT a trained model -- there is
no invoice dataset to train one on. It is a deterministic, rule-based reader: group words into print lines by tesseract's
own line numbering, read the trailing run of number-looking tokens on a line as quantity / unit_price / line_total (in
that left-to-right order, the usual Qty | Rate | Amount columns of an Indian supplier bill), and pull header fields
(GSTIN, date, totals, tax rows, phone, email) out of the full page text with plain regexes. It reads worse than Gemini or
Grok on a messy, faint or handwritten bill: there is no vision understanding here, only tesseract's text recognition plus
position and keyword rules. Low-confidence lines are flagged the same way a cloud reading's shaky lines are (ExtractedLine
.confidence), so the owner is asked to check them rather than trusting a guess silently.

Split into pure functions (`group_words`, `parse_line`, `parse_header`) that take plain data and are unit-tested without a
real tesseract call, and `TesseractExtractor.extract`, the thin glue that actually shells out to tesseract.
"""
import logging
import re
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from typing import Any

from app.core.config import settings
from app.services.ocr import (
    Extracted,
    ExtractedLine,
    TaxLine,
    currency_code,
    page_images,
    sanitise_extracted,
)

log = logging.getLogger("pos.ocr.tesseract")


@dataclass
class Word:
    text: str
    left: int
    conf: float  # tesseract's own 0-100 confidence for this word (-1 = not a word, e.g. a line/block marker: filtered out)


# ---------------------------------------------------------------------------------------------------------- word grouping
def group_words(data: dict[str, list]) -> list[list[Word]]:
    """pytesseract.image_to_data(..., output_type=Output.DICT) -> one list of Word per PRINT LINE, reading order, left to
    right, in the order tesseract found the lines (top to bottom of the page, each line already its own list)."""
    lines: dict[tuple, list[Word]] = {}
    n = len(data.get("text", []))
    for i in range(n):
        text = (data["text"][i] or "").strip()
        if not text:
            continue
        key = (data["block_num"][i], data["par_num"][i], data["line_num"][i])
        lines.setdefault(key, []).append(Word(text, int(data["left"][i]), float(data["conf"][i])))
    return [sorted(ws, key=lambda w: w.left) for ws in lines.values()]


# -------------------------------------------------------------------------------------------------------- number parsing
# A column number: optional currency mark, digits with optional , grouping, optional decimal part, optional trailing %.
_NUM = re.compile(r"^[₹$]?\(?-?\d[\d,]*(?:\.\d+)?\)?%?$")
_JUNK_NUM = {"", "-", ".", ","}


def _as_decimal(tok: str) -> Decimal | None:
    t = tok.strip()
    negative = "(" in t and t.endswith(")")  # accounting format for a negative amount, e.g. "₹(1,234.50)" credit line
    t = t.strip("₹$%()").replace(",", "")
    if t in _JUNK_NUM:
        return None
    try:
        v = Decimal(t)
    except InvalidOperation:
        return None
    return -v if negative and v > 0 else v


def looks_numeric(tok: str) -> bool:
    return bool(_NUM.match(tok.strip())) and _as_decimal(tok) is not None


# Lines that are a total / tax / header row, never a product line (they often end in a number too).
_NOT_A_PRODUCT_LINE = re.compile(
    r"\b(total|sub\s*-?total|grand\s*total|amount|cgst|sgst|igst|gst|vat|tax|round\s*off|discount|service\s*charge|"
    r"invoice|bill\s*(no|number|#)|gstin|date|table|payment|balance|change|cash|card|upi|thank\s*you|terms|"
    r"customer|phone|\bph\b|\bmob\b|mobile|email|address|place\s*of\s*supply|hsn|declaration|signatory)\b", re.IGNORECASE)


def parse_line(words: list[Word]) -> ExtractedLine | None:
    """One product line (description + qty/rate/amount) from its words, or None when the line is not a product row at
    all (too short, a header/footer/tax keyword, or no trailing numbers)."""
    if len(words) < 2:
        return None
    full = " ".join(w.text for w in words)
    if _NOT_A_PRODUCT_LINE.search(full):
        return None
    # the trailing run of number-looking tokens, scanning from the right
    nums: list[Word] = []
    i = len(words) - 1
    while i >= 0 and looks_numeric(words[i].text):
        nums.insert(0, words[i])
        i -= 1
    if not nums:
        return None
    desc_words = words[: i + 1]
    if not desc_words:
        return None
    description = " ".join(w.text for w in desc_words)
    values = [_as_decimal(w.text) or Decimal(0) for w in nums]
    conf = [w.conf for w in words if w.conf >= 0]
    base_conf = (sum(conf) / len(conf) / 100) if conf else Decimal("0.3")
    if len(values) >= 3:
        qty, unit_price, line_total = values[-3], values[-2], values[-1]
    elif len(values) == 2:
        qty, unit_price, line_total = Decimal(1), values[0], values[1]
        base_conf = min(base_conf, 0.6)  # guessed qty=1: never as sure as a real 3-column read
    else:  # exactly one trailing number: assume it is the line's amount, nothing else is known
        qty, unit_price, line_total = Decimal(1), values[0], values[0]
        base_conf = min(base_conf, 0.4)
    tol = max(Decimal("0.05"), abs(line_total) * Decimal("0.02"))
    arithmetic_ok = abs(qty * unit_price - line_total) <= tol
    confidence = Decimal(str(round(base_conf if arithmetic_ok else min(float(base_conf), 0.45), 2)))
    return ExtractedLine(description=description, quantity=qty if qty > 0 else Decimal(1), unit="",
                         unit_price=unit_price if unit_price >= 0 else Decimal(0),
                         line_total=line_total if line_total >= 0 else Decimal(0), confidence=confidence)


# ------------------------------------------------------------------------------------------------------- header parsing
# tesseract sometimes slips a stray space into a long run of letters/digits (seen: "27ABCDE1234F 1Z5"): each fixed-width
# group may have one optional space before it so a GSTIN is still found whole.
_GSTIN = re.compile(r"\b\d{2}\s?[A-Z]{5}\s?\d{4}\s?[A-Z]\s?\dZ\s?[A-Z\d]\b", re.IGNORECASE)
_DATE = re.compile(r"\b(\d{1,2})[/\-.](\d{1,2})[/\-.](\d{2,4})\b")
_PHONE = re.compile(r"\b(?:\+?91[-\s]?)?[6-9]\d{9}\b")
_EMAIL = re.compile(r"[\w.+-]+@[\w-]+\.[A-Za-z]{2,}")
_TOTAL_LINE = re.compile(r"\b(grand\s*total|^total\b|\btotal\b(?!.*sub))", re.IGNORECASE)
_SUBTOTAL_LINE = re.compile(r"\bsub\s*-?\s*total\b", re.IGNORECASE)
_TAX_LINE = re.compile(r"\b(cgst|sgst|igst|gst|vat)\b", re.IGNORECASE)

_EXPENSE_KEYWORDS: dict[str, tuple[str, ...]] = {
    "Utilities": ("electricity", "kwh", "power bill", "water board", "water bill", "discom"),
    "Telecom": ("broadband", "internet", "airtel", "jio", "vodafone", "vi ", "bsnl", "mobile bill", "wifi"),
    "Rent": ("rent", "lease",),
    "Cleaning": ("housekeeping", "pest control", "cleaning service", "sanitation"),
    "Repairs": ("repair", "maintenance", "amc ", "annual maintenance", "service charge for"),
    "Packaging": ("packaging", "courier", "parcel"),
}


def _trailing_number(line: str) -> Decimal | None:
    m = re.search(r"([₹$]?\(?-?\d[\d,]*(?:\.\d+)?\)?)\s*$", line.strip())
    return _as_decimal(m.group(1)) if m else None


def parse_header(full_text: str) -> dict[str, Any]:
    """Header / footer fields pulled out of the whole page's text by keyword and pattern, not position: GSTIN, invoice
    number/date, totals, tax rows, phone/email, currency, and a best guess at stock-purchase vs expense."""
    lines = [l.strip() for l in full_text.splitlines() if l.strip()]
    out: dict[str, Any] = {"tax_lines": []}

    gm = _GSTIN.search(full_text)
    if gm:
        out["supplier_vat_number"] = re.sub(r"\s+", "", gm.group(0)).upper()

    dm = _DATE.search(full_text)
    if dm:
        d, mo, y = dm.groups()
        y = str(int(y) + 2000) if len(y) == 2 else y
        out["invoice_date_text"] = dm.group(0)
        try:
            from datetime import date
            out["invoice_date"] = date(int(y), int(mo), int(d))
        except ValueError:
            pass

    pm = _PHONE.search(full_text)
    if pm:
        out["supplier_phone"] = pm.group(0)
    em = _EMAIL.search(full_text)
    if em:
        out["supplier_email"] = em.group(0)

    for tok in re.findall(r"[^\s,]+", full_text):
        c = currency_code(tok)
        if c:
            out["currency"] = c
            break

    inv_m = re.search(r"\b(?:invoice|bill)\s*(?:no|number|#)\s*[:\-]?\s*([A-Za-z0-9/\-]+)", full_text, re.IGNORECASE)
    if inv_m:
        out["invoice_number"] = inv_m.group(1)

    total = net = None
    for ln in lines:
        if _SUBTOTAL_LINE.search(ln):
            v = _trailing_number(ln)
            if v is not None:
                net = v
        elif _TOTAL_LINE.search(ln):
            v = _trailing_number(ln)
            if v is not None:
                total = v  # keep the LAST match: a "grand total" near the end wins over an earlier "total qty" style line
        if _TAX_LINE.search(ln):
            v = _trailing_number(ln)
            if v is not None:
                out["tax_lines"].append(TaxLine(label=ln[:80], amount=v))
    if total is not None:
        out["total"] = total
    if net is not None:
        out["net"] = net
    if out["tax_lines"]:
        out["vat"] = sum((t.amount for t in out["tax_lines"]), Decimal(0))

    low = full_text.lower()
    best_cat, best_hits = None, 0
    for cat, kws in _EXPENSE_KEYWORDS.items():
        hits = sum(1 for kw in kws if kw in low)
        if hits > best_hits:
            best_cat, best_hits = cat, hits
    if best_hits:
        out["document_type"], out["expense_category"] = "expense", best_cat
    elif lines:
        out["document_type"] = "stock_purchase"
    else:
        out["document_type"] = "other"

    # a short, non-numeric, non-keyword first line is usually the business's own name at the top of its bill
    for ln in lines[:3]:
        if 3 <= len(ln) <= 60 and not _GSTIN.search(ln) and not any(c.isdigit() for c in ln[:3]) and not _NOT_A_PRODUCT_LINE.search(ln):
            out["supplier_name"] = ln
            break
    return out


class TesseractExtractor:
    """Extractor protocol (app/services/ocr.py): reads every page with tesseract's word-box data, turns the lines into
    product lines (`parse_line`) and the full text into header fields (`parse_header`). No network call, no API key."""

    def extract(self, data: bytes, content_type: str) -> Extracted:
        import io

        import pytesseract
        from PIL import Image

        pages = page_images(data, content_type)
        all_words: list[Word] = []
        all_lines: list[ExtractedLine] = []
        full_text_parts: list[str] = []
        lang = settings.ocr_tesseract_lang.strip() or "eng"
        for page in pages:
            img = Image.open(io.BytesIO(page))
            raw = pytesseract.image_to_data(img, lang=lang, output_type=pytesseract.Output.DICT)
            full_text_parts.append(pytesseract.image_to_string(img, lang=lang))
            for words in group_words(raw):
                all_words.extend(words)
                line = parse_line(words)
                if line:
                    all_lines.append(line)
        full_text = "\n".join(full_text_parts)
        header = parse_header(full_text)
        conf_vals = [w.conf for w in all_words if w.conf >= 0]
        overall_conf = Decimal(str(round((sum(conf_vals) / len(conf_vals) / 100) if conf_vals else 0.3, 2)))
        ex = Extracted(lines=all_lines, confidence=min(overall_conf, Decimal("0.9")), **header)  # never claim near-certainty
        return sanitise_extracted(ex)
