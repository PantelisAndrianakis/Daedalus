# Daedalus chat tools

Restart Daedalus after adding or changing a tool. Use the same interpreter as the launcher to install optional dependencies with `python -m pip install -r tools/requirements.txt`. Install Git and a JDK separately for repository inspection and Java compilation. No provider executable belongs in this directory.

## Tool folders

- [Game development](game/README.md) covers builds, playtesting, video recording, asset creation and performance checks.
- `files`, `search`, `git` and `svn` handle files, source navigation and repository inspection.
- [Coding and recovery](coding/README.md) covers builds, tests, bulk edits and snapshots. Local edit history lives in `~/.daedalus/history`.
- `memory` indexes projects, searches code locally, compares files with previous reads and estimates context usage. Indexes and file baselines live in `~/.daedalus/index`. `remember` saves a fact for the project and `search_memory` searches long-term memory (facts, wiki pages and every earlier chat) by words and by meaning; both require approval and searching can send matching text to the selected provider.
- `agents` runs read-only investigations in parallel. Collect results with `wait_agent` before the reply ends. `tasks` manages commands and task lists, `kanban` keeps the same tasks as a board with the columns todo, doing, blocked, review and done, owners and comments, `run_remote` runs a command over SSH, in a Docker container or in WSL, on a terminal set up in Settings, `schedule_task` sends a request later or on a repeat in a new chat while Daedalus is open, and `execute_code` runs a reviewed Python script that calls tools itself, so a long chain costs one model turn. `goals` manages Goal Mode.
- `browser` uses a separate Playwright browser per chat. Run `python -m playwright install chromium` once. `web` handles web searches and page requests. `system` inspects processes, ports, logs and HTTP responses.
- `desktop` controls Windows. [Blender](blender/README.md) uses normal chat permissions. Blender scripts require review even in Autonomous mode.
- `media` reads images, PDFs and video, makes images and videos, joins videos, extracts frames and speaks text or saves it as a WAV file. `mcp` connects to external tool servers. `discovery` finds tools by name or description. `skills` lists, loads, saves and deletes procedures kept in `~/.daedalus/skills`; saving or deleting one requires approval.

## Git and Subversion

Choose a project folder inside a working copy. Daedalus checks the nearest `.git` or `.svn` marker at the start of each request and loads the matching status, diff and log tools. If both markers share a folder, specify which repository to use.

Install the Subversion command line client on PATH for SVN projects. Use `svn_init` with `svnadmin` to create a local repository, then `svn_checkout` into a separate new directory. Remote repositories use your existing noninteractive authentication. Keep credentials out of URLs and chat.

Use `tool_search` with `svn` to list all 22 tools. Merges preview by default. Commits publish the named targets and keep locks. Restore changes local file contents only. Revert, restore and conflict resolution save a local file snapshot. Snapshots do not restore SVN properties, scheduling or conflict metadata.

## Try in chat

- "Map C:\Work\Example and show the callers of saveProject. Read only the matching method."
- "Check the Git diff in C:\Work\Example and list any risky changes."
- "Track these tasks for C:\Work\Example, fix the parser and add tests. Mark the parser complete when its tests pass."
- "Run the tests in the background in C:\Work\Example. Give me the task ID."
- "Use a subagent to investigate why C:\Work\Example\parser.py rejects empty input."
- "Search the web for the official documentation and check the relevant page."

## Scope and limits

Daedalus advertises the basic tools and a catalog. The model uses `tool_search` to load every matching schema. A repeated page keeps one full copy in the active tool history. File reads still check disk for edits. Local chat uses the compaction threshold in Settings. The syntax index caches up to 128 source files in memory. It rebuilds entries when the source changes.

Python and Java lookups match syntax. References can include unrelated methods with the same name. For compiler warnings and errors, request `diagnostics` with `compile` on one standalone file. For projects that need dependencies, use the project's build command. Regex search skips generated dependency directories and links. A patch applies ordered exact replacements to one previously read file.

Project tasks persist in `~/.daedalus/tasks.sqlite3` by absolute project directory. Background jobs belong to one chat, keep all their output and end on app exit. Detached processes can outlive the parent. A subagent uses the selected model with a separate read-only investigation context.

Image analysis uses a running local llama.cpp vision model with a compatible projector, including when a cloud model requests it. PDF reading extracts embedded text. Web searches send the query to external search services. See [MCP setup](MCP.md) for trusted local servers.

## Permissions

Only install trusted Python files. Tool code runs with your account permissions. Ask first shows each action before dispatch unless you separately grant Full control for desktop actions. Tools that only list, read or search local files run without a review, and a cloud provider receives what they return. `run_sandboxed` runs a shell command that can change files only in the working folder and the chat's temporary folder; reading other files and the network stay open. **Settings > Generation > Sandbox every shell command** forces `run_command` and `run_background` into the same sandbox. Windows uses a Low integrity process and labels the working folder Low integrity once (undo with `icacls FOLDER /setintegritylevel Medium`); Linux needs `bwrap`; macOS has no sandbox. Creating and editing files inside the project's working folder also runs without a review; `.git` and `.svn` internals, deletion, moves and anything outside that folder still ask. A review can be answered **Always in this chat**, which allows that tool for that chat until the permission mode changes or Daedalus restarts. Shell commands and the tools reviewed under Autonomous do not offer it. Autonomous skips all tool reviews when Desktop Full control is active. Otherwise the dedicated delete and MCP tools still require review. Shell commands, provider-native tools and repository-configured Git filters can perform their own actions. Use approval mode when reviewing unfamiliar projects.

For a plugin, follow `files/list_directory.py`. Save each tool in `tools/<category>/<name>.py`. Each category needs an `__init__.py` file. Discovery scans one category level and accepts existing top-level plugins. The filename must match the literal `NAME`. Define literal `DESCRIPTION` and `PARAMETERS` and a `run(path, args, stop, snapshots)` function returning text. Use a leading underscore for shared modules. Check Settings > System for registration errors.

## Windows desktop testing

Select `Desktop: Off` in the composer. Choose `One window` and a target to keep the chat's normal approval rules. Choose `Full control` to allow actions across external windows without individual prompts. Confirm the grant before sending a task. Only enable this for trusted tasks. Full control can type, change files through other apps, send messages or submit forms. It does not grant administrator privileges.

Click the Desktop button again or press Ctrl+Alt+F12 to revoke access. Full control persists across chats, providers and restarts. One-window access ends when you change chats, change providers or exit. The stop shortcut cannot reverse input already sent. The grant controls these nine tools. Shell commands and provider-native automation are separate capabilities.

Use `list_windows` to get IDs and `inspect_window` to inspect accessible controls. In Full control, pass the window ID to target an application. Use `click`, `type_text`, `press_key` and `scroll` on the interactive desktop. Keep the target unobstructed. Use `wait_for` and `verify_ui` to check what changed. Some applications expose few accessible controls. A separate Daedalus process is required to test Daedalus itself.

Desktop and browser screenshots appear in the reply. Click a preview to open the original PNG. Daedalus embeds the image in the project conversation file and excludes it from later model requests. Coordinates start at the top left of that image. The optional question uses local vision. The selected provider can receive window titles, visible text, paths and analysis. Saved screenshots remain until you remove them.

## Goal Mode

Click **Goal: Off** beside the chat permissions before sending a request. Include an observable condition, for example "Run the tests in C:\Work\Example, fix the failing tests and stop when the suite passes." Goal Mode stays enabled until you turn it off. Saved goals wait for you to resume or replace them. Goals have no fixed turn count or overall time limit.

Use **Pause goal** and **Resume goal** between actions. A running operation can finish while paused. Stop prevents further steps. Operations already submitted, including separate background jobs, can outlive the request. Use `stop_task` for a background job.

Goal Mode uses Daedalus tools for local and cloud providers so approval checks and verification run in the same place. Ask first, Autonomous and Desktop Control retain their separate permissions. Declining a request ends the run. An explicit retry repeats the original arguments through the same permission checks. Consider whether a failed operation already made changes before approving a retry.

The model uses `set_goal` to define observable criteria, `check_goal` to check evidence, `checkpoint` to save progress, `wait` to poll, `retry` for failed actions and `finish_goal` to report completion or a blocker. Completion requires an excerpt matching a successful tool check after the latest change. Review that evidence against the stated goal. Three consecutive failed actions or three plain replies without a tool call stop the loop.

Older tool rounds are condensed into short excerpts. The current request, criteria and checkpoint stay available. The full saved chat remains on disk. After a stop or restart, open the chat and choose **Goal: Saved > Resume saved goal** to use the saved objective and checkpoint with the permissions shown in the composer. Recovery does not replay earlier commands. Starting a different goal replaces the saved checkpoint in that chat.
