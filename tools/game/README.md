# Game development in chat

Ask Daedalus to inspect a project folder, build it, launch the game and verify an observable result. For iterative changes, enable Goal Mode. Desktop Control is separate and starts off. The model can discover each group by passing `game`, `assets`, `playtest` or `performance` to `tool_search`.

## Build and launch

- `detect_game_engine` checks root markers for Godot, Unity, Unreal, web and Python projects. Pygame detection checks common entry points and dependency files. Confirm the result against the project.
- `game_build` uses the existing project builder. Python runs a bytecode check. Godot defaults to a headless import. For packaging, Unity, Unreal or a custom build pass the project's build command. The command runs with your account permissions. Use a background task for builds that exceed the command timeout.
- `game_launch` starts a foreground executable or Python file from an absolute project directory. Optional `arguments` is a JSON string array. Without an executable, it looks for main.py, game.py or Godot on PATH. Use a built game directly because a launcher can detach a child. For a web game use the browser tools on its development server.
- `game_logs` reads a running game's console tail by task ID or a specified log file by absolute path. `game_stop` asks the game launched by that chat to close and checks for exit. Use force only when you accept losing unsaved progress.
- `scene_inspect` reads Godot text scenes, Unity text scenes and prefabs, glTF and JSON scene arrays. Export binary scenes to a supported format first.

## Playtest and revise

Set a testable condition, such as "Move right for half a second. Verify the player reaches the next tile using the game trace. Fix any failure and rerun the test." Ask for a Git checkpoint before editing tracked files. Match the launched process ID to the window before sending input. A changing frame alone cannot prove a specific game event. Stop the game after testing and verify the final build. Goal Mode accepts successful checks as evidence and rejects failed assertions. Commit only the files you intend to keep.

[Playtests and silent MP4 recording](../playtest/README.md) cover input, capture and frame comparison. [Performance and test traces](../performance/README.md) explain the required engine measurements.

## Create assets

`draw_image` writes a new PNG. Supply an absolute output path, width, height and a JSON string of ordered shapes. Use scale 1 for pixel art or 4 for smooth edges. The background defaults to transparent. Example shapes for a 32 by 32 play icon follow.

```json
[{"type":"rectangle","xy":[1,1,30,30],"radius":6,"fill":"#1875E0"},{"type":"polygon","xy":[12,8,12,24,24,16],"fill":"white"}]
```

`create_sound_effect` writes a new 48 kHz mono WAV. Choose click, impact, wind or whoosh. The same seed and duration reproduce the same noise effect. Neither asset tool overwrites existing files.

[Asset and level tools](../assets/README.md) cover sprites, textures, meshes, terrain and navigation.

## Check discovery

Run from the Daedalus directory.

```powershell
python -B -c "from tools import coding_tools as c; assert not c.ERRORS, c.ERRORS; print({k: c.findTools(k) for k in ('game','playtest','assets','performance')})"
```
