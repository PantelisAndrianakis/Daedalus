import ast
import os
import threading
import time
from collections.abc import Iterable
from functools import lru_cache
from pathlib import Path
from typing import NamedTuple

from .coding_tools import Cancelled

class Entry(NamedTuple):
	kind: str
	name: str
	start: int
	end: int
	owner: str = ""
	declaration: int = 0

JAVA_DECLARATIONS: dict[str, str] = {
	"class_declaration": "class",
	"interface_declaration": "interface",
	"enum_declaration": "enum",
	"record_declaration": "record",
	"annotation_type_declaration": "annotation",
	"method_declaration": "method",
	"constructor_declaration": "constructor",
	"compact_constructor_declaration": "constructor",
	"enum_constant": "constant",
}

@lru_cache(maxsize=128)
def _index(path: Path, source: str) -> list[Entry]:
	entries: list[Entry] = []
	if path.suffix.lower() == ".py":
		try:
			tree: ast.Module = ast.parse(source, filename=str(path))
			compile(tree, str(path), "exec", dont_inherit=True)
		except SyntaxError as error:
			line: int = error.lineno or 1
			return [Entry("error", f"column {error.offset or 1}: {error.msg}", line, line)]

		def visit(node: ast.AST, owner: str, called: bool = False) -> None:
			if len(entries) >= 12000:
				raise ValueError("File exceeds 12000 indexed symbols.")
			if isinstance(node, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
				kind: str = "class" if isinstance(node, ast.ClassDef) else "function"
				start: int = node.decorator_list[0].lineno if node.decorator_list else node.lineno
				entries.append(Entry(kind, node.name, start, node.end_lineno or node.lineno, owner, node.lineno))
				owner = f"{owner}.{node.name}" if owner else node.name
			elif isinstance(node, (ast.Name, ast.Attribute)):
				name: str = node.id if isinstance(node, ast.Name) else node.attr
				if isinstance(node.ctx, ast.Load):
					entries.append(Entry("call" if called else "use", name, node.lineno, node.lineno, owner))
				elif isinstance(node.ctx, ast.Store) and isinstance(node, ast.Name):
					entries.append(Entry("variable", name, node.lineno, node.end_lineno or node.lineno, owner, node.lineno))

			for child in ast.iter_child_nodes(node):
				visit(child, owner, isinstance(node, ast.Call) and child is node.func)

		visit(tree, "")
		return entries

	try:
		import tree_sitter_java
		from tree_sitter import Language, Node, Parser
	except ImportError as error:
		raise ValueError("Java analysis needs tree-sitter and tree-sitter-java.") from error

	root: Node = Parser(Language(tree_sitter_java.language())).parse(source.encode("utf-8")).root_node
	stack: list[tuple[Node, str]] = [(root, "")]
	while stack:
		if len(entries) >= 12000:
			raise ValueError("File exceeds 12000 indexed symbols.")

		node, owner = stack.pop()
		start: int = node.start_point.row + 1
		end: int = node.end_point.row + 1
		if node.is_error or node.is_missing:
			message: str = f"missing {node.type}" if node.is_missing else f"unexpected {node.text[:80].decode('utf-8', 'replace')!r}"
			entries.append(Entry("error", f"byte column {node.start_point.column + 1}: {message}", start, end))

		kind: str | None = JAVA_DECLARATIONS.get(node.type)
		if node.type == "variable_declarator":
			kind = "field" if node.parent.type == "field_declaration" else "variable"

		label: Node | None = node.child_by_field_name("name")
		if kind and label:
			name: str = label.text.decode("utf-8")
			entries.append(Entry(kind, name, start, end, owner))
			owner = f"{owner}.{name}" if owner else name
		elif node.type in ("identifier", "type_identifier"):
			parent: Node = node.parent
			called: bool = (parent.type == "method_invocation" and parent.child_by_field_name("name") == node) or (parent.type == "object_creation_expression" and parent.child_by_field_name("type") == node)
			entries.append(Entry("call" if called else "use", node.text.decode("utf-8"), start, end, owner))

		for child in reversed(node.children):
			if kind and child == label:
				continue
			if child.is_named or child.is_missing:
				stack.append((child, owner))

	return entries

def inspectSource(tool: str, path: Path, args: dict, stop: threading.Event) -> str:
	symbol: str = args.get("symbol", "").strip()
	if "symbol" in args and not symbol:
		raise ValueError("Supply a nonempty symbol.")
	if args.get("line", 1) < 1:
		raise ValueError("Supply a positive line number.")

	directory: bool = path.is_dir()
	if directory and tool in ("file_outline", "read_symbol"):
		raise ValueError("Expected a source file.")
	if not directory and (not path.is_file() or path.suffix.lower() not in (".py", ".java")):
		raise ValueError("Expected a Python or Java file or a directory.")

	lines: list[str] = []
	if tool in ("find_references", "find_callers"):
		lines.append("Syntactic matches only. Receiver types and aliases are unresolved.")

	headerCount: int = len(lines)
	deadline: float = time.monotonic() + 15
	scanned: int = 0
	skipped: int = 0
	walk: Iterable[tuple[str | Path, list[str], list[str]]] = os.walk(path, onerror=raiseWalkError) if directory else [(path.parent, [], [path.name])]
	for folder, dirs, files in walk:
		if stop.is_set():
			raise Cancelled("Stopped.")
		if time.monotonic() > deadline:
			return "\n".join(lines) + "\n[Partial results: time limit reached.]"

		dirs[:] = sorted(entry for entry in dirs if entry not in (".git", ".venv", "node_modules", "__pycache__", "build", "target", ".gradle") and Path(folder, entry).resolve() == Path(folder, entry))
		for filename in sorted(files):
			if stop.is_set():
				raise Cancelled("Stopped.")
			if time.monotonic() > deadline or scanned >= 2000 or len(lines) >= 100:
				return "\n".join(lines) + "\n[Partial results: scan or output limit reached.]"

			file: Path = Path(folder, filename)
			if file.suffix.lower() not in (".py", ".java"):
				continue

			display: Path = file.relative_to(path) if directory else file
			try:
				if file.resolve() != file or not file.is_file():
					skipped += 1
					continue

				info: os.stat_result = file.stat()
				if info.st_size > 1_000_000:
					raise ValueError("Source exceeds 1 MB.")

				source: str = file.read_text(encoding="utf-8-sig")
				entries: list[Entry] = _index(file, source)
			except (OSError, UnicodeError, RecursionError, ValueError) as error:
				if not directory:
					raise
				skipped += 1
				lines.append(f"{display}: skipped: {error}")
				continue

			scanned += 1
			names: list[str] = []
			matches: list[Entry] = []
			for entry in entries:
				if len(lines) >= 100:
					return "\n".join(lines) + "\n[Partial results: output limit reached.]"

				location: str = f"{display}:{entry.start}"
				if entry.kind == "error":
					lines.append(f"{location}: syntax error: {entry.name}")
					continue
				if tool == "diagnostics":
					continue
				if tool in ("find_references", "find_callers"):
					if entry.name == symbol and (entry.kind == "call" or (tool == "find_references" and entry.kind == "use")):
						lines.append(f"{location}: {entry.owner or '<module>'} ({entry.kind} {symbol})")
					continue
				if entry.kind in ("call", "use"):
					continue

				qualified: str = f"{entry.owner}.{entry.name}" if entry.owner else entry.name
				if tool == "project_map":
					if not entry.owner:
						names.append(entry.name)
					continue
				if tool == "file_outline" and entry.kind == "variable" and entry.owner:
					continue
				if symbol and qualified != symbol and not qualified.endswith("." + symbol):
					continue
				if tool == "read_symbol":
					if args.get("line", entry.start) in (entry.start, entry.declaration):
						matches.append(entry)
					continue

				lines.append(f"{location}-{entry.end}: {entry.kind} {qualified}")

			if tool == "project_map":
				lines.append(f"{display}: " + (", ".join(names)[:300] or "(no top-level declarations)"))
			elif tool == "read_symbol" and matches:
				if len(matches) > 1:
					return "Ambiguous symbol. Specify qualified name and start line: " + ", ".join(str(item.start) for item in matches[:30])

				match: Entry = matches[0]
				body: str = "".join(source.splitlines(keepends=True)[match.start - 1:match.end])
				return f"{display}:{match.start}-{match.end}\n" + body[:12000] + ("\n[Truncated. Continue with read_file.]" if len(body) > 12000 else "")

	if len(lines) == headerCount:
		lines.append(f"No syntax errors in {scanned} files." if tool == "diagnostics" else f"No matches in {scanned} files.")
	if skipped:
		lines.append(f"[Partial results: skipped {skipped} files.]")
	return "\n".join(lines)

def raiseWalkError(error: OSError) -> None:
	raise error
