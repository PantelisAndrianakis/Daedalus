# Game playtests

Enable Desktop Control on Windows and select the game window. With Full control, pass the exact `window` ID from `list_windows`. The tools check the foreground window during holds and between actions. Stop the chat or press Ctrl+Alt+F12 to interrupt. The keyboard and gamepad tools release held input on interruption.

## Scenario format

Pass `steps` as a JSON string containing an array. This example shows the decoded array for `game_playtest`.

```json
[
  {"action":"key","key":"w","ms":500},
  {"action":"wait","ms":150},
  {"action":"assert_changed","threshold":1},
  {"action":"move","x":120,"y":90},
  {"action":"click","x":120,"y":90},
  {"action":"wait","ms":250},
  {"action":"assert_changed","threshold":0}
]
```

Each scenario accepts 1 to 100 sequential steps. Each hold or wait takes 1 to 10000 milliseconds, with 60000 milliseconds total. Coordinates start at the top left of the client area. A click uses the left mouse button. Use one ASCII letter, digit, arrow name, `space`, `enter`, `esc`, `shift` or `tab`. For one hold, call `hold_key` with `key` and `ms`. For steps without assertions, use `input_sequence`.

`game_playtest` requires at least one assertion. The first assertion compares the frame before the first action with the frame at the assertion. Later assertions compare against the previous assertion frame. The metric averages absolute red, green and blue channel differences over the whole image as a percentage of the maximum. The integer threshold ranges from 0 to 100 and defaults to 1. `assert_changed` requires a difference above the threshold. `assert_stable` accepts a difference at or below it. The first failed assertion stops the run with `FAIL`. A successful run returns `PASS` and measurements.

## Capture and controls

- `capture_frames` saves 2 to 30 PNGs in a fresh temporary chat folder. `count` defaults to 5 and `interval_ms` defaults to 250. The interval ranges from 50 to 2000 milliseconds after each sample.
- `detect_stuck` uses the same sampling settings and reports the largest difference from the first frame. A static menu can look stalled. An animated overlay can hide a stall.
- `compare_screenshots` accepts absolute local PNG paths in `path` and `other` without desktop access. Both images must have equal dimensions. Each image can contain up to 24 million pixels.
- `record_gameplay` requires FFmpeg with libx264 on PATH. It writes a unique silent MP4 under `recordings` in the Daedalus installation folder. Files survive chat cleanup. Choose positive integer `seconds` and 1 to 30 `fps`. Defaults are 5 seconds and 10 frames per second. Slow captures can extend wall-clock time. The recorder checks for 256 MiB of free space once per second of video. An interrupted recording can leave a partial file.
- `gamepad_input` requires Full control because a virtual Xbox controller broadcasts system-wide. Install the optional `vgamepad` package and its controller driver separately. Pass `button` and `ms` for one timed press. Supported buttons are A, B, X, Y, START, BACK and the four DPAD directions such as DPAD_UP.

Window capture rejects blank black frames and size changes. Some hardware-accelerated games do not expose usable window pixels. These tools never fall back to capturing the entire screen.

## Offline check

From the Daedalus folder, run this check without desktop access.

```powershell
python -c "from PIL import Image; from tools.playtest._frames import difference; a=Image.new('RGB',(2,2),'black'); b=Image.new('RGB',(2,2),'white'); assert difference(a,a)==0 and difference(a,b)==100"
```
