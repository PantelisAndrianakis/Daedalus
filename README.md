# Daedalus

Daedalus is a **coding agent harness** for Windows and Linux. Run GGUF models locally with llama.cpp, or use Claude, Codex and Gemini through their command-line tools. The agent inspects projects, edits files, runs tests and manages Git history. You approve each action or let it work on its own.

<p align="center"><img src="media/screenshot.png" alt="Daedalus chat with the Plugins sidebar entry, model picker and Goal and Desktop controls"></p>

## Start

Run `Start Daedalus.bat` on Windows or `bash "Start Daedalus.sh"` on Linux. The first start installs Python, the Python packages and the Chromium used for browser testing, which takes a few minutes. Later starts skip this until `tools/requirements.txt` changes. Choose **Install** in the sidebar to add Start menu and desktop shortcuts.

The local server targets NVIDIA GPUs. Git, Blender, ffmpeg and the provider command-line tools are only needed for their own features.

At launch Daedalus checks GitHub for a newer version and asks before it installs one. Replaced files are kept in the `backup` folder. Turn the check off under Settings, System.

## Choose a model

- **Local** - Enter a Hugging Face repository, choose **List files**, pick a GGUF model and an optional vision projector, then **Download**. Change it later under **Settings > Local model**, where **Add model** also accepts a direct GGUF link. A **LoRA adapter** in GGUF form can be set there too; it is applied on top of the model at the next Start. For a model with an MTP layer, **Draft with the model's MTP layer** under Performance is faster when VRAM is spare and slower on a full card, so it is off by default. Sampling, including a presence penalty, is under **Settings > Generation**.
- **Cloud** - Cancel the local download and open **Settings > Providers** to install, sign in and test a provider. Pick its model in the chat composer. **API service** on the same page takes an address and a key for DeepSeek or another service with an OpenAI-style API; **Test** lists the models the key may use.

With **Settings > Local model > Agent turns** on (the default), the local model plans, works and reviews each reply in turn. Turn it off for direct streaming.

## Work with a project

Choose **New project** to group chats, and drag chats between projects. **Search chats** in the sidebar narrows the list to chats whose title or messages hold what you type. The magnifier at the top right of a chat, or Ctrl+F, opens a box that searches the open chat: Enter goes to the next match, Shift+Enter to the previous one and Esc closes it. Give the agent an absolute path to work on files:

> Inspect C:\Work\Example, find the test command and explain what it runs before changing anything.

Or set a working folder on the project (right-click it, **Edit project**) so the agent starts there. An `AGENTS.md` file in that folder is read with every request: put build and test commands, conventions and things to avoid in it. It guides the agent but grants no permissions, and only its first 12,000 characters are used.

- **Ask first** (default) - you approve each tool request, except ones that only read files (listing, reading and searching) and edits inside the project's working folder, which are snapshotted so they can be undone. **Always in this chat** stops the question for that one tool in that chat until you change the mode or restart Daedalus; shell commands, deletions, plugins and MCP calls ask every time. The agent can run a command sandboxed, able to change files only in the working folder, and **Settings > Generation > Sandbox every shell command** makes that the rule.
- **Autonomous** - actions run without approval, including shell commands with your account permissions.
- **Goal Mode** - keeps working across turns until the task is verified, blocked or stopped.
- **Desktop Control** (Windows) - lets the agent use one window or the whole desktop. A brown edge shows while it does, and **Ctrl+Alt+F12** revokes access. With Full control and Autonomous both on, nothing asks for confirmation.

These choices persist across chats and restarts. Cloud providers receive the file contents and tool results they work with.

Messages sent while the agent works wait above the box. The agent reads them after its current tool step and changes course; a reply without tools gets them when it ends. Each waiting message has **Send now**, which stops the reply and sends just that one, **Edit**, which moves it back into the box to change, and **✕** to drop it.

Drop images, text PDFs, DOCX or UTF-8 files onto the chat to attach them. For large documents, give a path and ask for specific pages instead.

`extract_archive` unpacks zip, tar, tar.gz, tar.bz2, tar.xz, gz, bz2 and xz with Python alone, and 7z, rar, iso, cab, zst and more through 7-Zip or bsdtar (built into Windows; `libarchive-tools` on Linux). It never overwrites and refuses entries that point outside the folder.

More in the [tools guide](tools/README.md), the [coding and recovery guide](tools/coding/README.md), the [Blender guide](tools/blender/README.md) and [MCP setup](tools/MCP.md).

## Images, video and speech

`generate_image` and `generate_video` run [stable-diffusion.cpp](https://github.com/leejet/stable-diffusion.cpp) on an NVIDIA GPU. The first request offers to download it (about 1 GB) and the model chosen under **Settings > Local model**:

- **Image** - MOSS-Image uncensored (about 16 GB, the default with a 12 GB GPU) or FLUX.2 klein 4B (about 9 GB).
- **Video** - MiniMax H3 uncensored with sound (about 32 GB, the default with a 20 GB GPU and 40 GB of RAM) or Wan 2.2 TI2V 5B (about 11 GB). The MiniMax H3 Community License does not cover the European Union, the United Kingdom, South Korea or the United States.

An image can start from a pasted or saved picture. A video can be any length (made in 5 second parts joined into one file), start from an image, continue from the last frame of another video, get its picture made for a sound or music file, or redraw a video; the last two need MiniMax H3. Give a region (x,y,width,height) to correct only that box of an image or video, such as a hand or a face; the rest stays exactly as it was. `join_videos` puts videos end to end and `extract_frame` saves a frame as an image. The chat model is unloaded while media is made. Results are saved in `generated/`; select a video's first frame to play it. `convert_file` changes image, video and audio formats, the last two with ffmpeg. The microphone button installs faster-whisper and a 145 MB speech model on first use.

<p align="center"><img src="media/daedalus-workshop.jpg" alt="Daedalus waxing feathers at his workbench by candlelight, among gears and sketches, drawn by generate_image with MOSS-Image uncensored"></p>

*Drawn by `generate_image` with MOSS-Image uncensored, 1024x768 in about a minute on an RTX 3090 Ti.*

<p align="center"><a href="media/daedalus-flying.mp4"><img src="media/daedalus-flying.webp" alt="Daedalus flying on feathered wings over the Aegean islands at sunrise, a video made by generate_video with MiniMax H3 uncensored"></a></p>

*Filmed by `generate_video` with MiniMax H3 uncensored, 5 seconds at 864x480 with sound in about five minutes on an RTX 3090 Ti. Select it for the MP4 with sound.*

## Custom tools

When no tool fits a repeatable job, Daedalus can write one with `create_tool`. You review the code first. The tool is saved in `tools/custom`, loads at once and is kept across updates. Delete its file to remove it.

## Plugins

Open **Plugins** in the sidebar, or send:

```text
Install https://github.com/PantelisAndrianakis/BOFAD
```

Daedalus installs a pinned copy of a public GitHub repository with a Daedalus, Claude, Codex, Cursor or Kimi plugin manifest and never runs its installer. It reads skills, commands, agents, Bash hooks for eight lifecycle events and Daedalus tools. Hooks and tools are enabled on install; revoke them, update, roll back or uninstall in **Plugins**. Plugin processes are not sandboxed.

Use `/plugin search <words>` to find components and `/<plugin>:<component>` to run one. `/help` lists the commands and keys.

With the local model, **Context** beside the Goal button shows how full the model's context is for the open chat; click it for the token counts. Older messages are summarized on their own at the threshold in **Settings > Local model**, and `/compact` does it at once.

## Local data

Chats, attachments and long-term memory (`memory.db`) live in `projects/` (each chat's images sit in a folder named after it, ending in `.images`), settings in `settings.json`, indexes and edit snapshots in `~/.daedalus/` and logs, kept for seven days, in `logs/`. Keep personal data out of public copies.

Every model Daedalus can use is listed in `models/models.json`, keyed by its Hugging Face repository, and you can add your own of any kind. Chat models are added from Settings by typing a repository. The other kinds are added with the form at the bottom of Settings, Local model, or by hand as entries with a `type`:

```json
"someone/nomic-embed-text-v1.5-GGUF": {"type": "embedding", "name": "Nomic v1.5", "file": "nomic-embed-text-v1.5.Q8_0.gguf", "download_gb": 0.15},
"someone/whisper-large-ct2": {"type": "speech", "name": "my whisper", "revision": "<commit sha>", "download_gb": 1.6}
```

`embedding` needs `file` (one GGUF in the repository) and takes optional `pooling` (`mean`, `cls` or `last`) and `query_prefix`. `speech` needs a CTranslate2 Whisper repository and its `revision`. `image` and `video` need a repository with a `workflow.dgl`, as the built-in entries show. While the file has no entry of a kind, the built-in models of that kind are used.

Daedalus can read replies aloud: switch on Settings, System, Read aloud and pick a voice. It uses the voices installed in Windows (espeak on Linux), so nothing is downloaded; Escape, a new message or the microphone stops the reading. The model can also speak or save narration as a WAV file with `text_to_speech`.

Settings, Generation, Approvals lets the local model answer routine approvals in Ask first mode. It allows ordinary work inside the project and leaves deleting, installing, sending data, commits and anything unclear to you, with its reason shown in the approval dialog.

Your own hooks run a command when something happens in a chat: before or after a tool call, when you send a message, when a chat starts, before compaction and when a reply ends. Write them in `~/.daedalus/hooks/hooks.json` in the format Claude Code plugins use (Settings, Generation, Hooks opens the folder), then press Trust there. Commands run in Bash as you; one that exits with an error blocks the step. A file changed after you trusted it stops running until you trust it again.

For scripts, `python headless.py "request"` runs one request through the local model without the window: progress on stderr, the answer on stdout. It uses the model an open Daedalus window is running, or loads the one from Settings for that run. `--folder` sets the working folder, `--allow-changes` lets tools change files and run commands (without it only reading tools run and the exit code is 3 when one was refused), `--json` prints each step as a JSON line. The request can also come from standard input.

The permission button above the message box has three modes. Ask first asks before a tool changes anything, Autonomous does not ask, and Plan first switches every changing tool off: the model reads the project and answers with a plan. Switch back to Ask first or Autonomous to have it carried out.

Under each reply sits a small row of icons: Copy, Fork from here, and under the last one Regenerate. After a reply the local model, when it runs, writes what you would most likely ask next; it shows in grey in the empty input box, and Tab or the Right arrow takes it. Without a local model a fixed set of hints stands in. Replies are drawn from their Markdown as they are typed out: headings, numbered and nested lists, checkboxes, quotes, rules, bold, italics, strikethrough and links that open in your browser on a click. Code blocks in a reply are coloured by language and carry a Copy link. Replies can also hold tables and pictures: a Markdown table is drawn as a table (right-click copies it), and an image file on this computer written as `![name](path)` is shown in the chat.

When the model edits, creates, moves or deletes a file, the chat shows the change under the reply: one line per file with its added and removed line counts. Click that line to open the changed lines in green and red, and again to close them.

For a code review, right-click a project with a working folder and choose Review changes: uncommitted changes, the last commit or everything that differs from a branch. A new chat reports the problems it finds, with file and line, and changes nothing.

Coming back to a long chat, right-click it and choose Recap: the local model says what was asked, what was done and what is still open. The chat is not changed.

To try another direction without losing a chat, right-click it and choose Fork: a copy opens in the same project and the original stays as it is. Fork under a reply does the same, but the copy ends at that reply.

For fine-tuning, Daedalus can keep its runs as training data. Settings, Generation, Training data records every finished local reply as one line of `projects/trajectories/<year>-<month>.jsonl`: system prompt, request, each tool call with its result and the answer, in the chat-completions shape with the offered `tools`. Chats you already have export from the right-click menu, Export: pick JSON Lines for training data (plain request and reply turns) or Markdown for a document to read.

Each project with a working folder has a task board: right-click the project and choose Task board. Cards sit in the columns todo, doing, blocked, review and done; move them with the arrows or let the model run the board with the `kanban` tool while it works. The board and `task_list` show the same tasks.

The Telegram gateway lets you message Daedalus from your phone. Create a bot with @BotFather, paste its token in Settings, Gateway, send `/start` to the bot and enter the chat id it answers with. Requests from the allowed chats run on the PC and the reply comes back in Telegram; `/new` starts a new chat and `/stop` stops the running reply. A tool that needs approval asks in Telegram too: answer `yes`, `no` or `always`. Messages pass through Telegram's servers, and Daedalus must be open.

Remote terminals let the model run shell commands somewhere else with `run_remote`: another machine over SSH, a running Docker container or a WSL distribution. Add them in Settings, Server, Remote terminals as `ssh user@host:port`, `docker container` or `wsl Ubuntu`; each has a test link. Commands ask for approval like local ones. SSH signs in with a key only, never a password prompt.

Skills are procedures written once and followed in later chats, for jobs that come up again. Write them in Settings, Skills, or say "save how we did this as a skill" after a job that worked and review what the model wrote. Their names and descriptions go with every request and the model loads the one that fits. Each is a `SKILL.md` in `~/.daedalus/skills/<name>/`, the format plugin skills use, so a skill folder copied there works too.

Scheduled tasks send a request by themselves: once at a time, after a wait, or on a repeat such as `every 2 hours`, `daily 09:00` or `monday 09:00`. Add them in Settings, Schedule, or ask in a chat ("every morning at 9, summarise what changed in this repository") and the model schedules it with your approval. Each run opens a new chat in the task's project and follows that chat's usual approval rules. Tasks run while Daedalus is open; one missed while it was closed runs once at the next start. They are kept in `projects/schedules.json`.

Long-term memory is on by default. Settings, Memory holds the switch and shows each project's wiki and facts. Every chat is indexed in `projects/memory.db`. With each request Daedalus sends the project's saved facts and whatever earlier chats, learned facts and wiki pages match it, found by words and by meaning; with a cloud provider selected that text goes to the provider. After each reply the local model notes up to three lasting facts and, as they add up, writes a short wiki per project. Learned facts gain trust when they are found again and fade when they are not. Meaning search uses Qwen3-Embedding 0.6B (640 MB, downloaded once), run by a second llama.cpp server on the CPU in about 1 GB of RAM; without it recall works by words alone.

Memory also learns how you work. What it learns about you (how you want answers, your tools, your standing rules) goes out in every project. A correction you make becomes a rule of its project at once, and Regenerate lowers the trust of what the rejected reply was built on. A new fact replaces the learned ones it contradicts. When a step fails and another then works, the lesson is kept, and a later failure that looks the same gets that lesson handed back with the error. Each chat gets a short record of what was asked, done and left open, and a new chat in the project is told where the last one stood. All of this is written by the local model after a reply, so it needs the local model running; Settings, Memory shows and edits everything.

## Languages

The interface comes in twelve languages:

<p align="center">
<img src="media/lang/en.png" width="20" alt=""> English &nbsp; <img src="media/lang/cn.png" width="20" alt=""> 中文 &nbsp; <img src="media/lang/de.png" width="20" alt=""> Deutsch &nbsp; <img src="media/lang/el.png" width="20" alt=""> Ελληνικά &nbsp; <img src="media/lang/es.png" width="20" alt=""> Español &nbsp; <img src="media/lang/fr.png" width="20" alt=""> Français<br><img src="media/lang/it.png" width="20" alt=""> Italiano &nbsp; <img src="media/lang/jp.png" width="20" alt=""> 日本語 &nbsp; <img src="media/lang/kr.png" width="20" alt=""> 한국어 &nbsp; <img src="media/lang/nl.png" width="20" alt=""> Nederlands &nbsp; <img src="media/lang/pt.png" width="20" alt=""> Português &nbsp; <img src="media/lang/ru.png" width="20" alt=""> Русский
</p>

Pick one under Settings, Language; the interface changes at once, and a few texts such as menus follow at the next start. Each language is one text file in `media/lang` with its flag beside it, a line per piece of interface text, so a wording can be corrected or a language added by editing a file. Names of models, voices and repositories, what the model writes and the names of its tool steps stay as they are.
