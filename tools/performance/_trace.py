import csv
import json
import threading
from collections.abc import Iterator
from decimal import Decimal
from pathlib import Path

from ..coding_tools import Cancelled

def rows(path: Path, stop: threading.Event) -> Iterator[dict[str, str]]:
	if not path.is_file() or path.stat().st_size > 64 * 1024 * 1024:
		raise ValueError("Choose a regular CSV file up to 64 MiB.")

	with path.open(encoding="utf-8-sig", newline="") as stream:
		reader: csv.DictReader = csv.DictReader(stream, strict=True)
		fields: list[str] = reader.fieldnames or []
		if len(fields) != len(set(fields)):
			raise ValueError("Duplicate CSV columns.")

		count: int = 0
		for row in reader:
			if stop.is_set():
				raise Cancelled("Stopped.")

			count += 1
			if count > 500000 or None in row or None in row.values():
				raise ValueError(f"Too many records or invalid CSV width at record {count}.")
			yield row

		if not count:
			raise ValueError("No samples in trace.")

def number(value: str) -> Decimal:
	result: Decimal = Decimal(value)
	if not result.is_finite():
		raise ValueError("Expected a finite number.")
	return result

def checkTrace(path: Path, stop: threading.Event, physics: bool) -> str:
	checked: int = 0
	failed: int = 0
	failures: list[dict] = []
	for row in rows(path, stop):
		checked += 1
		case: str = row.get("case", "").strip()
		if not case or "actual" not in row or "expected" not in row:
			raise ValueError(f"Record {checked} requires case,actual,expected.")

		actual: str = row["actual"]
		expected: str = row["expected"]
		if physics:
			tolerance: Decimal = number(row.get("tolerance", ""))
			if tolerance < 0:
				raise ValueError("Tolerance cannot be negative.")
			passed: bool = abs(number(actual) - number(expected)) <= tolerance
		else:
			if actual not in ("true", "false") or expected not in ("true", "false"):
				raise ValueError("Use true or false for collision results.")
			passed = actual == expected

		if not passed:
			failed += 1
			if failed <= 10:
				failures.append({"record": checked, "case": case[:120], "actual": actual[:40], "expected": expected[:40]})
	return json.dumps({"checked": checked, "failed": failed, "failures": failures})
