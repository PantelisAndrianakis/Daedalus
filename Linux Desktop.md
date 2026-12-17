# Linux desktop and voice control

Run Daedalus inside the graphical session you want to control. In WSL, choose **Desktop** and approve **Automatic · Full control of Linux and Windows** once for the chat. Both helpers must be available. Click **Desktop** to revoke both together. Linux grants end when you change chats or exit.

Try “switch to Kate then type Hello then switch to Notepad then type World” with both editors open and empty. Each switch or launch sets the target for the following steps. An exact title takes priority over a partial match. An installed app name takes priority over a Linux substitute such as Kate for Notepad. If both desktops match, say “switch to Windows Notes” or “open Linux Firefox” to specify the desktop. A failed step stops the chain.

Choose **Linux apps only** or **Windows host apps only** to restrict access to one desktop. Both offer **One window** and **Full control**.

**One window** limits actions to the chosen window. **Full control** also permits launching apps and switching windows. Voice commands use the active window when speech starts. A chain that opens an app needs a newly focused window whose process matches the launch. A launcher wrapper or a reused window can prevent that match. In that case focus the app and repeat only the remaining command.

## Setup

The desktop helper uses `/usr/bin/python3` with Python 3.10 or later, dbus-python and PyGObject. Use the distribution's packages. On Ubuntu the common packages are `python3-dbus python3-gi python3-tk at-spi2-core libxtst6 xdotool imagemagick pulseaudio-utils libportaudio2 libasound2-plugins espeak-ng`. Use the normal Daedalus voice setup for the speech model and Python audio libraries.

- **KDE X11** uses XTest for shortcuts and pointer input, xdotool for activation and ImageMagick's `import` for window capture.
- **KDE Wayland** uses the KDE desktop portal (`xdg-desktop-portal-kde`) for keyboard permission. Approve the keyboard prompt and return focus to the target. Window activation uses `kdotool` when installed. Use named accessible controls for single clicks. Coordinate clicks and double clicks are unavailable. Scrolling sends page keys to the focused view. Active-window screenshots require Full control and Spectacle.
- **WSLg** uses X11 input for X11 apps outside a full Wayland desktop. Native Wayland apps need a working desktop portal for shortcuts. Keep the WSLg PulseAudio environment for voice input. Check the default microphone with `pactl info`.
- **Windows host apps** require WSL interoperability and a Windows `python.exe` on PATH with the Windows desktop packages from `tools/requirements.txt`. If Windows refuses activation, focus the approved window yourself before repeating the command.

Linux apps must expose controls through the AT-SPI accessibility bus. For Qt apps that omit controls, try starting the app with `QT_LINUX_ACCESSIBILITY_ALWAYS_ON=1`. Chromium browsers can require `--force-renderer-accessibility`. Browser commands depend on accessible address fields, tabs and document metadata. YouTube commands also require recognizable player controls with English labels. Consent and verification pages stop the media chain.

## Offline check

Open an empty text editor. From the project directory run `python3 -I -B tools/_desktop_link.py list $$`. Check that the editor appears in the window list.

Enable **Desktop**, choose **Linux apps only** in WSL and select **One window** with that editor. Click the speaker once, focus the empty editor field and say “type Hello then select all then type Offline”. Check that only “Offline” remains. Click the speaker again to stop listening and speaking.

Click **Desktop** to revoke control. Ctrl+Shift+F12 also revokes control in Daedalus on Linux and globally in X11 mode. For Windows host control the Windows emergency shortcut is Ctrl+Alt+F12.

## Voice and screen tools

Click the speaker to start or stop voice chat. Right-click the speaker to set recognition and reply languages independently for this session. The reply setting guides the model. Choose a compatible playback voice in Settings. Command translations vary by language. During longer phrases Daedalus transcribes partial speech locally. Hover over the speaker to see progress. Only the final transcript after 800 ms of silence can trigger actions. Spoken replies can start after a complete sentence. With headphones, right-click the speaker and choose **Interrupt by speaking**. Speakers can feed replies back into the microphone, so the default waits for playback to finish.

For window awareness, run a local vision model, enable Desktop and start voice chat. Click **Screen off** and confirm. **Screen on** samples the active approved window about once a second while you speak and during the reply. Each local model request in that turn uses the latest image from the same window. A request already in progress cannot receive another frame. Changing focus ends image updates for the turn. The image stays out of saved messages and trajectories. Replies can describe private information. Turn off sharing before showing sensitive content. Click **Screen on** again or press Escape to stop. Wayland requires Full control and Spectacle.

Right-click **Desktop** for setup diagnostics, the floating command bar and optional global Ctrl+Shift+Space activation on Windows, WSL with Windows Python or native X11. The shortcut also works inside Daedalus. Choose **Test microphone** to check for sustained sound without transcribing. Choose **Test window access** and focus the approved window within three seconds to test one local capture. These tests do not send data to a model. Use strict pointer checks by default. Controller mode retries positioning once for drift of up to four pixels. The pointer must reach the target before input.

Say “show numbers” followed by “click 2” within 30 seconds. Windows and X11 with Tk display temporary badges. Wayland and X11 without Tk return a numbered list. Each selection expires after use. If the layout changes, request fresh numbers. Use “press the 2 button” for a button literally named 2.

Try “scroll down a bit” followed by “a little more”, “zoom in” followed by “again” or “point to Save” followed by “click that”. Follow-ups expire in 15 seconds and require the same window. Say “next tab”, “previous tab”, “find on page”, “bold the selection” or “open downloads”. In automatic mode, prefix a folder with Linux or Windows to choose its desktop.

## Desktop commands and review

Try “switch apps then press Control Shift T”, “switch to the third tab”, “select previous word”, “press the left arrow key”, “scroll down 400” or “open my pictures folder”. Scroll distances round up to wheel steps of 200 units. Use “click” or “right click” at the cursor, “right click on Save” for a named target and “click number two” for a badge. “Hide numbers” clears the saved list.

Right-click **Desktop** to set takeover sensitivity or confirmation frequency for this grant. During monitored actions on Windows and X11, Escape or moving the pointer beyond the threshold stops control. Enable Desktop again to continue. Wayland does not expose global pointer movement or Escape to this watcher. Use the in-app stop controls there.

Review the click marker and window title before approving. With voice chat on, say “allow” for eligible prompts or “cancel” to decline. Sensitive prompts require a manual choice. Alt+A approves and Escape declines. Desktop review expires after 24 seconds. Keep the target window unchanged while reviewing.

“Copy screenshot” replaces the clipboard with the approved foreground window. Linux requires xclip on X11 or wl-copy on Wayland. “Record five seconds” uses FFmpeg to save a silent WebM in the target computer's Videos/Daedalus folder. Choose 1 to 15 seconds and keep focus on that window.

## Saved workflows

Type `/workflow save find = find on page then type {{input}}`. Say “run workflow find with train tickets”. Check the preview before running. Inputs are literal values in typing, search or named control steps. Up to 12 local commands can run with the same desktop permissions as individual commands. A typed workflow in Full control needs an initial launch or switch to establish the target. Use `/workflow list` and `/workflow delete find` to manage templates. Templates are plain text in `~/.daedalus/workflows.json`. Keep secrets out of templates and chat messages.

Type `/workflow save reports = wait for {{section}} then click {{section}} then expect {{heading}}`. Say “run workflow reports with section is Reports and heading is Overview”. A missing control stops the chain. Use “wait” for a short delay.

For an offline parser check, run this from the project directory with Python 3. On Windows use `python` in place of `python3`.

```sh
python3 -B -c "from tools import _desktop as d; import json; calls=d.localCommands('switch to the third tab then click number two then expect Overview', 'offline'); assert [c['name'] for c in calls]==['press_key','click','verify_ui']; assert json.loads(calls[0]['arguments'])['key']=='Ctrl+3'; assert json.loads(calls[1]['arguments'])['number']==2; print('PASS')"
```
