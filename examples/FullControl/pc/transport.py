"""One serial owner, bounded framing, response IDs, heartbeat and priority stop."""
import json
import queue
import threading
import time
from protocol import Request


class ProtocolError(RuntimeError):
    pass


class Session:
    def __init__(self, serial_port, emit=lambda kind, value: None):
        self.port = serial_port
        self.emit = emit
        self.sequence = 0
        self.buffer = bytearray()
        self.initialized = False

    def request(self, request, timeout=3):
        self.sequence = self.sequence % 0x7FFFFFFF + 1
        identifier = self.sequence
        packet = request.encode(identifier)
        self.emit("tx", packet.decode().strip())
        self.port.write(packet)
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            if b"\n" not in self.buffer:
                self.buffer.extend(self.port.read(512))
                if len(self.buffer) > 4096:
                    raise ProtocolError("Serial response exceeds 4096 bytes")
                continue
            line, _, remainder = self.buffer.partition(b"\n")
            self.buffer = bytearray(remainder)
            try:
                message = json.loads(line.decode("utf-8"))
            except (ValueError, UnicodeError):
                self.emit("log", "Ignored non-protocol line: " + line.decode("utf-8", errors="replace"))
                continue
            if not isinstance(message, dict):
                continue
            self.emit("rx", message)
            if message.get("event") == "shutdown":
                self.initialized = False
            if message.get("id") != identifier:
                continue
            if message.get("ok") is not True:
                raise ProtocolError(message.get("error", "Device returned error"))
            if request.command == "BEGIN":
                self.initialized = True
            if request.command in ("END", "RAWARM"):
                self.initialized = False
            for key, expected in (request.expect or {}).items():
                if message.get(key) != expected:
                    raise ProtocolError(f"{request.command}: {key}={message.get(key)}, expected {expected}")
            return message
        raise TimeoutError(f"No response for {request.command} id={identifier}")


class SerialWorker(threading.Thread):
    def __init__(self, port_name, emit):
        super().__init__(daemon=True)
        self.port_name = port_name
        self.emit = emit
        self.jobs = queue.Queue()
        self.closing = threading.Event()
        self.stopping = threading.Event()

    def submit(self, name, requests):
        if not self.closing.is_set():
            self.jobs.put((name, requests))

    def stop_output(self):
        self.stopping.set()

    def close(self):
        self.closing.set()

    def run(self):
        import serial
        port = None
        session = None
        try:
            port = serial.Serial(self.port_name, 115200, timeout=0.05, write_timeout=0.5)
            session = Session(port, self.emit)
            # Common USB/UART bridges reset the MCU on opening. No BEGIN/START here.
            self.closing.wait(1.8)
            hello = session.request(Request("HELLO"))
            if hello.get("protocol") != 1:
                raise ProtocolError("Firmware protocol mismatch")
            self.emit("connected", self.port_name)
            last_hb = last_status = 0.0

            def housekeeping():
                nonlocal last_hb, last_status
                now = time.monotonic()
                if now - last_hb >= 0.25:
                    session.request(Request("HB")); last_hb = time.monotonic()
                if session.initialized and now - last_status >= 0.5:
                    try:
                        session.request(Request("STATUS"))
                    except ProtocolError as exc:
                        # A timed run may have ended just before STATUS was processed.
                        if session.initialized:
                            raise
                        self.emit("log", str(exc))
                    last_status = time.monotonic()

            while not self.closing.is_set():
                if self.stopping.is_set():
                    while True:
                        try: self.jobs.get_nowait()
                        except queue.Empty: break
                    session.request(Request("END"))
                    self.stopping.clear()
                    self.emit("log", "输出关闭，待执行任务已取消；启动前需重新初始化")
                housekeeping()
                try:
                    name, requests = self.jobs.get(timeout=0.05)
                except queue.Empty:
                    continue
                try:
                    for index, request in enumerate(requests):
                        if self.closing.is_set() or self.stopping.is_set():
                            break
                        response = session.request(request)
                        self.emit("progress", f"{name}: {index + 1}/{len(requests)}")
                        if request.command == "STATUS": self.emit("status", response)
                        housekeeping()
                    else:
                        self.emit("done", name)
                except ProtocolError as exc:
                    self.emit("error", f"{name}: {exc}")
                    # A failed multi-command sequence never resumes, and output is stopped.
                    session.request(Request("END"))
        except Exception as exc:
            self.emit("error", str(exc))
        finally:
            if session:
                try: session.request(Request("END"), timeout=0.5)
                except Exception: pass
            if port: port.close()
            self.emit("disconnected", "连接已关闭")
