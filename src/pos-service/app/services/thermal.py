"""Tiny layout engine for thermal slips (bill + KOT): one page, width fixed per restaurant (80 mm default, or 58 mm via
restaurants.slip_width_mm), height = content.

Text handling: reportlab's built-in Helvetica/Courier only cover WinAnsi (cp1252). Devanagari and other scripts cannot be
drawn with them (shaping would need a bundled font + extra dependencies), so `safe()` degrades gracefully: every character
the base fonts cannot draw becomes '?', and the rupee sign is printed the way money.fmt_inr_ascii prints it. The
restaurant's menu names should therefore have a Latin name (the web app keeps a Latin `name` for every item); nothing ever
crashes on exotic input.
"""
import io
from decimal import Decimal
from functools import lru_cache
from pathlib import Path

from reportlab.lib.utils import ImageReader
from reportlab.pdfbase.pdfmetrics import stringWidth
from reportlab.pdfgen import canvas
from sqlalchemy import select

from app.models.core import Printer, Restaurant
from app.services.money import RUPEE, ascii_rupee, fmt_amount

# Paper widths in points and the side margin that leaves the printable width: 80 mm -> 204.8 pt (about 72 mm), 58 mm -> 136.4 pt
# (about 48 mm, the printable width of a 58 mm head). WIDTH / MARGIN / INNER stay the 80 mm values for code that has no Slip.
MM = 72 / 25.4
SLIP_WIDTHS_MM = {80: 11.0, 58: 14.0}  # width in mm -> side margin in points
DEFAULT_WIDTH_MM = 80
WIDTH = 226.8  # 80 mm in points, exactly as before this setting existed
MARGIN = SLIP_WIDTHS_MM[80]
INNER = WIDTH - 2 * MARGIN


PRINTER_58MM_MAX_COLUMNS = 36  # an ESC/POS printer set to <= 36 columns (32 = 58 mm) gets the 58 mm layout; 42 / 48 columns = 80 mm


def width_from_columns(columns: int | None) -> int | None:
    """58 or 80 from a printer's `columns`; None when unknown."""
    if not columns:
        return None
    return 58 if int(columns) <= PRINTER_58MM_MAX_COLUMNS else 80


def printer_width_mm(db, restaurant_id, outlet_id=None, role: str = "counter") -> int | None:
    """Paper width implied by the outlet's active printer for `role` (counter = bill, kitchen = KOT), else its counter printer,
    else any active printer. None when no printer is registered (or `db` cannot be queried): the caller falls back."""
    if not hasattr(db, "scalars"):
        return None
    q = select(Printer).where(Printer.restaurant_id == restaurant_id, Printer.is_active.is_(True))
    if outlet_id is not None:
        q = q.where(Printer.outlet_id == outlet_id)
    rows = list(db.scalars(q.order_by(Printer.created_at)))
    pick = next((p for p in rows if p.role == role), None) or next((p for p in rows if p.role == "counter"), None) or (rows[0] if rows else None)
    return width_from_columns(pick.columns) if pick else None


def width_mm_of(db, restaurant_id, outlet_id=None, role: str = "counter") -> int:
    """Slip paper width (58 or 80): follows the printer registered for the outlet (nothing to configure); with no printer it is the
    restaurant's `slip_width_mm` (default 80, used by browser printing). Anything missing or unexpected falls back to 80."""
    auto = printer_width_mm(db, restaurant_id, outlet_id, role)
    if auto:
        return auto
    try:
        v = int(getattr(db.get(Restaurant, restaurant_id), "slip_width_mm", None) or DEFAULT_WIDTH_MM)
    except (TypeError, ValueError):
        return DEFAULT_WIDTH_MM
    return v if v in SLIP_WIDTHS_MM else DEFAULT_WIDTH_MM


REG, BOLD = "Helvetica", "Helvetica-Bold"


LOGO_PATH = Path(__file__).resolve().parent.parent / "assets" / "brand" / "receipt-logo.png"
LOGO_WIDTH_MM = 26


@lru_cache(maxsize=1)
def logo() -> ImageReader | None:
    """The receipt logo, loaded once. None (logo skipped) when the file is missing or unreadable."""
    try:
        return ImageReader(str(LOGO_PATH)) if LOGO_PATH.is_file() else None
    except Exception:
        return None


def safe(text: object) -> str:
    out = []
    raw = str(text if text is not None else "")
    for ch in ascii_rupee(raw) if RUPEE in raw else raw:  # the rupee sign is not in WinAnsi
        if ch in "\r\n\t":
            out.append(" ")
        elif ord(ch) < 32 or ord(ch) == 127:
            continue
        else:
            try:
                ch.encode("cp1252")
                out.append(ch)
            except UnicodeEncodeError:
                out.append("?")
    return "".join(out)


def money(x: Decimal) -> str:
    """An amount without the sign, Indian grouping: '12,34,567.50'."""
    return fmt_amount(x)


def width(text: str, font: str, size: float) -> float:
    return stringWidth(text, font, size)


def wrap(text: str, font: str, size: float, max_w: float) -> list[str]:
    """Greedy word wrap; a word wider than the column is hard-split."""
    text = safe(text)
    lines: list[str] = []
    cur = ""
    for word in text.split():
        while width(word, font, size) > max_w:  # hard split an over-long token
            k = len(word)
            while k > 1 and width(word[:k], font, size) > max_w:
                k -= 1
            if cur:
                lines.append(cur)
                cur = ""
            lines.append(word[:k])
            word = word[k:]
        trial = f"{cur} {word}".strip()
        if width(trial, font, size) <= max_w:
            cur = trial
        else:
            lines.append(cur)
            cur = word
    if cur:
        lines.append(cur)
    return lines or [""]


def fit(text: str, font: str, size: float, max_w: float, min_size: float = 5.0) -> float:
    while size > min_size and width(text, font, size) > max_w:
        size -= 0.25
    return size


class Slip:
    COMPRESS = 1  # tests set 0 to grep drawn text in the raw PDF bytes
    FONT, FONT_BOLD = REG, BOLD  # subclasses may switch to a monospace face (Z/X reports use Courier)
    MAX_PAGE_H: float | None = None  # when set, a longer roll is split over several pages (Z/X reports use 2500)

    def __init__(self, title: str, width_mm: int = DEFAULT_WIDTH_MM):
        if width_mm not in SLIP_WIDTHS_MM:
            raise ValueError(f"unsupported slip width {width_mm} mm")
        self.width_mm = width_mm
        self.WIDTH = {80: 226.8}.get(width_mm, width_mm * MM)  # 80 mm stays byte-identical to the old fixed width
        self.MARGIN = SLIP_WIDTHS_MM[width_mm]
        self.INNER = self.WIDTH - 2 * self.MARGIN
        self.narrow = width_mm < 80  # 58 mm: layouts that need a wide table switch to stacked rows
        self.title = safe(title)
        self.y = 8.0  # distance from the top of the paper
        self.ops: list[tuple] = []

    # -- primitives (each records a draw op; y is the baseline distance from the top)
    def _line_h(self, size: float) -> float:
        return size * 1.28

    def text(self, s: str, size: float = 8.5, bold: bool = False, align: str = "l", x: float | None = None,
             w: float | None = None, grey: bool = False, fit_to: float | None = None) -> None:
        """Place one line at the current y without advancing (use `advance`)."""
        s, font = safe(s), self.FONT_BOLD if bold else self.FONT
        if fit_to:
            size = fit(s, font, size, fit_to)
        self.ops.append(("text", s, font, size, align, x, w, self.y + size, grey))

    def advance(self, size: float, extra: float = 0) -> None:
        self.y += self._line_h(size) + extra

    def line(self, s: str, size: float = 8.5, bold: bool = False, align: str = "c", grey: bool = False,
             extra: float = 0) -> None:
        font = self.FONT_BOLD if bold else self.FONT
        for part in wrap(s, font, size, self.INNER):
            self.text(part, size, bold, align, grey=grey)
            self.advance(size)
        self.y += extra

    def pair(self, left: str, right: str, size: float = 8.5, bold: bool = False, rbold: bool | None = None,
             extra: float = 0) -> None:
        """Left text and right-aligned text on one baseline; the left side shrinks/wraps if they collide."""
        rb = bold if rbold is None else rbold
        right = safe(right)
        rw = width(right, self.FONT_BOLD if rb else self.FONT, size)
        room = self.INNER - rw - 6
        lines = wrap(left, self.FONT_BOLD if bold else self.FONT, size, room)
        self.text(lines[0], size, bold, "l")
        self.text(right, size, rb, "r")
        self.advance(size)
        for extra_line in lines[1:]:
            self.text(extra_line, size, bold, "l")
            self.advance(size)
        self.y += extra

    def labelled(self, label: str, value: str, size: float = 8.5) -> None:
        """'Name: <bold value>' on one line (wraps the value)."""
        label = safe(label)
        lw = width(label, self.FONT, size)
        parts = wrap(value, self.FONT_BOLD, size, self.INNER - lw)
        self.text(label, size, False, "l")
        self.text(parts[0], size, True, "l", x=self.MARGIN + lw)
        self.advance(size)
        for p in parts[1:]:
            self.text(p, size, True, "l", x=self.MARGIN + lw)
            self.advance(size)

    def image(self, img: ImageReader, width_pt: float, gap: float = 3.0) -> None:
        """Centred picture of the given width (aspect ratio kept) at the current y."""
        iw, ih = img.getSize()
        h = width_pt * ih / iw
        self.ops.append(("image", img, width_pt, h, self.y))
        self.y += h + gap

    def qr(self, data: str, size_pt: float = 110.0, gap: float = 3.0) -> None:
        """Centred vector QR code (square, size_pt wide) at the current y."""
        self.ops.append(("qr", data, size_pt, self.y))
        self.y += size_pt + gap

    def space(self, h: float) -> None:
        self.y += h

    def rule(self, dashed: bool = False, pad: float = 3.0, heavy: bool = False) -> None:
        self.y += pad
        self.ops.append(("rule", self.y, dashed, heavy))
        self.y += pad + (0.6 if heavy else 0.3)

    def box(self, s: str, size: float, pad: float = 4.0) -> None:
        """Inverted (white on black) full-width banner, centred."""
        h = self._line_h(size) + 2 * pad
        self.ops.append(("banner", safe(s), size, self.y, h))
        self.y += h + 3

    def cut_line(self) -> None:
        self.space(8)
        self.rule(dashed=True, pad=0)
        self.space(10)

    # -- output
    @staticmethod
    def _top(op: tuple) -> float:
        kind = op[0]
        if kind == "text":
            return op[7] - op[3]
        if kind == "rule":
            return op[1]
        return op[4] if kind == "image" else op[3]

    def render(self) -> bytes:
        total = max(self.y + 4, 60.0)
        if not self.MAX_PAGE_H or total <= self.MAX_PAGE_H:
            pages, height = [(0.0, self.ops)], total
        else:  # split on op boundaries: each op lands on the page its top edge falls in
            n = int(total // self.MAX_PAGE_H) + 1
            height = self.MAX_PAGE_H + 14  # small overlap room so nothing straddling the cut is clipped
            buckets: list[list[tuple]] = [[] for _ in range(n)]
            for op in self.ops:
                buckets[min(int(self._top(op) // self.MAX_PAGE_H), n - 1)].append(op)
            pages = [(i * self.MAX_PAGE_H, b) for i, b in enumerate(buckets) if b]
        buf = io.BytesIO()
        c = canvas.Canvas(buf, pagesize=(self.WIDTH, height), pageCompression=self.COMPRESS)
        c.setTitle(self.title)
        c.setAuthor("")
        for offset, ops in pages:
            self._draw(c, ops, height, offset)
            c.showPage()
        c.save()
        return buf.getvalue()

    def _draw(self, c, ops: list[tuple], height: float, offset: float) -> None:
        for op in ops:
            kind = op[0]
            if kind == "text":
                _, s, font, size, align, x, w, base, grey = op
                c.setFont(font, size)
                c.setFillGray(0.35 if grey else 0)
                yy = height - (base - offset)
                if align == "c":
                    c.drawCentredString(self.WIDTH / 2, yy, s)
                elif align == "r":
                    c.drawRightString((x if x is not None else self.WIDTH - self.MARGIN), yy, s)
                else:
                    c.drawString(x if x is not None else self.MARGIN, yy, s)
                c.setFillGray(0)
            elif kind == "rule":
                _, y, dashed, heavy = op
                c.setLineWidth(0.9 if heavy else 0.5)
                c.setDash(*((2.5, 2.5) if dashed else ()))
                c.line(self.MARGIN, height - (y - offset), self.WIDTH - self.MARGIN, height - (y - offset))
                c.setDash()
            elif kind == "image":
                _, img, w, h, top = op
                c.drawImage(img, (self.WIDTH - w) / 2, height - (top - offset) - h, w, h, mask="auto")
            elif kind == "qr":
                _, data, size, top = op
                from reportlab.graphics import renderPDF
                from reportlab.graphics.barcode.qr import QrCodeWidget
                from reportlab.graphics.shapes import Drawing
                w = QrCodeWidget(data, barLevel="M", barBorder=1)
                x0, y0, x1, y1 = w.getBounds()
                d = Drawing(size, size, transform=[size / (x1 - x0), 0, 0, size / (y1 - y0), 0, 0])
                d.add(w)
                renderPDF.draw(d, c, (self.WIDTH - size) / 2, height - (top - offset) - size)
            elif kind == "banner":
                _, s, size, top, h = op
                top -= offset
                c.setFillGray(0)
                c.rect(self.MARGIN, height - top - h, self.INNER, h, stroke=0, fill=1)
                c.setFillGray(1)
                c.setFont(BOLD, fit(s, BOLD, size, self.INNER - 8))
                c.drawCentredString(self.WIDTH / 2, height - top - h + (h - size) / 2 + size * 0.18, s)
                c.setFillGray(0)
