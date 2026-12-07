import json
import os
import socket
import ssl
import subprocess
import threading
import time
from ipaddress import ip_address
from pathlib import Path

import psutil

from ..coding_tools import Cancelled

def execute(name: str, path: Path | None, args: dict, stop: threading.Event) -> str:
	if name == "network_interfaces":
		stats: dict = psutil.net_if_stats()
		adapters: dict = {}
		for key, addresses in psutil.net_if_addrs().items():
			info = stats.get(key)
			adapters[key] = {"addresses": [item.address for item in addresses if item.family in (socket.AF_INET, socket.AF_INET6)], "up": info.isup if info else None, "mtu": info.mtu if info else None, "speed_mbps": info.speed if info else None}
		return json.dumps(adapters, ensure_ascii=False)

	if name == "network_traffic":
		key: str = args["interface"]
		seconds: int = args.get("seconds", 3)
		before = psutil.net_io_counters(pernic=True).get(key)
		if not before or seconds < 1:
			raise ValueError("Choose an existing adapter and a positive duration.")
		start: float = time.perf_counter()
		if stop.wait(seconds):
			raise Cancelled("Stopped.")
		after = psutil.net_io_counters(pernic=True).get(key)
		if not after:
			raise ValueError("Adapter disconnected.")
		elapsed: float = time.perf_counter() - start
		values: dict = {}
		for field in before._fields:
			values[field] = getattr(after, field) - getattr(before, field)
		values["upload_bytes_per_second"] = round(values["bytes_sent"] / elapsed)
		values["download_bytes_per_second"] = round(values["bytes_recv"] / elapsed)
		return json.dumps(values)

	port: int = args.get("port", 443)
	if not 1 <= port <= 65535:
		raise ValueError("Expected port 1 to 65535.")
	if name == "network_connections":
		rows: list = []
		for item in psutil.net_connections(kind="inet"):
			if "pid" in args and item.pid != args["pid"]:
				continue
			if args.get("listening") and item.status != psutil.CONN_LISTEN:
				continue
			if "port" in args and port not in [address.port for address in (item.laddr, item.raddr) if address]:
				continue
			rows.append({"pid": item.pid, "protocol": "TCP" if item.type == socket.SOCK_STREAM else "UDP", "local": item.laddr, "remote": item.raddr, "state": item.status})
		return json.dumps(rows)

	host: str = args["host"].strip()
	if not host or any(char in host for char in "/\\@ \n\r\t"):
		raise ValueError("Supply a single hostname or IP address.")
	addresses: list = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
	if name == "dns_lookup":
		return json.dumps(sorted({entry[4][0] for entry in addresses}))
	if stop.is_set():
		raise Cancelled("Stopped.")
	if name == "ping_host":
		address: str = str(ip_address(addresses[0][4][0]))
		if os.name == "nt":
			command: list = [str(Path(os.environ["SystemRoot"], "System32/ping.exe")), "-n", "1", "-w", "3000", address]
		else:
			command = ["/bin/ping", "-n", "-c", "1", "-W", "3", address]
		result = subprocess.run(command, stdin=subprocess.DEVNULL, capture_output=True, timeout=6, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
		return f"Exit {result.returncode}\n" + (result.stdout + result.stderr).decode("oem" if os.name == "nt" else "utf-8", "replace").strip()

	for index, (family, kind, protocol, _, endpoint) in enumerate(addresses):
		if stop.is_set():
			raise Cancelled("Stopped.")
		with socket.socket(family, kind, protocol) as connection:
			connection.settimeout(5)
			start = time.perf_counter()
			try:
				connection.connect(endpoint)
			except OSError:
				if index + 1 == len(addresses):
					raise
				continue

			if name == "tcp_latency":
				return json.dumps({"endpoint": endpoint, "connect_ms": round((time.perf_counter() - start) * 1000, 3)})
			with ssl.create_default_context().wrap_socket(connection, server_hostname=host) as secured:
				cert: dict = secured.getpeercert()
				return json.dumps({"verified": True, "protocol": secured.version(), "issuer": cert["issuer"], "subject": cert["subject"], "from": cert["notBefore"], "until": cert["notAfter"]})
	raise ValueError("No addresses found.")
