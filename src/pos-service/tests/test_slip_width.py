"""Slip paper width per restaurant (restaurants.slip_width_mm): 80 mm stays as it was, 58 mm gets its own layout."""
import os

os.environ.setdefault("ENV", "development")

from types import SimpleNamespace as NS

import pytest

from app.services import thermal as T


def test_default_is_the_old_80mm_layout():
    s = T.Slip("x")
    assert (s.width_mm, s.WIDTH, s.MARGIN, s.narrow) == (80, 226.8, 11.0, False)
    assert s.INNER == pytest.approx(T.INNER)


def test_58mm_slip_is_narrower_and_marked_narrow():
    s = T.Slip("x", 58)
    assert s.narrow and s.WIDTH == pytest.approx(164.4, abs=0.1)
    assert s.INNER == pytest.approx(s.WIDTH - 2 * s.MARGIN) and s.INNER < T.INNER


def test_unsupported_width_is_refused():
    with pytest.raises(ValueError):
        T.Slip("x", 70)


class _Db:
    def __init__(self, rest): self.rest = rest
    def get(self, model, key): return self.rest


@pytest.mark.parametrize("rest, want", [(NS(slip_width_mm=58), 58), (NS(slip_width_mm=80), 80), (NS(slip_width_mm=None), 80),
                                        (NS(slip_width_mm=70), 80), (NS(), 80), (None, 80)])
def test_width_comes_from_the_restaurant_with_a_safe_fallback(rest, want):
    assert T.width_mm_of(_Db(rest), "r1") == want


def test_rendered_pdf_page_width_follows_the_slip_width():
    for mm, pts in ((80, 226.8), (58, 164.4)):
        s = T.Slip("x", mm)
        s.line("Roll Express", 13, True)
        assert f"{pts:.1f}".encode() in s.render().split(b"/MediaBox")[1][:40]


class _PrinterDb(_Db):
    def __init__(self, rest, printers): super().__init__(rest); self.printers = printers
    def scalars(self, q): return iter(self.printers)


def _p(columns, role="counter"): return NS(columns=columns, role=role)


@pytest.mark.parametrize("printers, role, want", [
    ([_p(32)], "counter", 58), ([_p(42)], "counter", 80), ([_p(48)], "counter", 80), ([_p(36)], "counter", 58),
    ([_p(42, "kitchen"), _p(32)], "counter", 58),        # the bill follows the counter printer
    ([_p(42, "kitchen"), _p(32)], "kitchen", 80),        # the KOT follows the kitchen printer
    ([_p(32)], "kitchen", 58),                           # no kitchen printer: the counter printer's paper
])
def test_width_follows_the_printer_columns(printers, role, want):
    assert T.width_mm_of(_PrinterDb(NS(slip_width_mm=80), printers), "r1", "o1", role) == want


def test_no_printer_falls_back_to_the_restaurant_setting():
    assert T.width_mm_of(_PrinterDb(NS(slip_width_mm=58), []), "r1", "o1") == 58
    assert T.width_mm_of(_PrinterDb(NS(slip_width_mm=80), []), "r1", "o1") == 80
