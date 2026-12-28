# GrokGameHelper

GrokGameHelper is a Windows 11 companion app that lets Grok Bot coach you in Steam games. Grok Bot can view the screen, receive help requests, and show tips and highlights in a transparent, click-through overlay, so your mouse clicks still reach the game.

## Features

- **Coach Only by default.** The app always starts in Coach Only mode. Grok Bot can see the screen and show tips, but it cannot use your mouse or keyboard.
- **Click-through overlay.** Tips, circles, boxes, arrows, and labels appear on top of the game and clear automatically.
- **Optional Control Mode for single-player games.** Turn on **Allow Mouse & Keyboard** to let Grok Bot click and type. A glowing blue border appears around the screen with the note **Grok in control — Press F12 to Stop**.
- **Emergency stop.** Press **F12** or the red **STOP** button to stop immediately and return to Coach Only.
- **System tray icon.** The helper keeps running in the notification area when you close or minimize its window.
- **Corner HUD.** The helper starts with the big window tucked in the tray and a small pill in a screen corner. Click the pill, or press `Ctrl+Shift+G`, to open a compact corner card where you can type a question and read the answer. The big window no longer pops up over the game.
- **Live Watch.** A background capture keeps a recent screenshot ready, so Grok Bot and Ask for Help can use a fresh picture with less delay.
- **Magic: The Gathering Arena.** The helper recognizes MTG Arena and can look up cards from a local copy of the MTG Arena wiki card lists.

## Prerequisites

- Windows 11
- [Python 3.12](https://www.python.org/downloads/) (recommended; Python 3.10 or newer is supported), including Tcl/Tk, which the standard installer includes. During installation, select **Add python.exe to PATH**.
- An internet connection during setup to install dependencies.
- [Tailscale](https://tailscale.com/download) (optional), if Grok Bot connects from another device.

## Run from source

1. Download or clone this repository.
2. Double-click `setup.bat` once. It creates a virtual environment in `.venv` and installs the dependencies.
3. Double-click `run.bat`.

## Build a Windows executable

1. Double-click `setup.bat` if you have not already.
2. Double-click `build_exe.bat`. It installs PyInstaller and builds the app.
3. Double-click `GrokGameHelper.exe` in the project folder. A copy is also in `dist\GrokGameHelper.exe`.

The executable opens without a console window. At the end of the build, you can choose to create a Desktop shortcut.

## Tray icon

When the helper is running, look at the bottom-right corner of the taskbar, next to the clock. The icon may be under the hidden icons arrow.

- Click the icon to show or hide the helper window.
- Closing or minimizing the window hides it there. The helper keeps running.
- Right-click the icon for:
  - **Open Grok Game Helper**
  - **Ask for Help (Ctrl+Shift+G)** opens the corner card
  - **Clear Tips (Ctrl+Shift+X)**
  - **STOP — Back to Coach Only (F12)**
  - **Quit**

To fully close the helper, choose **Quit**.

## Coach Only and Control Mode

**Coach Only** is the default mode and is the mode to use for multiplayer games.

**Allow Mouse & Keyboard** is off every time the helper starts. Turn it on only for single-player games. Some games treat automated input as cheating.

When Control Mode is on, the blue glow gets brighter while Grok Bot is clicking or typing. Clearing tips does not hide the glow. Turn on **Ask before acting** if you want to approve each set of actions before it runs.

If anything feels wrong, press **F12** or click the big red **STOP** button. The helper stops, hides the blue glow, and goes back to Coach Only.

### Keyboard shortcuts

| Shortcut | Action |
| --- | --- |
| `Ctrl+Shift+G` | Open the corner card so you can type a question |
| `Enter` | Send the question typed in the corner card |
| `Esc` | Collapse the corner card back to the small pill |
| `Ctrl+Shift+X` | Clear tips |
| `F12` | Stop and return to Coach Only |

## Settings and Tailscale

Open **Settings** in the helper to add your Grok Bot webhook address and copy the helper password. Leave the helper port as `8770` and **This PC address** as `127.0.0.1` unless Grok Bot connects over Tailscale.

Settings are saved to `data/settings.json`. When running from source, this folder is in the project directory. When running the executable, it is next to `GrokGameHelper.exe`. If the file does not exist, the helper creates it on first launch and generates a random helper password.

To connect over Tailscale:

1. Install Tailscale on the Windows PC and connect it to the same tailnet as the device that will reach the helper.
2. Run `tailscale ip -4` on the Windows PC to find its Tailscale IPv4 address.
3. Quit the helper from the tray menu.
4. Copy `data/settings.example.json` to `data/settings.json` (or edit your existing `data/settings.json`).

```json
{
  "webhook_url": "",
  "webhook_secret": "",
  "bridge_port": 8770,
  "bind_host": "YOUR_TAILSCALE_IP",
  "bridge_token": "CHANGE_ME_BRIDGE_TOKEN",
  "overlay_timeout_sec": 15,
  "ask_before_acting": false,
  "tray_hint_shown": false
}
```

5. Replace `YOUR_TAILSCALE_IP` with the PC's Tailscale IPv4 address. The helper must be started after Tailscale is connected, because it binds to that address.
6. Replace `CHANGE_ME_BRIDGE_TOKEN` with your own long, random token, or set `bridge_token` to an empty string (`""`) so the helper generates one. You can generate a token with:

   ```bat
   .venv\Scripts\python.exe -c "import secrets; print(secrets.token_urlsafe(24))"
   ```

7. Optionally set `webhook_url` and `webhook_secret` to your Grok Bot webhook. **Ask for Help** sends your question and a screenshot to this webhook. If no webhook is set, or sending fails, the helper saves the screenshot and question in `data/captures/`.
8. Start the helper again. If Windows Firewall asks, allow the connection only as needed.

Grok Bot can then reach `http://YOUR_TAILSCALE_IP:8770`. Every request to the helper must include the header `Authorization: Bearer <bridge_token>`. For example, `GET /status` returns the current mode.

| Setting | Description |
| --- | --- |
| `bind_host` | Address the helper listens on. Default: `127.0.0.1`. |
| `bridge_port` | Port for the helper. Default: `8770`. |
| `bridge_token` | Password that Grok Bot sends to the helper. |
| `webhook_url` | Grok Bot webhook that receives help requests. |
| `webhook_secret` | Optional bearer token sent to that webhook. |
| `overlay_timeout_sec` | How long tips stay on screen, from 1 to 120 seconds. |
| `ask_before_acting` | Require confirmation before Control Mode actions run. |
| `tray_hint_shown` | Whether the first-time tray notification has been shown. |
| `hud_corner` | Corner for the HUD: `top-right` (default), `top-left`, `bottom-right`, or `bottom-left`. |
| `live_watch` | Start with Live Watch on. Default: `false`. |
| `live_interval_ms` | How often Live Watch refreshes the cached screenshot, from 250 to 10000. Default: `1000`. |

## Help request webhook payload

**Ask for Help** (the button in the main window, or `Enter` in the corner card) takes a screenshot, shrinks it to at most 1280 pixels wide, saves it as a JPEG (quality 80), and sends it to `webhook_url` as JSON:

```json
{
  "source": "grok-game-helper",
  "question": "Where is the chest?",
  "screenshot_base64": "<base64 JPEG>",
  "screenshot_mime_type": "image/jpeg",
  "screenshot_jpeg_base64": "<same base64 JPEG>",
  "screenshot_png_base64": "<same base64 JPEG, legacy field name>",
  "status": { "mode": "coach", "active_window_title": "..." }
}
```

- Read the image from `screenshot_base64` and its type from `screenshot_mime_type` (`image/jpeg`).
- `screenshot_jpeg_base64` holds the same data.
- `screenshot_png_base64` is kept so older receivers that look for that name still find the screenshot. It now contains JPEG data, not PNG, so do not assume the bytes are a PNG. Check `screenshot_mime_type` or the image header.
- `Ctrl+Shift+G` and the tray **Ask for Help** item open the corner card. They do not bring the big helper window to the front. Sending the question captures the game, or uses a Live Watch frame less than 1 second old.
- When Magic: The Gathering Arena is active and the question names cards from the local list, the payload also includes `game_context` with those card summaries.
- If no webhook is set, or sending fails, the picture is saved in `data/captures/` as a `.jpg` file.

`GET /screenshot` still returns PNG by default. Add `format=jpeg` and/or `max_width=1280` for a smaller, faster image. The helper now resizes and encodes the screenshot in one step.

Never commit `data/settings.json`, your tokens, or your screenshots. These files are excluded by `.gitignore`. Do not forward port `8770` to the public internet.


## Corner HUD

The helper starts with its main window hidden in the tray, if the tray is available. A small semi-transparent pill stays in the corner (top-right by default). It shows a status dot, the active game badge when a supported game is in front, and the `Ctrl+Shift+G` hint. The pill does not take focus.

Status dots:

- **Idle** — waiting.
- **Live** — Live Watch is on.
- **Thinking…** — a question was sent and the reply has not arrived yet.
- **Reply** — an answer or tip is showing.

Click the pill, or press `Ctrl+Shift+G`, to expand a compact card about 340 pixels wide in the same corner. Type a question and press `Enter` to send it. Press `Esc` or **Collapse** to shrink it back to the pill. **Live Watch** turns the rolling screenshot on or off. The gear opens the full Settings window when you need it.

The card shows **Thinking…** as soon as you send a question. If the webhook response itself includes reply text (`reply`, `tip`, `message`, `answer`, or `overlay_text`), that text appears in the corner card right away. A later tip sent to `POST /overlay` also appears there.

The transparent tip overlay and the Control Mode border still draw on top of the game. They redraw only when something changes, so an idle game does not pay for repeated redraws.

## Live Watch and fast screenshots

Live Watch keeps one screen-capture session open and, about once a second, stores a JPEG of the screen (at most 1280 pixels wide, quality 78) in memory with its time and the active window title. If the picture has not changed, the previous JPEG is reused.

Ask for Help uses that cached picture when it is less than 1 second old. Otherwise it takes one fresh screenshot.

## Magic: The Gathering Arena

The helper treats the foreground window as Magic: The Gathering Arena when the process is `MTGA.exe`, or when the window title is `MTGA` or contains `Magic: The Gathering Arena`.

Card data comes from the card lists linked from [magicarena.fandom.com/wiki/Cards](https://magicarena.fandom.com/wiki/Cards), read through the wiki's MediaWiki API. The Cards page itself no longer shows one full list, because that list grew past the wiki's page-size limit. The local file `data/games/mtga_cards.json.gz` has **4364** card names taken from those list pages. **4271** of them are in the wiki category `Category:Cards`. The other 93 are mostly split-card halves and the back faces of transforming cards.

Each card stores its name, mana cost, mana value, type line, rules text, colors, set, rarity, wiki URL, and whether it is in `Category:Cards`.

This wiki catalog is older than the current Arena client. The newest cards added to `Category:Cards` are from around 2020, and some newer set pages linked from the Cards page do not exist. Cards released after that may be missing, including some well-known later printings.

Lookups are indexed in memory, including exact, prefix, and close-spelling matches. When MTG Arena is the active game and a help question names a card, the help request includes those card summaries in `game_context`.

Refresh the local database any time:

```bat
.venv\Scripts\python.exe scripts\sync_mtga_cards.py
```

The script waits between wiki requests so it does not hammer the server.

## Helper endpoints

Every endpoint requires `Authorization: Bearer <bridge_token>`.

| Endpoint | What it does |
| --- | --- |
| `GET /status` | Current mode, active window, detected game, Live Watch, and HUD state. |
| `GET /screenshot` | Screenshot. PNG by default. `format=jpeg` and `max_width=1280` make a smaller image. `prefer_cached=true` or `max_age_ms=1000` returns the cached Live Watch JPEG when it is fresh enough; otherwise it takes a new screenshot. |
| `GET /stream/latest` | Metadata for the latest cached frame: `age_ms`, size, active window, detected game, and whether Live Watch is on. |
| `GET /live/status` | Same metadata as `GET /stream/latest`. |
| `POST /live` | Turn Live Watch on or off. Body: `{"enabled": true}`. Optional `interval_ms`. If `enabled` is omitted, Live Watch toggles. |
| `GET /games/mtga/cards?q=<name>&limit=10` | Search the local MTG Arena card list. |
| `GET /games/detect` | Active window title and detected game. |
| `POST /overlay` | Show a tip or highlights. The tip is also copied into the corner card. |
| `POST /actions` | Run Control Mode actions. This does not block other helper requests. |
| `POST /stop` | Stop and return to Coach Only. |

## Contributing

Contributions are welcome. Open an issue to report a bug or suggest a feature, or submit a pull request.

1. Run `setup.bat`.
2. Install the test dependencies:

   ```bat
   .venv\Scripts\python.exe -m pip install -r requirements-dev.txt
   ```

3. Run the tests from the project folder:

   ```bat
   .venv\Scripts\python.exe -m pytest
   ```

The application code is in `src/grok_game_helper/`, and tests are in `tests/`. Keep changes focused, add or update tests where appropriate, and check your changes for personal information and secrets before opening a pull request.

## Support

If you find GrokGameHelper useful and want to support development, you can [Buy Me a Coffee](https://buymeacoffee.com/y6qukvf).

## License

This project is licensed under the MIT License. See [LICENSE](LICENSE).
