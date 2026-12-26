"""One serial owner, bounded framing, response IDs, heartbeat and priority stop."""
import json
import queue
import threading
import time
from protocol import Request, SUPPORTED_FIRMWARE


class ProtocolError(RuntimeError):
    pass


class ProtectionStop(ProtocolError):
    pass


class CommandRejected(ProtocolError):
    """An explicit firmware rejection, distinct from failed readback/framing."""
    # These checks precede hardware writes in Manual-1.3. Unknown failures and
    # chip faults deliberately remain on the fault path.
    INPUT_ERRORS = frozenset({
        "PINSET requires cs intb reset en mosi sclk miso boost; 255 disables boost",
        "GPIO reserved or outside supported board range", "GPIO assignments must be unique",
        "Stop output and end expert session before changing pins", "BOOST requires 0 or 1",
        "Select and apply a BOOST pin first", "End expert session first", "Stop output before enabling boost",
        "DC requires one nonzero sample, one polarity, no gaps or discharge",
        "DC requires lead-off disabled",
        "Factory calibration unavailable",
        "Calibrated peak 1000..100000 uA; zero shifts/offsets required",
        "BEGIN required", "Stop output first", "Missing command", "Invalid argument",
        "Begin parameter range", "Apply waveform first", "Tick conversion overflow",
        "Sample range 0..255", "Wave parameter range", "Positive discharge requires nonzero ticks", "Invalid gain or interval",
        "Missing sample data", "Unknown command or argument range/count",
        "Raw duration 100..30000 ms, output flag 0/1",
        "Output locked: ARM required", "Output locked: ARM required after dummy load connection",
        "Open a RAWARM session first", "Register byte range",
        "Raw output locked: enable bits denied", "Call begin() first",
        "Stop output before reconfiguration", "Configure waveform before start",
    })

    def __init__(self, request, message):
        super().__init__(message)
        self.request = request
        self.is_input_error = message in self.INPUT_ERRORS


class Session:
    def __init__(self, serial_port, emit=lambda kind, value: None):
        self.port = serial_port
        self.emit = emit
        self.sequence = 0
        self.buffer = bytearray()
        self.initialized = False
        self.shutdown_count = 0
        self.protection_count = 0
        self.last_shutdown_reason = None
        self.last_fault = None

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
            if message.get('event') == 'stopped' and message.get('protection') is True:
                self.protection_count += 1
                self.last_fault = message.get('fault')
            if message.get("event") == "shutdown":
                self.initialized = False
                self.shutdown_count += 1
                self.last_shutdown_reason = message.get('reason')
                self.last_fault = message.get('fault')
            if message.get("id") != identifier:
                continue
            if message.get("ok") is not True:
                raise CommandRejected(request, message.get("error", "Device returned error"))
            if request.command == "BEGIN":
                self.initialized = True
            if request.command in ("END", "RAWARM", "RESET"):
                self.initialized = False
            if request.command in ("INFO", "PININFO", "PINSET", "BOOST"):
                self.initialized = bool(message.get("initialized")) and not message.get("raw")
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
        self.ready = threading.Event()
        self.busy = threading.Event()

    def submit(self, name, requests):
        if not self.ready.is_set() or self.closing.is_set() or self.stopping.is_set() or self.busy.is_set():
            return False
        self.busy.set()
        self.jobs.put((name, tuple(requests)))
        return True

    def stop_output(self):
        self.stopping.set()

    def close(self):
        self.closing.set()

    def run(self):
        import serial
        port = None
        session = None
        identified = False
        try:
            port = serial.Serial(); port.port=self.port_name; port.baudrate=115200; port.timeout=0.05; port.write_timeout=0.5
            port.dtr=False; port.rts=False; port.open()
            session = Session(port, self.emit)
            # Common USB/UART bridges reset the MCU on opening. No BEGIN/START here.
            self.closing.wait(1.8)
            if self.closing.is_set():
                return
            hello = session.request(Request("HELLO"))
            if hello.get("protocol") != 1 or hello.get("firmware") not in SUPPORTED_FIRMWARE:
                raise ProtocolError("固件版本不匹配：请烧录 NNC6521-C6-Manual-1.9（兼容1.3–1.8）")
            identified = True
            if hello.get('pin_config') is True:session.request(Request('PININFO'))
            self.ready.set(); self.emit("connected", self.port_name)
            last_hb = last_status = 0.0

            def housekeeping():
                nonlocal last_hb, last_status
                now = time.monotonic()
                if now - last_hb >= 0.25:
                    session.request(Request("HB")); last_hb = time.monotonic()
                if now - last_status >= 0.5:
                    session.request(Request("IRQ",(0,))); session.request(Request("INFO"))
                if session.initialized and now - last_status >= 0.5:
                    try:
                        session.request(Request("STATUS"))
                    except ProtocolError as exc:
                        # A timed run may have ended just before STATUS was processed.
                        if session.initialized:
                            raise
                        self.emit("log", str(exc))
                    last_status = time.monotonic()
                elif now-last_status>=0.5: last_status=time.monotonic()

            while not self.closing.is_set():
                if self.stopping.is_set():
                    while True:
                        try: self.jobs.get_nowait()
                        except queue.Empty: break
                    session.request(Request("END"))
                    self.stopping.clear()
                    self.busy.clear()
                    self.emit("cancelled", "待执行操作已取消")
                    self.emit("log", "输出关闭，待执行任务已取消；启动前需重新初始化")
                before_poll = session.protection_count
                housekeeping()
                if session.protection_count != before_poll:
                    while True:
                        try: self.jobs.get_nowait()
                        except queue.Empty: break
                    self.busy.clear()
                    self.emit('cancelled', '保护停止输出，已取消待执行任务；配置保留')
                    continue
                try:
                    name, requests = self.jobs.get(timeout=0.05)
                except queue.Empty:
                    continue
                try:
                    shutdown_count = session.shutdown_count
                    protection_count = session.protection_count
                    hazardous_commands_completed = False
                    for index, request in enumerate(requests):
                        if self.closing.is_set() or self.stopping.is_set():
                            break
                        if request.command == "WAIT":
                            until=time.monotonic()+request.args[0]/1000
                            while time.monotonic()<until and not self.closing.is_set() and not self.stopping.is_set():
                                housekeeping(); self.closing.wait(0.02)
                                if session.protection_count != protection_count:
                                    raise ProtectionStop('保护已停止输出，取消本次任务后续步骤；配置保留')
                                if session.shutdown_count != shutdown_count:
                                    raise ProtocolError("芯片已关闭，本次操作已取消；请重新初始化")
                            if self.closing.is_set() or self.stopping.is_set():break
                            continue
                        response = session.request(request)
                        if session.protection_count != protection_count:
                            raise ProtectionStop('保护已停止输出，取消本次任务后续步骤；配置保留')
                        if request.command in ("WRITE", "MASK", "START", "DCSTART") or (request.command=='BOOST' and request.args==(1,)):
                            hazardous_commands_completed = True
                        self.emit("command_done", (request, response))
                        self.emit("progress", f"{name}: {index + 1}/{len(requests)}")
                        if request.command == "STATUS": self.emit("status", response)
                        housekeeping()
                        if session.protection_count != protection_count:
                            raise ProtectionStop('保护已停止输出，取消本次任务后续步骤；配置保留')
                        if request.command in ("END", "RESET", "BEGIN"):
                            shutdown_count = session.shutdown_count
                        elif session.shutdown_count != shutdown_count:
                            if not (request.command=='START' and index==len(requests)-1 and session.last_shutdown_reason=='duration_elapsed'):
                                raise ProtocolError("芯片已关闭，本次操作已取消；请重新初始化")
                    else:
                        self.emit("done", name)
                except ProtocolError as exc:
                    self.emit("error", f"{name}: {exc}")
                    if isinstance(exc, CommandRejected):
                        self.emit("command_rejected", exc.request)
                    # Cancel this job, but a rejected click must not reset a healthy
                    # chip. A partially executed raw/output script still fails closed.
                    while True:
                        try: self.jobs.get_nowait()
                        except queue.Empty: break
                    if isinstance(exc, ProtectionStop):
                        self.emit('log', str(exc) + '；不发送 END')
                    elif isinstance(exc, CommandRejected) and str(exc) == 'Chip fault present':
                        self.emit('log', '故障仍存在，仅发送 STOP 0；清除故障后手动重启输出')
                        session.request(Request('STOP', (0,)))
                    elif (isinstance(exc, CommandRejected) and exc.is_input_error
                            and not hazardous_commands_completed):
                        self.emit("log", "本次操作被拒绝，后续步骤已取消；未发送 END，保留芯片当前状态")
                    elif session.shutdown_count != shutdown_count:
                        self.emit("log", "芯片已报告关闭，取消后续步骤；不重复发送 END")
                    else:
                        reason = ("本任务已执行原始写入或启动步骤，后续失败"
                                  if hazardous_commands_completed else "协议或芯片故障")
                        self.emit("log", f"{reason}，发送 END：{exc}")
                        session.request(Request("END"))
                finally:
                    self.busy.clear()
        except Exception as exc:
            self.emit("error", str(exc))
        finally:
            self.ready.clear(); self.busy.clear()
            if session and identified:
                try: session.request(Request("END"), timeout=0.5)
                except Exception: pass
            if port: port.close()
            self.emit("disconnected", "连接已关闭")
