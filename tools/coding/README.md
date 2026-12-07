# Coding and recovery

Use absolute paths. Every edit that spans files asks for review of the changes before writing.
Approval of a build or test permits project code to run with your account and network access.

## Inspect a project

- `read_range` reads inclusive, one-based `start` and `end` lines. The limits are 500 lines and 30000 characters.
- `git_blame` reads Git HEAD for a tracked file, optionally between `start` and `end`.
- `dependency_graph` lists Python imports and base classes plus approximate Java imports and inheritance. It does not resolve runtime imports.
- `find_duplicates` matches repeated blocks of `lines` lines, ignoring outer whitespace on each line. The default is six. Both analysis tools accept a file glob in `pattern`.

## Build and test

`build_project` and `run_tests` detect Maven, Gradle, Ant, CMake, Cargo, Go, .NET, npm, Make and Python projects. Use `system` to select a runner when markers overlap. Python builds compile source. Test detection uses pytest configuration or unittest discovery. Use `system="pytest"` for unconfigured pytest suites. Install the runner in the environment first. CTest expects a configured build directory.

Each command uses the existing command runner's 120-second and 8 MiB limits. Failure summaries use the last 6000 bytes. For a complete saved log, pass `path` to `parse_errors`, or supply `text` alone. Set `warnings=true` to include warnings.

## Edit with review

`replace_in_files` takes a directory, a glob such as `*.py`, exact `old` text and replacement `new` text. `rename_symbol` uses Jedi for Python references at a one-based `line` and `column`. Supply the project directory in `root` if it differs from the source file's parent. Check the preview for name collisions and dynamic references. Module renames are unsupported.

Each edited text file is limited to 2 MB. Large previews over 100000 characters fail before writing. Writes replace individual files atomically. A stopped batch can leave earlier files changed. Use the reported snapshot ID to recover.

## Recover file contents

`create_snapshot` captures one file or a directory. Pass its ID as `snapshot` to `compare_snapshot` or `restore_snapshot`. Comparison includes additions. Manual restore writes the captured files and leaves later additions alone. Recreate missing parent directories first. Binary and large files show sizes and SHA-256 hashes in review.

Daedalus also captures file creation, edits, patches, moves, deletion and reviewed changes automatically. Shell commands, builds and tests run outside this history. `undo_last_edit` reverses the latest recorded edit only if its resulting bytes still match disk.

History retains 30 snapshots per chat under `~/.daedalus/history` in local SQLite databases. Snapshots can contain sensitive file contents in plaintext. Each capture covers at most 5000 files and 64 MiB. Recursive scans omit links, snapshot storage, `.git`, `.svn`, `.venv`, `node_modules` and `__pycache__`. File ownership, timestamps and access control lists are not backed up.
