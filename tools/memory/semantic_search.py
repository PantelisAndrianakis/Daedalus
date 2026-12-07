import threading
from pathlib import Path

NAME: str = "semantic_search"
DESCRIPTION: str = "Rank source passages by project-local latent semantic analysis and keyword similarity. No external embedding service."
PARAMETERS: dict = {
	"path": ("string", "Absolute project folder"),
	"query": ("string", "Question or code concept"),
	"limit": ("integer?", "1 to 15 results"),
}

def run(path: Path | None, args: dict, stop: threading.Event, snapshots: dict[Path, bytes]) -> str:
	import re
	from sklearn.feature_extraction.text import TfidfVectorizer
	from sklearn.decomposition import TruncatedSVD
	from sklearn.preprocessing import normalize
	from ._index import refresh
	from ..coding_tools import Cancelled

	query: str = args["query"].strip()
	limit: int = args.get("limit", 6)
	if not query or not 1 <= limit <= 15:
		raise ValueError("Provide a query and limit from 1 to 15.")

	def terms(text: str) -> str:
		return re.sub(r"([a-z0-9])([A-Z])", r"\1 \2", text.replace("_", " ")).lower()

	found, status = refresh(path, stop)
	labels: list[str] = []
	docs: list[str] = []
	for file, summary in found.items():
		if stop.is_set():
			raise Cancelled("Stopped.")
		item: Path = path / file
		if item.resolve() != item or not item.is_file() or item.stat().st_size > 1000000:
			continue
		lines: list[str] = item.read_text(encoding="utf-8-sig").splitlines()
		for start in range(0, len(lines), 35):
			block: str = " ".join(lines[start:start + 35])[:2400]
			labels.append(f"{file}:{start + 1} | " + " ".join(block.split())[:260])
			docs.append(terms(file + " " + summary[:150] + " " + block))
			if len(docs) == 6000:
				break
		if len(docs) == 6000:
			status += " Partial search at 6000 blocks."
			break
	if not docs:
		return status + "\nNo searchable text."

	vectorizer: TfidfVectorizer = TfidfVectorizer(stop_words="english", max_features=18000, sublinear_tf=True)
	matrix = vectorizer.fit_transform(docs)
	needle = vectorizer.transform([terms(query)])
	scores = (matrix @ needle.T).toarray().ravel()
	if min(matrix.shape) >= 5 and needle.nnz:
		model: TruncatedSVD = TruncatedSVD(n_components=min(48, min(matrix.shape) // 2), random_state=0)
		vectors = normalize(model.fit_transform(matrix))
		scores = 0.6 * scores + 0.4 * (vectors @ normalize(model.transform(needle)).T).ravel()

	results: list[str] = [status]
	for index in scores.argsort()[::-1][:limit]:
		if scores[index] > 0.001:
			results.append(labels[index])
	if len(results) == 1:
		results.append("No shared concepts found. Try a project term.")
	return "\n".join(results)
