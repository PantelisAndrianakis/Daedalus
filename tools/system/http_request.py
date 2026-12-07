import threading
from pathlib import Path
from time import monotonic
from urllib.parse import SplitResult, urlsplit

from urllib3 import PoolManager, Timeout
from urllib3.exceptions import HTTPError

from ..coding_tools import Cancelled
from ._sensitive import redact

NAME: str = "http_request"
DESCRIPTION: str = "Send one HTTP or HTTPS request including to local services. Return status and up to 8 KB of untrusted text. No redirects, credentials or retries."
PARAMETERS: dict = {
	"url": ("string", "Absolute URL without credentials"),
	"method": ("string?", "GET, HEAD, POST, PUT, PATCH or DELETE, default GET"),
	"body": ("string?", "UTF-8 request body up to 64 KB"),
	"content_type": ("string?", "application/json or text/plain, default application/json"),
}

def run(path: Path | None, args: dict, stop: threading.Event, snapshots: dict[Path, bytes]) -> str:
	url: str = args["url"]
	parts: SplitResult = urlsplit(url)
	if parts.scheme not in ("http", "https") or not parts.hostname or parts.username is not None or "\\" in parts.netloc or len(url) > 4096:
		raise ValueError("Use an HTTP or HTTPS URL without credentials.")

	method: str = args.get("method", "GET").upper()
	body: bytes = args.get("body", "").encode("utf-8")
	kind: str = args.get("content_type", "application/json")
	if method not in ("GET", "HEAD", "POST", "PUT", "PATCH", "DELETE") or kind not in ("application/json", "text/plain"):
		raise ValueError("Unsupported method or content type.")
	if len(body) > 65536 or (body and method in ("GET", "HEAD")):
		raise ValueError("Use up to 64 KB of body data with POST, PUT, PATCH or DELETE.")

	try:
		with PoolManager() as pool:
			with pool.request(method, url, body=body or None, headers={"Content-Type": kind, "Accept-Encoding": "identity"}, timeout=Timeout(connect=4, read=5), redirect=False, retries=False, preload_content=False, decode_content=False) as response:
				status: str = f"HTTP {response.status}"
				mime: str = response.headers.get("Content-Type", "").split(";")[0].strip().lower()
				if method == "HEAD" or not (mime.startswith("text/") or mime == "application/json" or mime.endswith("+json")):
					return status

				data: bytearray = bytearray()
				deadline: float = monotonic() + 10
				while len(data) < 8193:
					if stop.is_set():
						raise Cancelled("Stopped.")
					if monotonic() >= deadline:
						raise TimeoutError("HTTP response timed out.")

					chunk: bytes = response.read1(8193 - len(data))
					if not chunk:
						break
					data.extend(chunk)
				return status + "\n" + redact(data[:8192].decode("utf-8", errors="replace")) + ("\n[truncated]" if len(data) > 8192 else "")
	except HTTPError:
		raise ValueError("HTTP request failed. Check the address, TLS certificate and server availability.") from None
