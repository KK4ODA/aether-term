"""
file_transfer.py — the Aether BBS file transfer protocol (FG and FP).

The BBS side is in aether-bbs bbs/interactive.py (_cmd_file_get,
_cmd_file_put).  Both directions use base64 in lines of 60 characters
and a CRC-32 of the original bytes, as 8 lowercase hex digits.

Download, after the user sends ``FG <area> <file>``:

    BBS:  FILE <name> <size> <crc32>
          (Type CANCEL within 10s to abort)
          ... any line other than CANCEL, or 10 s of silence ...
          <base64 lines>
          EOF <name>

Upload, after the user sends ``FP <area> <file> [description]``:

    BBS:  Ready to receive <file> in <AREA>.
          Max size: <n> MB.  Encoding: BASE64.
          Send: PUTFILE <AREA> <file> <size> <crc32hex> [desc]
          Then base64 data lines, then EOF
    us:   PUTFILE <area> <file> <size> <crc32> [description]
    BBS:  GO
    us:   <base64 lines>
          EOF
    BBS:  OK <file> (...) stored in <AREA>.   or   ERROR <reason>

CANCEL stops an upload at any point before EOF.

The classes here hold no Qt: the main window feeds them the BBS's lines
and sends what they ask for.
"""

import base64
import binascii
import re
from pathlib import Path
from typing import List, Optional

B64_LINE_LEN = 60

# A command the user typed
FG_COMMAND = re.compile(r"^\s*FG\s+(\S+)\s+(\S.*?)\s*$", re.IGNORECASE)
FP_COMMAND = re.compile(r"^\s*FP(?:\s+(\S+))?(?:\s+(\S+))?(?:\s+(\S.*?))?\s*$",
                        re.IGNORECASE)

# Lines from the BBS
FILE_HEADER = re.compile(r"^FILE\s+(.+)\s+(\d+)\s+([0-9a-fA-F]{8})$")
B64_LINE = re.compile(r"^[A-Za-z0-9+/]+={0,2}$")
MAX_SIZE = re.compile(r"Max size:\s*(\d+)\s*MB", re.IGNORECASE)
# The BBS re-sends "\r\n> " while it waits (a keepalive): that prompt
# can start any line that follows it
_LEADING_PROMPTS = re.compile(r"^(?:>\s?)+")

# Characters the BBS keeps in a stored file name (bbs/filestore.py)
_BBS_NAME_CHARS = re.compile(r"[^A-Za-z0-9._-]")
# Characters not allowed in a file name on Windows (and "/" anywhere)
_LOCAL_BAD_CHARS = re.compile(r'[<>:"/\\|?*\x00-\x1f]')


def crc32_hex(data: bytes) -> str:
    """CRC-32 of *data* as the BBS writes it: 8 lowercase hex digits."""
    return f"{binascii.crc32(data) & 0xFFFFFFFF:08x}"


def b64_lines(data: bytes) -> List[str]:
    """*data* as base64 in lines of 60 characters."""
    enc = base64.b64encode(data).decode("ascii")
    return [enc[i:i + B64_LINE_LEN] for i in range(0, len(enc), B64_LINE_LEN)]


def strip_prompt(line: str) -> str:
    """*line* without the BBS prompts ("> ") in front of it, and trimmed."""
    return _LEADING_PROMPTS.sub("", line.strip()).strip()


def bbs_filename(name: str) -> str:
    """A file name the BBS stores unchanged: letters, digits, ".", "_" and
    "-" (a space becomes "_").  The FP command line splits on spaces."""
    name = Path(name.replace("\\", "/")).name.replace(" ", "_")
    name = _BBS_NAME_CHARS.sub("", name).lstrip(".")    # the BBS refuses ".x"
    return name if any(c.isalnum() for c in name) else ""


def local_filename(name: str) -> str:
    """A safe name to save a download under: no folders, nothing Windows
    refuses.  The BBS chose the name, so it is not trusted."""
    name = _LOCAL_BAD_CHARS.sub("_", Path(name.replace("\\", "/")).name)
    name = name.strip(" .")
    return name or "download"


def unique_path(folder: Path, name: str) -> Path:
    """*folder*/*name*, or *name* with " (2)", " (3)" ... before its
    extension when a file of that name is there already."""
    path = folder / name
    stem, suffix = path.stem, path.suffix
    n = 2
    while path.exists():
        path = folder / f"{stem} ({n}){suffix}"
        n += 1
    return path


def save_new_file(folder: Path, name: str, data: bytes) -> Path:
    """Write *data* to a new file in *folder*; never overwrite one."""
    folder.mkdir(parents=True, exist_ok=True)
    base = local_filename(name)
    while True:
        path = unique_path(folder, base)
        try:
            with open(path, "xb") as f:          # "x": fail if it exists
                f.write(data)
            return path
        except FileExistsError:
            continue                             # made meanwhile: next number


class Download:
    """One FG, from the command until EOF (or until it stops).

    feed() takes each line from the BBS and returns True when the line is
    part of the transfer and must not be shown.  When the transfer is over
    ``done`` is True and ``outcome`` is a (kind, text) pair to report, or
    None when there is nothing to add to what the BBS said.
    """

    WAIT_HEADER = "wait header"      # FG sent, FILE not yet seen
    ANNOUNCED = "announced"          # FILE seen; CANCEL still possible
    DATA = "data"                    # base64 arriving
    DONE = "done"

    def __init__(self, area: str, name: str):
        self.area = area.upper()
        self.name = name
        self.size = 0
        self.crc = ""
        self.state = self.WAIT_HEADER
        self.outcome: Optional[tuple] = None
        self.data: Optional[bytes] = None   # the file, once checked
        self.cancel_sent = False
        self.discard = False                # cancelled too late: drop the data
        self._chunks: List[str] = []
        self._chars = 0

    @property
    def done(self) -> bool:
        return self.state == self.DONE

    @property
    def received(self) -> int:
        """Bytes received so far (from the base64 length)."""
        return self._chars * 3 // 4

    def hides_unfinished_line(self) -> bool:
        """Whether a line still arriving belongs to the transfer."""
        return self.state in (self.ANNOUNCED, self.DATA)

    def can_cancel(self) -> bool:
        return self.state in (self.ANNOUNCED, self.DATA) and not self.cancel_sent \
            and not self.discard

    def cancel(self) -> Optional[str]:
        """The user pressed Cancel.  Returns the line to send to the BBS,
        if any.  Once the data is flowing the BBS does not listen: the
        rest is received and thrown away."""
        if self.state == self.ANNOUNCED and not self.cancel_sent:
            self.cancel_sent = True
            return "CANCEL"
        if self.state == self.DATA:
            self.discard = True
            self._chunks = []
        return None

    def feed(self, line: str) -> bool:
        s = strip_prompt(line)
        if self.state == self.WAIT_HEADER:
            if not s:
                return False
            m = FILE_HEADER.match(s)
            if m:
                self.name, self.size, self.crc = m.group(1), int(m.group(2)), m.group(3).lower()
                self.state = self.ANNOUNCED
                return True
            # "File not found", "Usage: ..." and the like: no transfer
            self._end(None)
            return False

        if self.state == self.ANNOUNCED:
            if s.startswith("(Type CANCEL"):
                return True
            if s == "Transfer cancelled.":
                self._end(("warning", f"[FG] Download of {self.name} cancelled."))
                return False
        if self.state in (self.ANNOUNCED, self.DATA):
            if not s:
                return True
            if s == "EOF" or s.startswith("EOF "):
                self._finish()
                return True
            if B64_LINE.match(s):
                self.state = self.DATA
                self._chars += len(s)
                if not self.discard:
                    self._chunks.append(s)
                return True
            return False                     # something else from the BBS: show it
        return False

    def _end(self, outcome: Optional[tuple]):
        self.state = self.DONE
        self.outcome = outcome
        self._chunks = []

    def _finish(self):
        if self.discard:
            self._end(("warning", f"[FG] Download of {self.name} stopped; "
                                  "what arrived was thrown away."))
            return
        try:
            data = base64.b64decode("".join(self._chunks), validate=True)
        except (binascii.Error, ValueError) as e:
            self._end(("error", f"[FG] {self.name}: the data would not decode ({e}). "
                                "Not saved."))
            return
        if len(data) != self.size:
            self._end(("error", f"[FG] {self.name}: size mismatch, expected {self.size} "
                                f"bytes, got {len(data)}. Not saved."))
            return
        crc = crc32_hex(data)
        if crc != self.crc:
            self._end(("error", f"[FG] {self.name}: CRC mismatch, expected {self.crc}, "
                                f"got {crc}. Not saved."))
            return
        self.data = data
        self._end(("success", ""))          # the window saves it and fills in the text


class Upload:
    """One FP, from the command until the BBS's OK or ERROR.

    feed() takes each line from the BBS and returns True when the line
    must not be shown.  ``outgoing`` collects the lines to send to the
    BBS; the window sends them, and the data lines (data_lines) at its
    own pace once ``state`` is SENDING.
    """

    WAIT_INSTRUCTIONS = "wait instructions"   # FP sent
    WAIT_GO = "wait go"                       # PUTFILE sent
    SENDING = "sending"                       # base64 going out
    WAIT_RESULT = "wait result"               # EOF (or CANCEL) sent
    DONE = "done"

    def __init__(self, path: Path, area: str, name: str, description: str = ""):
        self.path = Path(path)
        self.area = area.upper()
        self.name = name
        self.description = description
        self.size = self.path.stat().st_size
        self.limit = 0                     # bytes, when the BBS states it
        self.state = self.WAIT_INSTRUCTIONS
        self.outcome: Optional[tuple] = None
        self.outgoing: List[str] = []
        self.data_lines: List[str] = []
        self.sent_lines = 0
        self.cancel_sent = False

    @property
    def done(self) -> bool:
        return self.state == self.DONE

    @property
    def sent(self) -> int:
        """Bytes of the file sent so far."""
        return min(self.size, self.sent_lines * B64_LINE_LEN * 3 // 4)

    def hides_unfinished_line(self) -> bool:
        return False

    def can_cancel(self) -> bool:
        return self.state in (self.WAIT_INSTRUCTIONS, self.WAIT_GO, self.SENDING) \
            and not self.cancel_sent

    def cancel(self) -> Optional[str]:
        """The user pressed Cancel: the line to send, if CANCEL still counts."""
        if not self.can_cancel():
            return None
        self.cancel_sent = True
        self.state = self.WAIT_RESULT
        self.data_lines = []
        return "CANCEL"

    def next_lines(self, n: int) -> List[str]:
        """Up to *n* more lines to send while SENDING; EOF is the last."""
        if self.state != self.SENDING:
            return []
        out = self.data_lines[self.sent_lines:self.sent_lines + n]
        self.sent_lines += len(out)
        if self.sent_lines >= len(self.data_lines) and len(out) < n:
            out.append("EOF")
            self.state = self.WAIT_RESULT
        return out

    def feed(self, line: str) -> bool:
        s = strip_prompt(line)
        if self.state == self.DONE or not s:
            return False
        if s == "Upload cancelled.":
            self._end(("warning", f"[FP] Upload of {self.name} cancelled.")
                      if self.outcome is None else self.outcome)
            return False

        if self.state == self.WAIT_INSTRUCTIONS:
            m = MAX_SIZE.search(s)
            if m:
                self.limit = int(m.group(1)) * 1024 * 1024
                return False
            if s.startswith("Ready to receive"):
                return False
            if s.startswith("Send: PUTFILE"):
                if self.limit and self.size > self.limit:
                    # Too big for this BBS: stop before any data goes out
                    self.outgoing.append("CANCEL")
                    self.cancel_sent = True
                    self.state = self.WAIT_RESULT
                    self.outcome = ("error", f"[FP] {self.name} is {self.size} bytes; "
                                             f"the BBS takes at most {self.limit // (1024 * 1024)} MB. "
                                             "Not sent.")
                    return True
                data = self.path.read_bytes()
                self.size = len(data)
                self.data_lines = b64_lines(data)
                header = f"PUTFILE {self.area} {self.name} {self.size} {crc32_hex(data)}"
                if self.description:
                    header += f" {self.description}"
                self.outgoing.append(header)
                self.state = self.WAIT_GO
                return True
            if s.startswith("Then base64"):
                return True
            # "Unknown area", "Permission denied", "Usage: ..." and the like
            self._end(("error", f"[FP] Upload of {self.name} refused by the BBS."))
            return False

        if self.state == self.WAIT_GO:
            if s.startswith("Then base64"):
                return True
            if s == "GO":
                self.state = self.SENDING
                return True
            self._end(("error", f"[FP] Upload of {self.name} refused by the BBS."))
            return False

        if s.startswith("OK "):
            self._end(("success", f"[FP] {self.name} uploaded ({self.size} bytes)."))
            return False
        if s.startswith("ERROR") or s.startswith("Upload timed out") \
                or s.startswith("Bad base64") or s.startswith("Transfer aborted"):
            self._end(("error", f"[FP] Upload of {self.name} failed."))
            return False
        return False

    def _end(self, outcome: Optional[tuple]):
        self.state = self.DONE
        self.outcome = outcome
        self.data_lines = []
