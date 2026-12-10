"""Requests that send themselves at set times, each in a new chat of its project. Kept in projects/schedules.json and run by the window, so only while Daedalus is open."""
import json
import re
import threading
from datetime import datetime, timedelta
from pathlib import Path

from core.config import CONV_DIR, writeJson

PATH: Path = Path(CONV_DIR, "schedules.json")
LOCK: threading.Lock = threading.Lock()
LIMIT: int = 20
DAYS: tuple[str, ...] = ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday")
FORMATS: str = "every 30 minutes, every 2 hours, every 3 days, daily 09:00, monday 09:00, once 2026-12-24 18:30, in 20 minutes"

def nextRun(when: str, now: datetime) -> datetime:
	"""The first time after now that a schedule written as one of FORMATS runs."""
	text: str = " ".join(when.lower().split())
	match: re.Match | None = re.fullmatch(r"(every|in) (\d{1,4}) (minute|hour|day)s?", text)
	if match:
		delta: timedelta = timedelta(**{match[3] + "s": int(match[2])})
		if delta > timedelta(days=366) or delta < timedelta(minutes=5 if match[1] == "every" else 1):
			raise ValueError("The shortest repeat is every 5 minutes and the longest wait is 366 days.")
		return now + delta
	match = re.fullmatch("(daily|" + "|".join(DAYS) + r") (\d{1,2}):(\d\d)", text)
	if match and int(match[2]) < 24 and int(match[3]) < 60:
		run: datetime = now.replace(hour=int(match[2]), minute=int(match[3]), second=0, microsecond=0)
		while run <= now or (match[1] != "daily" and DAYS[run.weekday()] != match[1]):
			run += timedelta(days=1)
		return run
	match = re.fullmatch(r"once (\d{4}-\d\d-\d\d \d{1,2}:\d\d)", text)
	if match:
		try:
			run = datetime.strptime(match[1], "%Y-%m-%d %H:%M")
		except ValueError:
			raise ValueError("That date does not exist.") from None
		if run <= now:
			raise ValueError("That time has already passed.")
		return run
	raise ValueError("Write when as one of: " + FORMATS)

def load() -> list[dict]:
	"""The saved schedules. A missing or damaged file, or a damaged entry, counts as none."""
	try:
		with open(PATH, "r", encoding="utf-8") as source:
			items: list = json.load(source)["items"]
		return [item for item in items if type(item["id"]) is int and isinstance(item["project"], str) and isinstance(item["prompt"], str) and isinstance(item["when"], str) and datetime.fromisoformat(item["next"]) and isinstance(item["paused"], bool)]
	except (OSError, ValueError, KeyError, TypeError):
		return []

def save(items: list[dict]) -> None:
	PATH.parent.mkdir(parents=True, exist_ok=True)
	writeJson(PATH, {"items": items})

def add(project: str, prompt: str, when: str) -> dict:
	prompt = prompt.strip()
	if not 1 <= len(prompt) <= 2000:
		raise ValueError("Give the request to send, up to 2000 characters.")
	run: datetime = nextRun(when, datetime.now())
	when = " ".join(when.lower().split())
	if when.startswith("in "):
		# A wait is stored as the moment it ends, so it survives a restart.
		when = "once " + run.strftime("%Y-%m-%d %H:%M")
	with LOCK:
		items: list[dict] = load()
		if len(items) >= LIMIT:
			raise ValueError(f"There are already {LIMIT} scheduled tasks. Remove one first.")
		item: dict = {"id": max([0] + [saved["id"] for saved in items]) + 1, "project": project, "prompt": prompt, "when": when, "next": run.isoformat(timespec="seconds"), "paused": False}
		save(items + [item])
	return item

def change(number: int | None, action: str) -> dict:
	"""Remove, pause or resume the schedule with that number. A resumed repeat counts from now."""
	with LOCK:
		items: list[dict] = load()
		item: dict | None = next((saved for saved in items if saved["id"] == number), None)
		if item is None:
			raise ValueError("No scheduled task has that number.")
		if action == "remove":
			items.remove(item)
		else:
			item["paused"] = action == "pause"
			if action == "resume" and not item["when"].startswith("once "):
				item["next"] = nextRun(item["when"], datetime.now()).isoformat(timespec="seconds")
		save(items)
	return item

def takeDue(now: datetime) -> dict | None:
	"""The schedule that has waited longest past its time, moved on to its next run (or removed, when it runs once) before it is returned, so a crash mid-run cannot repeat it forever."""
	with LOCK:
		items: list[dict] = load()
		due: list[dict] = [item for item in items if not item["paused"] and datetime.fromisoformat(item["next"]) <= now]
		if not due:
			return None
		item: dict = min(due, key=lambda saved: saved["next"])
		if item["when"].startswith("once "):
			items.remove(item)
		else:
			# Counted from now: runs missed while Daedalus was closed are made up once, not one by one.
			item["next"] = nextRun(item["when"], now).isoformat(timespec="seconds")
		save(items)
	return item

def describe(item: dict) -> str:
	return f"{item['id']}. {item['when']}, " + ("paused" if item["paused"] else "next " + item["next"].replace("T", " ")[:16]) + f", project {item['project']}: " + " ".join(item["prompt"].split())[:120]

def manage(project: str, action: str, prompt: str, when: str, number: int | None) -> str:
	"""What the schedule_task tool does, as the text the model reads back."""
	if action == "add":
		return "Scheduled. It runs in a new chat while Daedalus is open.\n" + describe(add(project, prompt, when))
	if action in ("remove", "pause", "resume"):
		return {"remove": "Removed", "pause": "Paused", "resume": "Resumed"}[action] + ": " + describe(change(number, action))
	if action != "list":
		raise ValueError("Unknown action. Use add, list, remove, pause or resume.")
	return "\n".join(describe(item) for item in load()) or "No scheduled tasks."

if __name__ == "__main__":
	import tempfile

	PATH = Path(tempfile.mkdtemp(), "schedules.json")
	noon: datetime = datetime(2026, 12, 10, 12, 0)  # a Thursday
	assert nextRun("every 2 hours", noon) == datetime(2026, 12, 10, 14, 0) and nextRun("in 20 minutes", noon) == datetime(2026, 12, 10, 12, 20)
	assert nextRun("daily 09:00", noon) == datetime(2026, 12, 11, 9, 0) and nextRun("Daily  13:30", noon) == datetime(2026, 12, 10, 13, 30)
	assert nextRun("thursday 12:00", noon) == datetime(2026, 12, 17, 12, 0) and nextRun("monday 8:05", noon) == datetime(2026, 12, 14, 8, 5)
	assert nextRun("once 2026-12-24 18:30", noon) == datetime(2026, 12, 24, 18, 30)
	for bad in ("every 2 minutes", "daily 25:00", "once 2020-01-01 10:00", "once 2026-02-30 10:00", "tomorrow", "every 999 days", ""):
		try:
			nextRun(bad, noon)
		except ValueError:
			continue
		raise AssertionError(bad)
	assert manage("A", "list", "", "", None) == "No scheduled tasks."
	first: dict = add("A", "Check the build", "every 5 minutes")
	once: dict = add("B", "Say hello", "in 1 minutes")
	assert first["id"] == 1 and once["id"] == 2 and once["when"].startswith("once ") and takeDue(datetime.now()) is None
	later: datetime = datetime.now() + timedelta(days=2)
	# The one that has waited longest goes first.
	assert takeDue(later)["id"] == 2 and takeDue(later)["id"] == 1 and takeDue(later) is None
	# The repeat moved on from the time it ran; the single run is gone.
	assert [item["id"] for item in load()] == [1] and datetime.fromisoformat(load()[0]["next"]) > later
	change(1, "pause")
	assert takeDue(later + timedelta(days=9)) is None and "paused" in manage("A", "list", "", "", None)
	assert "Resumed" in manage("A", "resume", "", "", 1) and "Removed" in manage("A", "remove", "", "", 1) and load() == []
	PATH.write_text("{broken", encoding="utf-8")
	assert load() == []
	print("schedules ok")
