# GrokGameHelper

GrokGameHelper is a Windows 11 companion app that lets Grok Bot coach you in Steam games. Grok Bot can view the screen, receive help requests, and show tips and highlights in a transparent, click-through overlay, so your mouse clicks still reach the game.

## Features

- **Coach Only by default.** The app always starts in Coach Only mode. Grok Bot can see the screen and show tips, but it cannot use your mouse or keyboard.
- **Click-through overlay.** Tips, circles, boxes, arrows, and labels appear on top of the game and clear automatically.
- **Optional Control Mode for single-player games.** Turn on **Allow Mouse & Keyboard** to let Grok Bot click and type. A glowing blue border appears around the screen with the note **Grok in control — Press F12 to Stop**.
- **Emergency stop.** Press **F12** or the red **STOP** button to stop immediately and return to Coach Only.
- **System tray icon.** The helper keeps running in the notification area when you close or minimize its window.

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
  - **Ask for Help (Ctrl+Shift+G)**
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
| `Ctrl+Shift+G` | Ask for Help |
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

## Help request webhook payload

**Ask for Help** (the button, `Ctrl+Shift+G`, or the tray menu) takes a screenshot, shrinks it to at most 1280 pixels wide, saves it as a JPEG (quality 80), and sends it to `webhook_url` as JSON:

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
- `Ctrl+Shift+G` and the tray menu take the screenshot and read the active window title before the helper window comes to the front, so the helper window does not cover the game.
- If no webhook is set, or sending fails, the picture is saved in `data/captures/` as a `.jpg` file.

`GET /screenshot` still returns PNG by default. Add `format=jpeg` and/or `max_width=1280` for a smaller, faster image. The helper now resizes and encodes the screenshot in one step.

Never commit `data/settings.json`, your tokens, or your screenshots. These files are excluded by `.gitignore`. Do not forward port `8770` to the public internet.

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
