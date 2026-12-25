# Aether Term

BBS terminal client for amateur radio, with HMAC-SHA256 authentication, rig control, macros and
built-in support for the open-source [Aether HF](https://github.com/KK4ODA/aether-hf) modem.

Aether Term is a PyQt6 desktop application for connecting to amateur radio BBS systems over
**Aether HF**, **VARA HF**, **VARA FM**, AGWPE packet TNCs (Soundmodem, Direwolf), and KISS TNCs
such as the one built into a Kenwood TH-D74/D75, over Bluetooth, USB or TCP.

> **Formerly VARA Term.** The application was renamed when Aether HF support was added. Your
> settings, saved station passwords and Hamlib download are carried over automatically the
> first time Aether Term starts (see [Upgrading from VARA Term](#upgrading-from-vara-term)).

## Screenshots

![Aether Term connected to the board N0CALL-10: the board's banner, then the automatic HMAC login and the board's notices](docs/screenshots/term-login.png)

*Connected and logged in. Aether Term answered the board's challenge itself, so the password
never went over the air.*

![The same session: L lists the messages for N1TEST, and R 1 reads the first one](docs/screenshots/term-session.png)

*`L` lists your messages and `R 1` reads the first. The buttons under the command line send
the common commands.*

Made in [local test mode](#local-test-no-radio) against a real
[Aether BBS](https://github.com/KK4ODA/aether-bbs) on the same PC, with placeholder callsigns:
nothing was transmitted. `python tools/screens.py` makes these pictures again, with Aether BBS
checked out beside this repository.

## Features

- Connect to BBS stations over Aether HF, VARA HF, VARA FM, AGWPE packet, or a KISS TNC
- **KISS TNC mode**: connect straight to a radio's built-in TNC (TH-D74/D75 over Bluetooth or
  USB, Bluetooth LE radios such as the VR-N76) or Direwolf, with no Soundmodem in between.
  Aether Term runs AX.25 itself, digipeaters included. Bluetooth LE is not yet tested with a radio.
- **Aether HF integration**: live modem status in the status bar, a pre-connect check that
  explains in plain words why the modem would refuse a call (host port off, no rules chosen,
  keying or sound card fault), modem identity check, link speed and session bandwidth
- Automatic HMAC-SHA256 authentication — passwords never go over RF
- Encrypted Winlink registration (WLREG) for checking email via BBS
- File transfer with the Aether BBS: `FG` downloads and checks a file, `FP` uploads one
- PTT for VARA HF (and Aether HF set to host-program keying) through OmniRig, Hamlib
  rigctld or FLrig; Connect stops if the chosen method can't reach the radio
- Mode switching with modem auto-launch (VARA FM, VARA HF, Aether HF, Soundmodem)
- Connection profiles (per-profile operator, tactical address, mode and bandwidth) and
  target history
- Configurable macro buttons with BBS command reference
- Real-time S/N graph, session logging, dark theme terminal
- Internet connectivity status from the BBS
- **Local test mode** — test a BBS on the same PC with no radio or modem (below)

## Quick Start

1. Install dependencies: `pip install -r requirements.txt`
2. Run: `python src/main.py` (or double-click `start_aether_term.bat`)
3. Configure your callsign in **Settings → Terminal Setup**
4. Pick the modem in the toolbar (Aether HF, VARA HF, VARA FM, Soundmodem or KISS TNC)
5. Enter the target BBS callsign and click **Connect**

A one-line installer for Windows (clones the repository, installs dependencies, creates a
desktop shortcut) is on the [project page](https://kk4oda.github.io/aether-term/).

The full user manual is in [`docs/MANUAL.md`](docs/MANUAL.md).

## KISS TNC (radio's built-in TNC)

Choose **KISS TNC** in the toolbar and set **Settings → Modem Configuration → KISS TNC**:

- **Kenwood TH-D74 / TH-D75**: pair the radio in Windows Bluetooth settings (or plug in USB),
  pick the *Standard Serial over Bluetooth link* COM port, and set the radio's TNC to KISS mode.
- **Bluetooth LE** radios and TNCs (VR-N76, VR-N7600, Mobilinkd): press **Scan** and pick the
  radio. New and not yet tested with a radio.
- **Direwolf**: TCP, port 8001.

See section 5.7 of the [manual](docs/MANUAL.md#57-kiss-tnc).

## Local test (no radio)

Test your Aether BBS from Aether Term on the same PC, with no radio or modem. The BBS reaches
VARA FM through VARA's TCP host interface; in local test mode Aether Term plays that modem,
listening on `127.0.0.1` only (command port `8500`, data port `8501` by default — not
8300/8301, which the real VARA uses). Nothing is transmitted. The session itself runs through
the same code as on the air (`;TRANSPORT?`, HMAC login and the rest), so what you see in local
test is what a station on the air gets.

1. In **Aether Term**, choose **Local test** in the toolbar (or **Settings → Terminal Setup →
   Modem → Local test (no radio)**). The status bar shows *waiting for the BBS on 8500/8501*
   and the title bar says *LOCAL TEST — not on the air*.
2. In **Aether BBS**, open **Settings → Instances** and add an instance: Name *Local test*,
   Transport *VARA FM*, Cmd port `8500`, Data port `8501`, Auto Start off (the BBS reaches VARA
   on `127.0.0.1`; its form has no Host field).
   Save, then start or enable it. The BBS tries to reach the modem 5 times over about 15
   seconds and then gives up; if Aether Term wasn't ready, start the instance again from the
   BBS dashboard. Aether Term's status bar then shows *&lt;BBS call&gt; attached on 8500/8501*.
3. Press **Connect**. Aether Term calls the BBS that attached, whatever the target box says.

**Settings → Modem Configuration → Local test** sets the two ports and the callsign you
connect as (empty: your own) — for example your sysop call, or a stranger's such as `N0CALL`
to see what an unknown station gets.

## Using Aether HF

[Aether HF](https://github.com/KK4ODA/aether-hf) is an open-source HF data modem with a publicly
documented air interface. It speaks VARA HF's published TCP host interface, so Aether Term drives
it through the same command and data ports it uses for VARA, and additionally reads Aether HF's
own control API for status.

**On the air, Aether HF talks only to other Aether HF stations** — the compatibility is in the
software, not the signal. The BBS you call must be running Aether HF too, on the same bandwidth
(2300 Hz or 500 Hz) and the same link-protocol version.

### Setting it up

1. Install Aether HF from its [Releases](https://github.com/KK4ODA/aether-hf/releases) page
   (Windows installs per-user to `%LOCALAPPDATA%\Aether HF\`).
2. In **Aether HF**:
   - Setup step 1: choose the rules your station runs under (nothing is transmitted until you do).
   - Setup step 2: how the radio is keyed. The usual choice is to let **Aether HF own the radio**
     (CAT, serial, CM108, `rigctld` or FLRig), which keeps its regulatory check on every
     transmission.
   - Setup step 5: turn on **Host programs** (port 8300). It is off by default. Aether HF serves
     one host program at a time, so Aether Term takes the port from Winlink Express or VarAC
     while it is connected (it asks first).
3. In **Aether Term**, select **Aether HF** in the toolbar, or in
   **Settings → Terminal Setup → Modem**. Under **Settings → Modem Configuration → Aether HF Modem**:

   | Setting | Default | Notes |
   |---|---|---|
   | Host | `127.0.0.1` | Where Aether HF runs |
   | Command Port | `8300` | Data port is always command + 1. Must match Aether HF's host port (Aether Term checks) |
   | Control API Port | `8515` | Read-only status; no token needed on loopback |
   | Bandwidth | `2300` | `BW2300` / `BW500` — both stations must match |
   | Keying is "host program" | off | Turn on only if Aether HF Setup step 2 is *host program*; Aether Term then keys the radio with the PTT method below (OmniRig, Hamlib or FLrig). Aether Term checks that this matches Aether HF |
   | Start Aether HF with Aether Term | off | Launches `aether-hf.exe`, unless Aether HF is already running. On exit its window is asked to close, never forced, so a session ends with its last frames and Morse ID |

   **Test Aether HF** in that panel asks the modem for its status and lists anything that needs
   attention.

### What you see

- **Status bar** — `Aether <version> · <bandwidth> · <state> · <rung>`, green when ready, red when
  something blocks transmitting. Click it for the full status.
- **On Connect** — the modem's status is checked first. If the host port is off or on another
  port, no rules are chosen, the modem cannot key the radio, or nothing would key it (Aether HF
  set to *host program* keying without the box ticked here), Aether Term says so and does not
  send the call. If another program holds Aether HF's host port, it asks before taking it.
- **Setting up the call** — if Aether HF refuses the callsign or the bandwidth (it changes
  bandwidth only between sessions), the call is not sent.
- **After connecting** — the modem's `VERSION` is checked (a VARA modem left on port 8300 is
  caught), and `CONNECTED`/`BITRATE` fill in the session bandwidth and link speed.
- **A call that ends with no session** — Aether Term asks the modem why and explains it,
  including Aether HF's own sentence when the other station runs another link-protocol version.
- **Disconnect** — Aether HF sends what is queued (a minute at most) and its Morse ID before
  `DISCONNECTED`. Press Disconnect again to abort.
- **Aether HF menu** — modem status, open the station panel in a browser, the host-program
  setup guide, and the download page.

Details of the protocol mapping are in [`docs/AETHER_HF.md`](docs/AETHER_HF.md).

## Upgrading from VARA Term

- **Settings and passwords**: on first start, `%APPDATA%\VARA Term\` is copied to
  `%APPDATA%\Aether Term\` (settings, encrypted station passwords, downloaded Hamlib). The old
  folder is left untouched, so going back to VARA Term still works.
- **Logs** are now written to `%USERPROFILE%\Aether Term\logs\aether-term.log`.
- **Installer**: the Aether Term installer upgrades an existing VARA Term installation in place.
- **Git installs**: GitHub redirects the old repository URL, so auto-update keeps working. To
  point an existing clone at the new name:
  `git remote set-url origin https://github.com/KK4ODA/aether-term.git`

## Updates

At startup Aether Term checks for a newer version in the background. If it finds one, it asks
whether to update:

- **Installer builds** download the new `Aether_Term_Setup_X.Y.Z.exe` from the latest
  [GitHub release](https://github.com/KK4ODA/aether-term/releases), check it against the SHA-256
  digest GitHub publishes, then close and run it. The new version starts when setup finishes.
  Settings and saved passwords are kept.
- **Portable builds** open the release's download page.
- **Git installs** (the one-line installer, or a clone) pull the latest `main` and restart.

**Skip This Version** stops the startup prompt for that release. The status bar still shows
**UPDATE vX.Y.Z**, and **Help → Check for Updates** still offers it. Aether Term never prompts
during a session. Turn the startup check off under **Settings → Terminal Setup**.

## Building and testing

See [`docs/BUILD_GUIDE.md`](docs/BUILD_GUIDE.md) for the Windows installer and portable build.

```bash
pip install -r requirements-dev.txt
python -m pytest
```

The tests run the real main window offscreen against a fake Aether HF daemon
(`tests/fake_aetherd.py`). They use a temporary settings folder and never touch your own settings,
keyring or radio. CI runs them on Windows and Ubuntu.

<!-- tota-support:start -->
## Support

Aether Term is free and stays free. It is written by KK4ODA, who also runs
[Tiles on the Air](https://tilesontheair.com), a free program for portable
operators, and both are kept going by the people who use them. If Aether Term is
useful to you, a contribution through the
[Tiles on the Air giving page](https://tilesontheair.com/Giving) helps keep this tool and Tiles
running. Nothing is ever locked behind it, and a bug report or an on-air
report helps just as much.
<!-- tota-support:end -->

## License

Copyright (C) 2026 KK4ODA. Released under the GNU General Public License v3.0, see [LICENSE](LICENSE). The GPL is required because Aether Term is built on PyQt6, which is licensed under GPL v3.

Aether HF is a separate program (MIT OR Apache-2.0). Aether Term talks to it only over its
documented TCP interfaces and does not include any of its code. VARA is a product of EA5HVK;
Aether Term is not affiliated with it.

## Contributors

- **KK4ODA** (Facundo) — Author
- **Claude** (Anthropic) — Co-developer
