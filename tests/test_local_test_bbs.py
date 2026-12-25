"""Local test mode against the real Aether BBS (github.com/KK4ODA/aether-bbs).

Skipped unless a checkout is found: $AETHER_BBS_DIR, or aether-bbs next
to this repository.  The BBS runs in its own Python (tests/bbs_harness.py):
it has a ``vara`` package of its own.
"""

import os
import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest

import test_local_test
from conftest import pump

win = test_local_test.win          # the main window in local test mode
text = test_local_test.text

HERE = Path(__file__).resolve().parent


def _find_bbs():
    candidates = [os.environ.get("AETHER_BBS_DIR", ""),
                  HERE.parent.parent / "aether-bbs",
                  HERE.parent.parent / "kk4oda" / "aether-bbs"]
    for c in candidates:
        if c and (Path(c) / "vara" / "interface.py").is_file():
            return Path(c)
    return None


BBS_DIR = _find_bbs()
if BBS_DIR is None:
    pytest.skip("no Aether BBS checkout (set AETHER_BBS_DIR)", allow_module_level=True)
if subprocess.run([sys.executable, "-I", "-c", "import pydantic, tomli_w"],
                  capture_output=True).returncode:
    pytest.skip("the Aether BBS needs pydantic and tomli-w", allow_module_level=True)


class BBS:
    """The real BBS in a child process."""

    def __init__(self, cmd_port, data_port, work, user="", password=""):
        args = [sys.executable, "-I", str(HERE / "bbs_harness.py"), str(BBS_DIR),
                str(cmd_port), str(data_port), str(work)]
        if user:
            args += [user, password]
        self.proc = subprocess.Popen(args, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                     stderr=subprocess.PIPE, text=True)
        self.out, self.err = [], []
        for stream, into in ((self.proc.stdout, self.out), (self.proc.stderr, self.err)):
            threading.Thread(target=lambda s=stream, i=into: i.extend(iter(s.readline, "")),
                             daemon=True).start()

    def state(self, timeout=40):
        end = time.time() + timeout
        while time.time() < end and not any(l.startswith("STATE") for l in self.out):
            time.sleep(0.1)
        return next((l.strip() for l in self.out if l.startswith("STATE")), None)

    @property
    def log(self):
        return "".join(self.err)

    def stop(self):
        try:
            self.proc.stdin.close()
            self.proc.wait(timeout=10)
        except Exception:
            self.proc.kill()


@pytest.fixture
def bbs_factory(tmp_path):
    started = []

    def start(cmd_port, data_port, **kw):
        b = BBS(cmd_port, data_port, tmp_path, **kw)
        started.append(b)
        return b
    yield start
    for b in started:
        b.stop()


def test_bbs_instance_reaches_listening_with_no_wrong(qapp, bbs_factory):
    from vara.local_test import LocalTestModem
    m = LocalTestModem()
    m.listen(0, 0)
    try:
        bbs = bbs_factory(m.cmd_port, m.data_port)
        assert bbs.state() == "STATE LISTENING WRONG=0", bbs.log[-3000:]
        assert "WRONG" not in bbs.log
        assert m.bbs_call == "N0BBS-10" and m.bbs_listening
    finally:
        m.shutdown()


def test_session_with_the_real_bbs(qapp, win, bbs_factory):
    """Connect, HMAC login, ;TRANSPORT?, a command and Bye — the BBS's own
    session code on one side, Aether Term's on the other."""
    win.passwords.set_password("N0BBS-10", "s3cret-pw", operator="KK4ODA")
    bbs = bbs_factory(win.modem.cmd_port, win.modem.data_port,
                      user="KK4ODA", password="s3cret-pw")
    assert bbs.state() == "STATE LISTENING WRONG=0", bbs.log[-3000:]
    assert pump(qapp, until=lambda: "N0BBS-10 attached" in win.modem_status_label.text())
    win._on_connect()
    assert pump(qapp, until=lambda: "CONNECTED to N0BBS-10" in text(win), timeout=15)
    assert pump(qapp, until=lambda: "Authentication successful" in text(win), timeout=20), \
        text(win)[-1500:] + bbs.log[-3000:]
    assert pump(qapp, until=lambda: win.transport_label.text() == "BBS link: VARA_FM",
                timeout=20), text(win)[-1500:]
    # (the BBS checks its internet link before its first prompt)
    assert pump(qapp, until=lambda: text(win).endswith("\n> "), timeout=30), text(win)[-800:]
    shown = text(win)
    assert ";TRANSPORT" not in shown and ";AUTH" not in shown
    assert "Enter password" not in shown
    assert "> \n\n> " not in shown and "> > " not in shown, shown[-800:]
    win._send_text("H")
    assert pump(qapp, until=lambda: text(win).count("\n> ") >= 2
                and text(win).endswith("\n> "), timeout=20), text(win)[-800:]
    assert ";TRANSPORT" not in text(win)
    win._send_text("B")
    assert pump(qapp, until=lambda: "*** DISCONNECTED ***" in text(win), timeout=20), \
        text(win)[-1500:]
    assert pump(qapp, until=lambda: win.connect_btn.isEnabled())
    assert "WRONG" not in bbs.log, bbs.log[-3000:]


def test_stranger_gets_the_bbs_guest_session(qapp, win, bbs_factory):
    win.config.set("local_test_callsign", "N0CALL")
    bbs = bbs_factory(win.modem.cmd_port, win.modem.data_port)
    assert bbs.state() == "STATE LISTENING WRONG=0", bbs.log[-3000:]
    assert pump(qapp, until=lambda: "N0BBS-10 attached" in win.modem_status_label.text())
    win._on_connect()
    assert pump(qapp, until=lambda: "CONNECTED to N0BBS-10" in text(win), timeout=15)
    # the BBS took the caller from CONNECTED, and treats it as a stranger
    assert pump(qapp, until=lambda: "RF session connected: N0CALL" in bbs.log,
                timeout=15), bbs.log[-2000:]
    assert pump(qapp, until=lambda: text(win).endswith("\n> ")
                or text(win).endswith(": "), timeout=20), text(win)[-1200:]
    assert "Authentication" not in text(win)
    # BBS 1.4.0 answers ;TRANSPORT? in a guest session too: hidden
    assert pump(qapp, until=lambda: win.transport_label.text() == "BBS link: VARA_FM",
                timeout=20), text(win)[-1200:]
    pump(qapp, 1.0)
    assert ";TRANSPORT" not in text(win)
    assert "WRONG" not in bbs.log


# ── Against BBS 1.4.0: file transfer, WLREG, chat, ;TRANSPORT ─────────

SAMPLE = bytes(range(256)) * 40          # GENERAL/sample.bin (bbs_harness.py)


def _logged_in(qapp, win, bbs_factory):
    """A logged-in session at the BBS's first prompt."""
    win.passwords.set_password("N0BBS-10", "s3cret-pw", operator="KK4ODA")
    bbs = bbs_factory(win.modem.cmd_port, win.modem.data_port,
                      user="KK4ODA", password="s3cret-pw")
    assert bbs.state() == "STATE LISTENING WRONG=0", bbs.log[-3000:]
    assert pump(qapp, until=lambda: "N0BBS-10 attached" in win.modem_status_label.text())
    win._on_connect()
    assert pump(qapp, until=lambda: "Authentication successful" in text(win), timeout=25), \
        text(win)[-1500:] + bbs.log[-3000:]
    assert pump(qapp, until=lambda: text(win).endswith("\n> "), timeout=30), text(win)[-800:]
    return bbs


def _command(qapp, win, cmd, until, timeout=20):
    win._send_text(cmd)
    assert pump(qapp, until=until, timeout=timeout), text(win)[-1500:]


def test_fg_downloads_checks_and_saves_the_file(qapp, win, bbs_factory, tmp_path):
    downloads = tmp_path / "dl"
    win.config.set("downloads_dir", str(downloads))
    bbs = _logged_in(qapp, win, bbs_factory)
    # The BBS waits 10 s for CANCEL, then streams
    _command(qapp, win, "FG GENERAL sample.bin",
             lambda: "[FG] Saved sample.bin" in text(win), timeout=40)
    saved = downloads / "sample.bin"
    assert saved.read_bytes() == SAMPLE
    shown = text(win)
    assert "Receiving sample.bin from GENERAL: 10240 bytes" in shown
    assert f"to {saved}" in shown and "CRC-32" in shown
    assert "AAECAwQF" not in shown and "EOF sample.bin" not in shown    # no base64
    assert "FILE sample.bin" not in shown and "(Type CANCEL" not in shown
    assert pump(qapp, until=lambda: text(win).endswith("\n> "), timeout=10)
    assert win._transfer is None and win.transfer_progress.isHidden()
    # Again: a new name, never over the first
    _command(qapp, win, "FG GENERAL sample.bin",
             lambda: text(win).count("[FG] Saved sample.bin") == 2, timeout=40)
    assert (downloads / "sample (2).bin").read_bytes() == SAMPLE
    assert saved.read_bytes() == SAMPLE
    assert "WRONG" not in bbs.log


def test_fg_cancel_within_the_window(qapp, win, bbs_factory, tmp_path):
    win.config.set("downloads_dir", str(tmp_path / "dl"))
    _logged_in(qapp, win, bbs_factory)
    _command(qapp, win, "FG GENERAL sample.bin",
             lambda: not win.transfer_cancel_btn.isHidden()
             and win.transfer_cancel_btn.isEnabled())
    win.transfer_cancel_btn.click()
    assert pump(qapp, until=lambda: "[FG] Download of sample.bin cancelled." in text(win),
                timeout=15), text(win)[-1000:]
    assert "Transfer cancelled." in text(win)
    assert not (tmp_path / "dl").exists()
    assert pump(qapp, until=lambda: text(win).endswith("\n> "), timeout=10)


def test_fg_of_a_missing_file_shows_the_bbs_answer(qapp, win, bbs_factory):
    _logged_in(qapp, win, bbs_factory)
    _command(qapp, win, "FG GENERAL nothing.txt",
             lambda: "File not found: GENERAL/nothing.txt" in text(win))
    assert pump(qapp, until=lambda: text(win).endswith("\n> "))
    assert win._transfer is None


def _upload(qapp, win, monkeypatch, path, cmd, until, timeout=30):
    from gui.main_window import MainWindow
    monkeypatch.setattr(MainWindow, "_pick_upload_file", lambda self, suggested="": str(path))
    _command(qapp, win, cmd, until, timeout)


def test_fp_uploads_the_file(qapp, win, bbs_factory, tmp_path, monkeypatch):
    bbs = _logged_in(qapp, win, bbs_factory)
    local = tmp_path / "my notes.txt"
    local.write_bytes(b"".join(b"Line %04d of the test upload.\r\n" % i for i in range(300)))
    _upload(qapp, win, monkeypatch, local, "FP GENERAL",
            lambda: "[FP] my_notes.txt uploaded" in text(win))
    shown = text(win)
    assert "OK my_notes.txt" in shown and "stored in GENERAL." in shown
    assert "Send: PUTFILE" not in shown and "GO\n" not in shown
    assert (tmp_path / "files" / "GENERAL" / "my_notes.txt").read_bytes() == local.read_bytes()
    assert pump(qapp, until=lambda: text(win).endswith("\n> "), timeout=10)
    # The file is in the BBS's list, with its description given on FP
    other = tmp_path / "b.txt"
    other.write_text("second file\n")
    _upload(qapp, win, monkeypatch, other, "FP GENERAL b.txt Second test",
            lambda: "[FP] b.txt uploaded" in text(win))
    _command(qapp, win, "FL GENERAL", lambda: "Second test" in text(win))
    assert "WRONG" not in bbs.log


def test_fp_shows_the_bbs_error(qapp, win, bbs_factory, tmp_path, monkeypatch):
    _logged_in(qapp, win, bbs_factory)
    local = tmp_path / "tool.exe"
    local.write_bytes(b"not really a program\n")
    _upload(qapp, win, monkeypatch, local, "FP GENERAL tool.exe",
            lambda: "[FP] Upload of tool.exe failed." in text(win))
    assert "ERROR " in text(win)
    assert not (tmp_path / "files" / "GENERAL" / "tool.exe").exists()
    assert pump(qapp, until=lambda: text(win).endswith("\n> "), timeout=10)


def test_fp_too_large_is_refused_before_sending(qapp, win, bbs_factory, tmp_path,
                                                monkeypatch):
    bbs = _logged_in(qapp, win, bbs_factory)
    local = tmp_path / "big.txt"
    with open(local, "wb") as f:
        f.truncate(6 * 1024 * 1024)             # the BBS says "Max size: 5 MB."
    sent = []
    real_send = win.modem.send_data
    monkeypatch.setattr(win.modem, "send_data", lambda t: sent.append(t) or real_send(t))
    _upload(qapp, win, monkeypatch, local, "FP GENERAL big.txt",
            lambda: "Upload cancelled." in text(win))
    assert "the BBS takes at most 5 MB. Not sent." in text(win)
    assert not any(t.startswith("PUTFILE") for t in sent), sent
    assert "File too large" not in text(win)
    assert pump(qapp, until=lambda: text(win).endswith("\n> "), timeout=10)
    assert "WRONG" not in bbs.log


def test_fp_cancel_button(qapp, win, bbs_factory, tmp_path, monkeypatch):
    _logged_in(qapp, win, bbs_factory)
    local = tmp_path / "c.txt"
    local.write_text("cancel me\n")
    from gui.main_window import MainWindow
    monkeypatch.setattr(MainWindow, "_pick_upload_file", lambda self, suggested="": str(local))
    win._send_text("FP GENERAL c.txt")
    assert not win.transfer_cancel_btn.isHidden() and win.transfer_cancel_btn.isEnabled()
    win.transfer_cancel_btn.click()
    assert pump(qapp, until=lambda: "[FP] Upload of c.txt cancelled." in text(win),
                timeout=15), text(win)[-1000:]
    assert not (tmp_path / "files" / "GENERAL" / "c.txt").exists()
    assert win._transfer is None
    assert pump(qapp, until=lambda: text(win).endswith("\n> "), timeout=10)


def test_wlreg_cancel_tells_the_bbs(qapp, win, bbs_factory, monkeypatch):
    import gui.main_window as mw
    asked = []
    monkeypatch.setattr(mw.QInputDialog, "getText",
                        staticmethod(lambda *a, **k: asked.append(a) or ("", False)))
    _logged_in(qapp, win, bbs_factory)
    t0 = time.time()
    _command(qapp, win, "WLREG", lambda: "Registration cancelled." in text(win))
    assert asked and time.time() - t0 < 15      # not the BBS's 2 minute wait
    assert "[WLREG] Registration cancelled" in text(win)
    assert pump(qapp, until=lambda: text(win).endswith("\n> "), timeout=10)
    # The next command is a command again, not the answer to WLREG
    _command(qapp, win, "H", lambda: "Commands:" in text(win))


def test_chat_indicator_with_bbs_1_4_0(qapp, win, bbs_factory):
    _logged_in(qapp, win, bbs_factory)
    _command(qapp, win, "CHAT", lambda: not win._chat_label.isHidden())
    assert win._chat_label.text() == "CHAT: LOCAL"
    _command(qapp, win, "/EXIT", lambda: "Left chat room" in text(win))
    assert win._chat_label.isHidden()


def test_help_lists_what_the_bbs_help_lists(qapp, win, bbs_factory):
    """Every command in the BBS's H output is in Help → BBS Commands."""
    import re as _re
    _logged_in(qapp, win, bbs_factory)
    _command(qapp, win, "H", lambda: "This help" in text(win))
    bbs_help = text(win).split("Commands:")[-1]
    ours = win._commands_ref_html().replace("&lt;", "<").replace("&gt;", ">")
    for line in bbs_help.splitlines():
        m = _re.match(r"\s+(.+?)\s+- (.+)$", line)
        if not m:
            continue
        for cmd in _re.split(r"\s*/\s*", m.group(1)):
            word = cmd.split()[0]
            assert f"<b>{word}" in ours or f"/ {word}" in ours, (word, line)
