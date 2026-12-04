"""A USB descriptor pads names with NUL bytes ("USB Print\\0\\0\\0 USB Printer Port\\0"); PostgreSQL refuses a NUL, which showed as
"A value in this request cannot be saved" when adding a printer (Brew & Bite, 2026-12-04). The schemas now turn control characters
into spaces, for the printer form and for the hub heartbeat alike."""
from app.schemas.printing import HeartbeatIn, PrinterIn

RAW = "USB Print" + "\x00" * 9 + " USB Printer Port" + "\x00" * 8
CLEAN = "USB Print USB Printer Port"


def test_system_name_with_nuls_is_cleaned():
    p = PrinterIn(name="erp", connection="system", system_name=RAW, columns=48)
    assert p.system_name == CLEAN


def test_name_and_host_lose_control_characters():
    assert PrinterIn(name="a\x00b\tc", connection="lan", host="10.0.0.5").name == "a b c"


def test_heartbeat_names_and_status_keys_are_cleaned_and_agree():
    h = HeartbeatIn(system_printers=[RAW, "\x00\x00"], printer_status={RAW: "online"})
    assert h.system_printers == [CLEAN]
    assert list(h.printer_status) == [CLEAN]
