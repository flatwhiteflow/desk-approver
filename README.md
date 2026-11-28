# Desk Approver

A four-inch ESP32 touchscreen that sits next to your Mac and:

- **approves your coding agents.** Permission requests from Claude Code and opencode show up as a card. Tap Allow or Deny.
- **shows what they're doing.** A sessions list, and per session: your prompt, the last steps and the latest reply.
- **shows your speaker notes** while you present Google Slides, with Back and Next buttons that move the slideshow.
- **mirrors your Dock.** A launcher tab with the same apps as your Dock, their real icons, running dots and badges. Tap to bring one to the front.
- **rests on a face** when nothing needs you: an analog clock, a month calendar, a daily picture, or Spotify's Now Playing with the real album art.

It was built in one evening with [Claude Code](https://claude.com/claude-code) on a cheap AliExpress board. The story, with photos, is on [fabiopetriccione.com](https://fabiopetriccione.com/desk-screen.html).

<!-- PHOTO: the board on a desk -->

## What it looks like

Renders of the screens (the device draws the same layouts at 480 × 480):

![Sessions list, a session's detail, and an approval request](docs/media/agents.png)

![The analog clock and calendar faces](docs/media/faces.png)

![Now playing, in the blurred and glass styles](docs/media/music.png)

The music backgrounds above are real output of deskd's renderer, fed a made-up cover. On the device, it's your track's artwork.

The picture face takes a 16:9 "card" and lays it out again for the square screen, without cropping:

![Three daily pictures re-laid for the square screen](docs/media/daily-picture.webp)

Sources for the renders are in [`docs/media/src`](docs/media/src) (open in a browser, or regenerate with headless Chrome).

## Hardware

**Guition ESP32-S3-4848S040** (often sold as "ESP32-4848S040" or "86 box 4 inch"):

| | |
|---|---|
| MCU | ESP32-S3, 240 MHz, 16 MB flash, 8 MB OPI PSRAM |
| Display | 4" 480 × 480 IPS, ST7701 over 16-bit parallel RGB |
| Touch | GT911 capacitive, I²C (SDA 19, SCL 45) |
| USB | USB-C through a CH340 serial bridge |

Pins are in [`firmware/src/board.h`](firmware/src/board.h). They match Arduino_GFX's `ESP32_4848S040_86BOX_GUITION` definition. Other board revisions may differ.

## How it works

```
Claude Code hooks ─┐
                   ├─► Unix socket ─► deskd (Python, on the Mac) ─► USB serial ─► screen (LVGL)
opencode plugin ───┘                    │
                            Spotify (AppleScript), daily picture (HTTP), time
```

- **`host/`**: `deskd`, a small Python daemon (a launchd user agent). It collects events from the hooks, routes permission requests to the screen, keeps a short timeline per session, sends the time, talks to the Spotify app, and renders pictures (blurred artwork, the daily picture) into 480 × 480 JPEGs for the board.
- **`host/hooks/cc_hook.py`**: the Claude Code hook. Standard library only.
- **`opencode/desk-approver.js`**: the opencode plugin (V2 API, with a V1 fallback).
- **`chrome/`**: a Chrome extension for Google Slides. It reads the current slide and its speaker notes from the open deck and moves the slideshow when you tap. It reaches deskd through Chrome native messaging (`host/hooks/slides_host.py`), not the network.
- **`firmware/`**: Arduino + LVGL 9 + Arduino_GFX, built with PlatformIO. The protocol is one JSON object per line at 460 800 baud. Pictures travel as acknowledged, checksummed 2.8 KB chunks and are decoded with the ESP32-S3's ROM JPEG decoder.

## Safety

The screen can approve shell commands, so the rules are strict:

- **Only a tap can approve.** deskd listens on `~/.desk-approver.sock` (mode 0600) and never on the network. Decisions only come from the serial line.
- **Fail open, fast.** If deskd isn't running, the board is unplugged, or nobody answers within ~50 s, the hook prints nothing and the agent shows its normal prompt.
- **New cards ignore taps for 400 ms,** so a tap meant for something else can't approve them.
- **Questions and plan approvals** (`AskUserQuestion`, `ExitPlanMode`) are never sent to the screen.

## Setup (macOS)

Requirements: Python 3.10+, [PlatformIO](https://platformio.org/install/cli), and Claude Code and/or opencode. Spotify is optional.

```bash
# 1. Logos for the screen, taken from the Claude / OpenCode apps on your Mac (stand-ins if not installed)
python3 -m pip install pillow
python3 firmware/tools/make_assets.py

# 2. Back up the factory firmware first (16 MB, takes ~12 min at 230400 baud)
esptool --chip esp32s3 --port /dev/cu.usbserial-XXXX -b 230400 read-flash 0 0x1000000 factory.bin

# 3. Flash
cd firmware && pio run -t upload && cd ..

# 4. The helper (launchd user agent, logs in ~/Library/Logs/deskd.log)
host/install/install.sh

# 5. Claude Code hooks (backs up ~/.claude/settings.json first; restart your sessions)
host/.venv/bin/python host/install/install_claude_hooks.py

# 6. opencode plugin (restart opencode)
opencode/install.sh

# 7. Google Slides presenter (optional): register the bridge, then load the extension
host/install/install_slides_bridge.sh
#    chrome://extensions → Developer mode → Load unpacked → the chrome/ folder (also works in Brave, Edge, Arc)
```

Re-run steps 4–7 if you move the folder: the installed paths are absolute.

Try it without an agent:

```bash
host/.venv/bin/python host/deskctl.py status
host/.venv/bin/python host/deskctl.py test-request --name Bash --detail '$ git push --force'
```

The first time deskd reads Spotify, macOS asks whether it may control Spotify. Click OK.

### Configuration

Set these when running `install.sh`, for example `DESK_DAILY_MANIFEST=… host/install/install.sh`. Only `DESK_DAILY_MANIFEST` is written into the launchd agent. The others are read from the environment deskd runs in.

| Variable | Default | |
|---|---|---|
| `DESK_DAILY_MANIFEST` | *(off)* | URL of a [daily-frame](https://github.com/flatwhiteflow/daily-frame)-style `manifest.json` for the picture face |
| `DESK_PORT` | first `/dev/cu.usbserial-*` | Serial port |
| `DESK_BAUD` | `460800` | Must match `Serial.begin` in `firmware/src/main.cpp` |
| `DESK_SOCK` | `~/.desk-approver.sock` | Socket the hooks use |
| `DESK_WINDOW` | `52` | Seconds a hook waits for a tap |
| `DESK_APPS_CONFIG` | `~/.config/desk-approver/apps.json` | App launcher: `{"source": "dock"}` (default) or a custom `{"apps": […]}` list |

The picture face expects 1672 × 941 "card" images (illustration on top, caption strip below). It lays them out again for the square screen without cropping. Any other image is shown whole, fitted on cream.

## Using it

- **Faces:** swipe left or right to switch between clock, calendar, picture and music. Your choice is remembered.
- **Sessions:** tap the face to open them. After a minute without a touch (and nothing waiting on you), the screen goes back to the face. Tap a session to read it. Pull down from the top (or tap the grey handle) to lock back to the face. Locked, only approval cards interrupt, and waiting sessions turn the corner dot amber.
- **Presenter:** start a slideshow in Google Slides and the screen switches to your notes, slide number and a timer (tap the timer to reset it). Back and Next move the slides. From the sessions list, swipe left twice (past the Dock) to reach it any time. When the slideshow ends, the screen goes back to your face.
- **Apps:** swipe left from the sessions list. By default it mirrors your Dock: Finder, your pinned apps in order, then other running apps, up to 24. Past nine, they spill onto pages: swipe up and down to flip, with dots on the right (running-only apps are dropped first). Pin or reorder in the Dock and the screen follows within seconds. Tap an icon to bring that app to the front (or open it). A dot means running, and a red badge mirrors the Dock. For a custom set, write `{"apps": ["com.anthropic.claudefordesktop", …]}` to `~/.config/desk-approver/apps.json`. Entries can also be `{"id": …, "icon": "/path/icon.icns"}`.
- **Music:** tap the buttons to play, pause, skip or go back. Drag the bars to seek or change the volume. Long-press to switch between the blurred and the glass style.
- At night (22:00–07:00) the face dims to 25 %.

## Development

```bash
cd host && python3 -m venv .venv && .venv/bin/pip install pyserial pillow numpy pytest pytest-asyncio
.venv/bin/pytest -q            # host tests
node ../opencode/test-plugin.mjs
```

Notes:
- **Flashing needs the serial port.** Stop deskd first with `launchctl bootout gui/$UID/com.desk-approver.deskd`, then run `install.sh` again afterwards.
- **The CH340 on this board is unreliable for esptool reads above 230 400 baud.** The deskd link at 460 800 works because every chunk is checksummed and acknowledged.
- **The firmware is pinned to pioarduino 55.03.313 (Arduino core 3.3).** Core 4.0 doesn't build with GFX Library 1.6.9 yet.
- **The Slides extension reads the editor's page structure** (filmstrip ids, the speaker-notes panel), which stays in sync while presenting. If Google changes it, `chrome/content.js` is the one place to fix.
- **The Slides bridge is copied to `~/Library/Application Support/desk-approver/`** because macOS stops browser-started programs from reading `~/Downloads`, `~/Documents` and `~/Desktop`.
- **`docs/`** has the design notes and plans written along the way.

## Credits

[LVGL](https://lvgl.io), [GFX Library for Arduino](https://github.com/moononournation/Arduino_GFX), [ArduinoJson](https://arduinojson.org), [pioarduino](https://github.com/pioarduino/platform-espressif32), the [Geist](https://github.com/vercel/geist-font) typefaces (OFL), and ChaN's TJpgDec in the ESP32-S3 ROM. The clock face is inspired by Braun's wall clocks. The calendar is inspired by iPhone StandBy. Neither uses their branding.

## License

MIT. See [LICENSE](LICENSE), including what it doesn't cover (fonts, the test illustration, and the logos generated on your machine).
