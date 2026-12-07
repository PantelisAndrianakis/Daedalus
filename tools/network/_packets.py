import json
import os
import socket
import struct
import threading
import time
from collections import Counter
from collections.abc import Iterator
from ipaddress import ip_address
from pathlib import Path
from typing import BinaryIO

import psutil

from ..coding_tools import Cancelled

def records(stream: BinaryIO, stop: threading.Event) -> Iterator[tuple[int, bytes]]:
	size: int = os.fstat(stream.fileno()).st_size
	magic: bytes = stream.read(4)
	if magic in (b"\xd4\xc3\xb2\xa1", b"\x4d\x3c\xb2\xa1", b"\xa1\xb2\xc3\xd4", b"\xa1\xb2\x3c\x4d"):
		order: str = "<" if magic[0] in (212, 77) else ">"
		link: int = struct.unpack(order + "16xI", stream.read(20))[0] & 65535
		while stream.tell() < size:
			if stop.is_set():
				raise Cancelled("Stopped.")
			length: int = struct.unpack(order + "8xI4x", stream.read(16))[0]
			end: int = stream.tell() + length
			if end > size:
				raise ValueError("Truncated PCAP record.")
			yield link, stream.read(min(length, 256))
			stream.seek(end)
		return

	if magic != b"\x0a\x0d\x0d\x0a":
		raise ValueError("Expected PCAP or PCAPNG.")
	stream.seek(0)
	interfaces: list[int] = []
	while stream.tell() < size:
		if stop.is_set():
			raise Cancelled("Stopped.")
		start: int = stream.tell()
		header: bytes = stream.read(8)
		if header[:4] == magic:
			marker: bytes = stream.read(4)
			if marker not in (b"\x1a\x2b\x3c\x4d", b"\x4d\x3c\x2b\x1a"):
				raise ValueError("Invalid PCAPNG byte order.")
			order = "<" if marker[0] == 77 else ">"
			interfaces.clear()
		kind, length = struct.unpack(order + "II", header)
		end = start + length
		if length < 12 or length % 4 or end > size:
			raise ValueError("Invalid PCAPNG block length.")
		stream.seek(end - 4)
		if struct.unpack(order + "I", stream.read(4))[0] != length:
			raise ValueError("Inconsistent PCAPNG block.")
		stream.seek(start + 8)
		if kind == 1:
			if length < 20:
				raise ValueError("Invalid interface block.")
			interfaces.append(struct.unpack(order + "H", stream.read(2))[0])
		elif kind in (2, 3, 6):
			if kind == 3:
				index: int = 0
				count: int = min(struct.unpack(order + "I", stream.read(4))[0], length - 16)
			else:
				index, count = struct.unpack(order + ("H2x8xI4x" if kind == 2 else "I8xI4x"), stream.read(20))
			if index >= len(interfaces) or count < 0 or stream.tell() + count > end - 4:
				raise ValueError("Invalid packet block.")
			yield interfaces[index], stream.read(min(count, 256))
		stream.seek(end)

def live(args: dict, stop: threading.Event) -> Iterator[tuple[int, bytes]]:
	key: str = args["interface"]
	seconds: int = args.get("seconds", 3)
	addresses: list = psutil.net_if_addrs().get(key, [])
	if not addresses or seconds < 1:
		raise ValueError("Choose an adapter from network_interfaces and a positive duration.")
	try:
		if os.name == "nt":
			ip: str = next((item.address for item in addresses if item.family == socket.AF_INET), "")
			if not ip:
				raise ValueError("This adapter has no IPv4 address.")
			connection = socket.socket(socket.AF_INET, socket.SOCK_RAW, socket.IPPROTO_IP)
		else:
			connection = socket.socket(socket.AF_PACKET, socket.SOCK_DGRAM, socket.htons(3))
		with connection:
			if os.name == "nt":
				connection.bind((ip, 0))
				# Winsock RCVALL_IPLEVEL (3) avoids enabling promiscuous mode.
				connection.ioctl(socket.SIO_RCVALL, 3)
			else:
				connection.bind((key, 3))
			connection.settimeout(0.15)
			end: float = time.monotonic() + seconds
			while time.monotonic() < end:
				if stop.is_set():
					raise Cancelled("Stopped.")
				try:
					data, sender = connection.recvfrom(65535)
				except socket.timeout:
					continue
				if os.name != "nt":
					if sender[1] not in (2048, 34525) or (key == "lo" and sender[2] == socket.PACKET_OUTGOING):
						continue
				yield 101, data[:256]
	except PermissionError as error:
		raise ValueError("Live capture needs Windows administrator or Linux raw socket permissions. Use analyze_pcap for saved traffic.") from error

def execute(name: str, path: Path | None, args: dict, stop: threading.Event) -> str:
	host: str = str(ip_address(args["ip"])) if "ip" in args else ""
	port: int = args.get("port", 0)
	if "port" in args and not 1 <= port <= 65535:
		raise ValueError("Choose a port between 1 and 65535.")
	flows: Counter = Counter()
	protocols: Counter = Counter()
	skipped: int = 0
	filtered: int = 0
	other: int = 0
	stream: BinaryIO | None = None
	if name == "analyze_pcap":
		if not path.is_file():
			raise ValueError("Select a regular capture file.")
		stream = path.open("rb")
		source = records(stream, stop)
	else:
		source = live(args, stop)
	try:
		for link, data in source:
			if link == 1:
				protocol: int = int.from_bytes(data[12:14], "big")
				data = data[14:]
				while protocol in (33024, 34984):
					protocol = int.from_bytes(data[2:4], "big")
					data = data[4:]
				if protocol not in (2048, 34525):
					skipped += 1
					continue
			elif link in (0, 108, 113, 276):
				data = data[{0: 4, 108: 4, 113: 16, 276: 20}[link]:]
			elif link not in (12, 101, 228, 229):
				raise ValueError(f"Unsupported packet link type {link}.")
			version: int = data[0] >> 4 if data else 0
			if version == 4 and len(data) >= 20:
				offset: int = (data[0] & 15) * 4
				if offset < 20 or offset > len(data):
					skipped += 1
					continue
				src: str = str(ip_address(data[12:16]))
				dst: str = str(ip_address(data[16:20]))
				code: int = data[9]
				fragment: bool = bool(int.from_bytes(data[6:8], "big") & 8191)
				data = data[:int.from_bytes(data[2:4], "big")]
			elif version == 6 and len(data) >= 40:
				src = str(ip_address(data[8:24]))
				dst = str(ip_address(data[24:40]))
				code = data[6]
				offset = 40
				fragment = False
				data = data[:40 + int.from_bytes(data[4:6], "big")]
				while code in (0, 43, 44, 51, 60) and offset + 8 <= len(data):
					length: int = (data[offset + 1] + 1) * 8
					if code == 44:
						length = 8
						fragment = bool(int.from_bytes(data[offset + 2:offset + 4], "big") & 65528)
					elif code == 51:
						length = (data[offset + 1] + 2) * 4
					code = data[offset]
					offset += length
					if fragment:
						break
			else:
				skipped += 1
				continue

			if offset > len(data):
				skipped += 1
				continue
			ports: tuple = ()
			if code in (6, 17) and not fragment:
				if len(data) < offset + 4:
					skipped += 1
					continue
				ports = struct.unpack_from("!HH", data, offset)
			if (host and host not in (src, dst)) or (port and port not in ports):
				filtered += 1
				continue

			label: str = {6: "TCP", 17: "UDP", 1: "ICMP", 58: "ICMPv6"}.get(code, f"IP-{code}")
			protocols[label] += 1
			flow: tuple = (label, src, dst, *ports)
			if len(flows) < 4096 or flow in flows:
				flows[flow] += 1
			else:
				other += 1
	except struct.error as error:
		raise ValueError("Truncated capture header.") from error
	finally:
		source.close()
		if stream is not None:
			stream.close()

	rows: list = []
	for flow, count in flows.most_common(30):
		rows.append({"protocol": flow[0], "source": flow[1], "destination": flow[2], "ports": flow[3:], "packets": count})
	return json.dumps({"matched": sum(protocols.values()), "protocols": protocols, "skipped": skipped, "filtered": filtered, "untracked_packets": other, "top_flows": rows})
