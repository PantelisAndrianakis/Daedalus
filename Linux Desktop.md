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

Click the speaker to start or stop voice chat. Daedalus starts transcribing after 350 ms of silence and waits for 800 ms of silence before submitting. If speech resumes, it discards the early transcript. Spoken replies can start after a complete sentence. With headphones, right-click the speaker and choose **Interrupt by speaking**. Speakers can feed replies back into the microphone, so the default waits for playback to finish.

For window awareness, run a local vision model, enable Desktop and start voice chat. Click **Screen off** and confirm. **Screen on** samples the active approved window about once a second during a voice turn. The local model receives the latest image for the first request of a voice question. The image stays out of saved messages and trajectories. Replies can describe private information. Turn off sharing before showing sensitive content. Click **Screen on** again or press Escape to stop. Wayland requires Full control and Spectacle.

Right-click **Desktop** for setup diagnostics, the floating command bar and optional global Ctrl+Shift+Space activation on Windows, WSL with Windows Python or native X11. The shortcut also works inside Daedalus. Use strict pointer checks by default. Controller mode retries positioning once for drift of up to four pixels. The pointer must reach the target before input.

Say “show numbers” followed by “click 2” within 30 seconds. Windows and X11 with Tk display temporary badges. Wayland and X11 without Tk return a numbered list. Each selection expires after use. If the layout changes, request fresh numbers. Use “press the 2 button” for a button literally named 2.

Try “scroll down a bit” followed by “a little more”, “zoom in” followed by “again” or “point to Save” followed by “click that”. Follow-ups expire in 15 seconds and require the same window. Say “next tab”, “previous tab”, “find on page”, “bold the selection” or “open downloads”. In automatic mode, prefix a folder with Linux or Windows to choose its desktop.

## Saved workflows

Type `/workflow save find = find on page then type {{input}}`. Say “run workflow find with train tickets”. Check the preview before running. Input is literal text in typing or search steps. Up to 12 local commands can run with the same desktop permissions as individual commands. A typed workflow in Full control needs an initial launch or switch to establish the target. Use `/workflow list` and `/workflow delete find` to manage templates. Templates are plain text in `~/.daedalus/workflows.json`. Keep secrets out of templates and chat messages.
