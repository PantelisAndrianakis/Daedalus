import shlex
import sys
import threading
from pathlib import Path

from ..coding_tools import Cancelled, WINDOWS
from ..tasks import run_command
from ._errors import summarize

MARKERS: dict[str, str] = {
	"pom.xml": "maven",
	"build.gradle": "gradle",
	"build.gradle.kts": "gradle",
	"settings.gradle": "gradle",
	"settings.gradle.kts": "gradle",
	"build.xml": "ant",
	"CMakeLists.txt": "cmake",
	"Cargo.toml": "cargo",
	"go.mod": "go",
	"*.sln": "dotnet",
	"*.csproj": "dotnet",
	"package.json": "npm",
	"pytest.ini": "pytest",
	"conftest.py": "pytest",
	"pyproject.toml": "python",
	"setup.py": "python",
	"setup.cfg": "python",
	"Makefile": "make",
	"*.py": "python",
}

def execute(name: str, path: Path, args: dict, stop: threading.Event, snapshots: dict[Path, bytes]) -> str:
	if not path.is_dir():
		raise ValueError("Expected a project directory.")
	system: str = args.get("system", "").lower()
	if not system:
		for marker, kind in MARKERS.items():
			if any(file.is_file() for file in path.glob(marker)):
				system = kind
				break

	if system == "python":
		for config in ("pyproject.toml", "setup.cfg", "requirements.txt", "tox.ini"):
			file: Path = path / config
			if file.is_file() and file.stat().st_size < 1000000 and "pytest" in file.read_text(encoding="utf-8-sig", errors="replace"):
				system = "pytest"
				break

	maven: str = "./mvnw.cmd" if WINDOWS else "./mvnw"
	gradle: str = "./gradlew.bat" if WINDOWS else "./gradlew"
	if not (path / maven).is_file():
		maven = "mvn.cmd" if WINDOWS else "mvn"
	if not (path / gradle).is_file():
		gradle = "gradle.bat" if WINDOWS else "gradle"
	python: str = "& '" + sys.executable.replace("'", "''") + "'" if WINDOWS else shlex.quote(sys.executable)
	compilation: str = python + r" -m compileall -q -x '(^|[\\/])(\.venv|node_modules|\.git)([\\/]|$)' ."
	unittest: str = python + " -m unittest discover -v"
	if (path / "tests").is_dir() and not (path / "tests" / "__init__.py").exists():
		unittest += " -s tests"
	npm: str = "npm.cmd" if WINDOWS else "npm"
	commands: dict[str, tuple[str, str]] = {
		"maven": (maven + " package -DskipTests", maven + " test"),
		"gradle": (gradle + " assemble", gradle + " test"),
		"ant": ("ant", "ant test"),
		"cmake": ("cmake -S . -B build", "ctest --test-dir build --output-on-failure"),
		"npm": (npm + " run build", npm + " test"),
		"cargo": ("cargo build", "cargo test"),
		"go": ("go build ./...", "go test ./..."),
		"dotnet": ("dotnet build", "dotnet test"),
		"make": ("make", "make test"),
		"python": (compilation, unittest),
		"pytest": (compilation, python + " -m pytest -q"),
		"unittest": (compilation, unittest),
	}
	if system not in commands:
		raise ValueError("No supported project detected. Specify the system or use run_command.")
	steps: list[str] = [commands[system][1 if name == "run_tests" else 0]]
	if system == "cmake" and name == "build_project":
		steps.append("cmake --build build")
	detail: str = f"{path}\n\nThese commands run project code with your account and network access.\n\n" + "\n".join(steps)
	if stop.is_set() or not args["_approve"](name, detail):
		raise Cancelled("Command declined or stopped.")

	output: list[str] = []
	for step in steps:
		if stop.is_set():
			raise Cancelled("Stopped.")
		command: str = step + "; if ($null -ne $LASTEXITCODE) { exit $LASTEXITCODE }; exit 1" if WINDOWS else step
		result: str = run_command.run(path, {"command": command}, stop, snapshots)
		status, _, log = result.partition("\n")
		output.append(f"{system}: {step}\n{log}")
		if name == "run_tests" and ("Ran 0 tests in " in log or "No tests were found" in log):
			return "No tests discovered. Check the system and project root.\n" + log
		if not result.startswith("Exit 0\n"):
			output.append("Diagnostics from the output tail:\n" + summarize(result.splitlines(), stop))
			break
	return status + "\n" + "\n".join(output)
