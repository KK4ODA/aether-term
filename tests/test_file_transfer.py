"""The FG / FP protocol (src/file_transfer.py), line by line as the BBS sends it."""

import base64
import binascii

import pytest

import file_transfer as ft
from file_transfer import Download, Upload

DATA = bytes(range(256)) * 5 + b"tail"


def _bbs_fg(data, name="f.bin"):
    """What aether-bbs _cmd_file_get sends for *data*, as lines."""
    enc = base64.b64encode(data).decode()
    crc = f"{binascii.crc32(data) & 0xFFFFFFFF:08x}"
    return ([f"FILE {name} {len(data)} {crc}", "(Type CANCEL within 10s to abort)"]
            + [enc[i:i + 60] for i in range(0, len(enc), 60)] + [f"EOF {name}"])


def test_crc_and_lines_match_the_bbs():
    assert ft.crc32_hex(b"") == "00000000"
    assert ft.crc32_hex(b"123456789") == "cbf43926"
    lines = ft.b64_lines(DATA)
    assert all(len(x) == 60 for x in lines[:-1]) and 0 < len(lines[-1]) <= 60
    assert base64.b64decode("".join(lines)) == DATA


def test_download_hides_the_transfer_and_checks_it():
    d = Download("general", "f.bin")
    assert d.feed("") is False                 # the BBS's blank line before FILE
    for line in _bbs_fg(DATA):
        assert d.feed(line) is True
    assert d.done and d.data == DATA and d.outcome[0] == "success"
    assert d.size == len(DATA) and d.received >= len(DATA) - 2


def test_download_name_with_spaces():
    d = Download("GENERAL", "my file.txt")
    for line in _bbs_fg(b"hello", name="my file.txt"):
        d.feed(line)
    assert d.done and d.name == "my file.txt" and d.data == b"hello"


@pytest.mark.parametrize("change,expect", [
    (lambda ls: [ls[0].replace(f" {len(DATA)} ", f" {len(DATA) + 1} ")] + ls[1:], "size mismatch"),
    (lambda ls: [ls[0][:-8] + "00000000"] + ls[1:], "CRC mismatch"),
    (lambda ls: ls[:2] + ls[3:], "size mismatch"),            # a line lost
])
def test_download_reports_a_bad_file(change, expect):
    d = Download("GENERAL", "f.bin")
    for line in change(_bbs_fg(DATA)):
        d.feed(line)
    assert d.done and d.data is None
    assert d.outcome[0] == "error" and expect in d.outcome[1] and "Not saved" in d.outcome[1]


def test_download_not_found_is_no_transfer():
    d = Download("GENERAL", "x")
    assert d.feed("File not found: GENERAL/x") is False
    assert d.done and d.outcome is None


def test_download_cancel_in_the_window():
    d = Download("GENERAL", "f.bin")
    d.feed(_bbs_fg(DATA)[0])
    assert d.can_cancel() and d.cancel() == "CANCEL"
    assert not d.can_cancel() and d.cancel() is None
    assert d.feed("Transfer cancelled.") is False          # shown
    assert d.done and "cancelled" in d.outcome[1]


def test_download_cancel_after_the_window_discards():
    d = Download("GENERAL", "f.bin")
    lines = _bbs_fg(DATA)
    for line in lines[:4]:
        d.feed(line)
    assert d.cancel() is None and d.discard
    for line in lines[4:]:
        assert d.feed(line) is True                         # still hidden
    assert d.done and d.data is None and "thrown away" in d.outcome[1]


def test_unfinished_lines_are_hidden_only_during_the_transfer():
    d = Download("GENERAL", "f.bin")
    assert not d.hides_unfinished_line()
    d.feed(_bbs_fg(DATA)[0])
    assert d.hides_unfinished_line()


def test_unique_path_never_overwrites(tmp_path):
    p1 = ft.save_new_file(tmp_path / "d", "a.txt", b"1")
    p2 = ft.save_new_file(tmp_path / "d", "a.txt", b"2")
    p3 = ft.save_new_file(tmp_path / "d", "a.txt", b"3")
    assert [p.name for p in (p1, p2, p3)] == ["a.txt", "a (2).txt", "a (3).txt"]
    assert p1.read_bytes() == b"1" and p3.read_bytes() == b"3"


@pytest.mark.parametrize("name,local,bbs", [
    ("../../etc/passwd", "passwd", "passwd"),
    ("C:\\x\\a b.txt", "a b.txt", "a_b.txt"),
    ('what?.txt', "what_.txt", "what.txt"),
    ("..", "download", ""),
])
def test_file_names(name, local, bbs):
    assert ft.local_filename(name) == local
    assert ft.bbs_filename(name) == bbs


def test_commands():
    assert ft.FG_COMMAND.match("fg general a.txt").groups() == ("general", "a.txt")
    assert not ft.FG_COMMAND.match("FG general")
    assert ft.FP_COMMAND.match("FP GENERAL a.txt My file").groups() == ("GENERAL", "a.txt", "My file")
    assert ft.FP_COMMAND.match("FP GENERAL").groups() == ("GENERAL", None, None)
    assert ft.FP_COMMAND.match("FP").group(1) is None
    assert not ft.FP_COMMAND.match("FPX")


def _instructions(name="a.txt", mb=5):
    return ["", f"Ready to receive {name} in GENERAL.", f"Max size: {mb} MB.  Encoding: BASE64.",
            f"Send: PUTFILE GENERAL {name} <size> <crc32hex> [desc]",
            "Then base64 data lines, then EOF"]


@pytest.fixture
def upfile(tmp_path):
    p = tmp_path / "a.txt"
    p.write_bytes(DATA)
    return p


def test_upload_conversation(upfile):
    u = Upload(upfile, "general", "a.txt", "A test")
    shown = [x for x in _instructions() if not u.feed(x)]
    assert shown == ["", "Ready to receive a.txt in GENERAL.", "Max size: 5 MB.  Encoding: BASE64."]
    assert u.limit == 5 * 1024 * 1024
    assert u.outgoing == [f"PUTFILE GENERAL a.txt {len(DATA)} {ft.crc32_hex(DATA)} A test"]
    assert u.state == Upload.WAIT_GO
    assert u.feed("GO") is True and u.state == Upload.SENDING
    sent = []
    while u.state == Upload.SENDING:
        sent += u.next_lines(4)
    assert sent[-1] == "EOF" and base64.b64decode("".join(sent[:-1])) == DATA
    assert u.sent == len(DATA)
    assert u.feed("OK a.txt (1.3 KB) stored in GENERAL.") is False
    assert u.done and u.outcome[0] == "success"


def test_upload_after_keepalive_prompts(upfile):
    """The BBS's idle "\\r\\n> " can sit in front of GO."""
    u = Upload(upfile, "GENERAL", "a.txt")
    for x in _instructions():
        u.feed(x)
    assert u.feed("> GO") is True and u.state == Upload.SENDING


def test_upload_exact_multiple_of_the_batch(tmp_path):
    p = tmp_path / "b.txt"
    p.write_bytes(b"x" * 45 * 8)                     # 8 lines of 60
    u = Upload(p, "GENERAL", "b.txt")
    for x in _instructions("b.txt"):
        u.feed(x)
    u.feed("GO")
    assert len(u.next_lines(4)) == 4 and len(u.next_lines(4)) == 4
    assert u.next_lines(4) == ["EOF"] and u.state == Upload.WAIT_RESULT


def test_upload_too_large_cancels_before_any_data(tmp_path):
    p = tmp_path / "big.txt"
    with open(p, "wb") as f:
        f.truncate(2 * 1024 * 1024 + 1)
    u = Upload(p, "GENERAL", "big.txt")
    for x in _instructions("big.txt", mb=2):
        u.feed(x)
    assert u.outgoing == ["CANCEL"] and u.data_lines == []
    u.feed("Upload cancelled.")
    assert u.done and u.outcome[0] == "error" and "at most 2 MB" in u.outcome[1]


def test_upload_refused_before_instructions(upfile):
    u = Upload(upfile, "NOPE", "a.txt")
    assert u.feed("Unknown area: NOPE. Type FA to list areas.") is False
    assert u.done and u.outcome[0] == "error" and u.outgoing == []


@pytest.mark.parametrize("reply", ["ERROR CRC mismatch: expected 1, got 2.",
                                   "ERROR File type '.exe' is not accepted."])
def test_upload_error(upfile, reply):
    u = Upload(upfile, "GENERAL", "a.txt")
    for x in _instructions():
        u.feed(x)
    u.feed("GO")
    while u.state == Upload.SENDING:
        u.next_lines(100)
    assert u.feed(reply) is False
    assert u.done and u.outcome[0] == "error"


@pytest.mark.parametrize("at", ["instructions", "go", "sending"])
def test_upload_cancel_at_any_point(upfile, at):
    u = Upload(upfile, "GENERAL", "a.txt")
    if at != "instructions":
        for x in _instructions():
            u.feed(x)
    if at == "sending":
        u.feed("GO")
        u.next_lines(2)
    assert u.cancel() == "CANCEL"
    assert u.next_lines(10) == [] and not u.can_cancel()
    u.feed("Upload cancelled.")
    assert u.done and u.outcome[0] == "warning"


def test_no_cancel_once_eof_is_sent(upfile):
    u = Upload(upfile, "GENERAL", "a.txt")
    for x in _instructions():
        u.feed(x)
    u.feed("GO")
    while u.state == Upload.SENDING:
        u.next_lines(100)
    assert u.cancel() is None
