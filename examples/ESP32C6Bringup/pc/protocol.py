"""FullControl protocol/model. No GUI or serial dependency for offline tests."""
from dataclasses import dataclass
import math

# Explicitly supported protocol-v1 Bringup releases; reject unrelated firmware.
SUPPORTED_FIRMWARE = tuple(f'NNC6521-C6-Manual-1.{minor}' for minor in range(3, 10))

# Order is part of protocol v1 WAVE. All values are unsigned decimal integers.
WAVE_FIELDS = [
    ("asymmetric", "非对称 64+64", 0, 0, 1),
    ("positiveEnabled", "正半周使能", 1, 0, 1),
    ("negativeEnabled", "负半周使能", 1, 0, 1),
    ("sourceBEnabled", "Source B 使能", 1, 0, 1),
    ("positiveTicks", "正点间隔 ticks", 200, 1, 65535),
    ("negativeTicks", "负点间隔 ticks", 200, 1, 65535),
    ("restTicks", "死区 ticks", 20, 0, 65535),
    ("silentTicks", "静默 ticks", 19180, 0, 0xFFFFFF),
    ("phaseDelayTicks", "相位延时 ticks", 0, 0, 65535),
    ("positiveShift", "正半周右移位数", 0, 0, 8),
    ("negativeShift", "负半周右移位数", 0, 0, 8),
    ("positiveOffset", "正偏移码", 0, 0, 255),
    ("negativeOffset", "负偏移码", 0, 0, 255),
    ("gain", "倍率 1/2/4/8/16", 1, 1, 16),
    ("maxCurrentMicroamps", "标称电流上限 µA", 100000, 1, 100000),
    ("alternating", "交变 AM 使能", 0, 0, 1),
    ("alternatingPeriodTicks", "交变周期 ticks", 0, 0, 65535),
    ("alternatingSilentTicks", "交变间隔 ticks", 0, 0, 65535),
    ("dischargeTicks", "放电 ticks", 0, 0, 63),
    ("dischargePositive", "正半周放电", 0, 0, 1),
    ("dischargeNegative", "负半周放电", 0, 0, 1),
]
BEGIN_FIELDS = [("spiHz", "SPI Hz", 1000000, 100000, 16000000), ("sourceHz", "源时钟 Hz", 2000000, 1, 10000000),
                ("readDelay", "读等待 µs", 0, 0, 16000), ("startup", "启动等待 ms", 20, 0, 1000), ("reset", "复位低电平 ms", 5, 1, 1000)]
LEAD_FIELDS = [("mask", "检测通道掩码 0..3", 0, 0, 3), ("threshold", "高阈值 G31/G32", 240, 0, 4095),
               ("delay", "延时原始计数", 240, 0, 0xFFFFFFFF), ("count", "计数阈值", 2, 1, 255),
               ("vdac1", "CH1 VDAC 码", 2, 0, 1023), ("vdac2", "CH2 VDAC 码", 2, 0, 1023),
               ("mode", "检测模式 0双/1高/2低", 1, 0, 2), ("delayEn", "延时使能", 1, 0, 1), ("irq", "检测中断使能", 1, 0, 1),
               ("low", "低阈值 G33/G34（实验）", 16, 0, 4095)]


def defaults(fields):
    return {key: default for key, _, default, _, _ in fields}


def values(fields, config):
    if not isinstance(config, dict):raise ValueError('参数必须是JSON对象')
    result = []
    for key, label, _, low, high in fields:
        if key not in config: raise ValueError(f'缺少参数：{label} ({key})')
        value = config[key]
        if isinstance(value, bool) or not isinstance(value, int) or not low <= value <= high:
            raise ValueError(f"{label}: 范围 {low}..{high}")
        result.append(value)
    return result


@dataclass
class Request:
    command: str
    args: tuple = ()
    expect: dict = None

    def encode(self, request_id):
        if not self.command.isascii() or not self.command.isalpha() or self.command != self.command.upper():
            raise ValueError("Invalid command")
        if not 1 <= request_id <= 0xFFFFFFFF:
            raise ValueError("Invalid id")
        if any(type(a) is not int or not 0 <= a <= 0xFFFFFFFF for a in self.args):
            raise ValueError("Arguments must be unsigned 32-bit integers")
        line = " ".join(map(str, (request_id, self.command, *self.args))) + "\n"
        if len(line.encode("ascii")) > 256:
            raise ValueError("Command exceeds firmware buffer")
        return line.encode("ascii")


def validate_wave(config, data, coefficient_na=25500):
    values(WAVE_FIELDS, config)
    if config["dischargePositive"] and not config["dischargeNegative"] and not config["dischargeTicks"]:
        raise ValueError("仅正相放电时 ticks 须为 1–63，0x80 在两路均未观测到输出。可关闭放电。")
    if not 1 <= len(data) <= 128 or any(type(v) is not int or not 0 <= v <= 255 for v in data):
        raise ValueError("采样数组必须为 1..128 个整数，每点 0..255")
    if config["asymmetric"] and len(data) != 128:
        raise ValueError("非对称模式必须是 128 点")
    if config["gain"] not in (1, 2, 4, 8, 16):
        raise ValueError("倍率仅支持 1、2、4、8、16")
    if not (config["positiveEnabled"] or config["negativeEnabled"]):
        raise ValueError("至少启用一个半周")
    if config["alternating"] and (config["asymmetric"] or not config["positiveEnabled"] or config["negativeEnabled"] or
                                    not config["sourceBEnabled"] or not config["alternatingPeriodTicks"]):
        raise ValueError("AM 需正半周、Source B、非零交变周期，并关闭负半周与非对称模式")
    for index, sample in enumerate(data):
        for phase in ("positive", "negative"):
            if not config[phase + "Enabled"]:
                continue
            if config["asymmetric"] and ((phase == "positive") != (index < 64)):
                continue
            code = (sample >> config[phase + "Shift"]) + config[phase + "Offset"]
            label = '正半周' if phase == 'positive' else '负半周'
            if code > 255:
                raise ValueError(f"样点{index} {label}：右移及偏移后的码值{code}超过255，请降低样点或偏移")
            if coefficient_na is not None and code * config["gain"] * coefficient_na > config["maxCurrentMicroamps"] * 1000:
                raise ValueError(f"样点{index} {label}：模型电流{code*config['gain']*coefficient_na/1000:g}µA超过上限{config['maxCurrentMicroamps']}µA，请检查幅值、倍率及上限")


def upload_requests(channel, config, data, coefficient_na=25500):
    if channel not in (1, 2):
        raise ValueError("Channel must be 1 or 2")
    validate_wave(config, data, coefficient_na)
    requests = [Request("WRESET", (channel,)), Request("WAVE", (channel, *values(WAVE_FIELDS, config)))]
    for offset in range(0, len(data), 16):
        requests.append(Request("DATA", (channel, offset, *data[offset:offset + 16])))
    requests.append(Request("APPLY", (channel, len(data))))
    return requests


def preset(name, asymmetric=False):
    if asymmetric and name == "AM 包络":
        raise ValueError("AM 包络与非对称模式不能同时启用；请先取消非对称，或选择其他形状。")
    config = defaults(WAVE_FIELDS)
    data = [0, 40]
    if name in ("正弦", "三角"):
        data = [round(40 * (math.sin(math.pi * i / 63) if name == "正弦" else 1 - abs(2 * i / 63 - 1))) for i in range(64)]
        config.update(positiveTicks=8, negativeTicks=8)
    elif name == "非对称":
        data = [0] * 4 + [40] * 60 + [0] * 4 + [20] * 60
        config.update(asymmetric=1, positiveTicks=4, negativeTicks=8)
    elif name == "AM 包络":
        data = [0, 10, 20, 30, 40, 30, 20, 10]
        config.update(negativeEnabled=0, alternating=1, alternatingPeriodTicks=200,
                      alternatingSilentTicks=20, positiveTicks=2000, restTicks=0, silentTicks=2000)
    if asymmetric and not config["asymmetric"]:
        # Hold each sample when expanding a pulse, instead of turning its edges into ramps.
        half = [data[min(len(data) - 1, i * len(data) // 64)] for i in range(64)]
        data = half + half
        config["asymmetric"] = 1
    return config, data


def generate_samples(name, current):
    """Generate a shape without resetting unrelated timing or amplitude settings."""
    _, data = preset(name, asymmetric=bool(current['asymmetric']))
    config = dict(current)
    if name == 'AM 包络':
        config.update(alternating=1, positiveEnabled=1, negativeEnabled=0, sourceBEnabled=1)
        if not config['alternatingPeriodTicks']:config['alternatingPeriodTicks']=200
    else:
        if current['alternating']:
            config.update(positiveEnabled=1, negativeEnabled=1)
        config['alternating'] = 0
        if name == '非对称':config['asymmetric']=1
    validate_wave(config, data)
    return config, data


def self_test_requests():
    """Register/configuration checks only: NEVER enqueue START/WRITE/RAWARM."""
    jobs = [Request("END"), Request("BEGIN", (1000000, 2000000, 100, 20, 5))]
    for divider in range(8):
        jobs += [Request("CLOCK", (divider, 0)), Request("READ", (0, 2), {"value": divider}),
                 Request("TICKS", (64,), {"ticks": 128 >> divider})]
    jobs.append(Request("CLOCK", (0, 0)))
    for ch in (1, 2):
        for name in ("双相脉冲", "正弦", "三角", "非对称", "AM 包络"):
            config, data = preset(name)
            jobs.extend(upload_requests(ch, config, data))
            base = (ch - 1) * 64
            jobs += [Request("READ", (1, base + 1), {"value": 0x46 if config["asymmetric"] else 6}),
                     Request("READ", (1, base + 2), {"value": 64 if config["asymmetric"] else len(data)})]
        for gain, register in ((1, 0x40), (2, 0x30), (4, 0x20), (8, 0x10), (16, 0)):
            config = defaults(WAVE_FIELDS); config["gain"] = gain
            jobs.extend(upload_requests(ch, config, [0]))
            jobs.append(Request("READ", (1, (ch - 1) * 64 + 0x31), {"value": register}))
        config = defaults(WAVE_FIELDS)
        config.update(positiveShift=1, negativeShift=2, positiveOffset=1, negativeOffset=2,
                      phaseDelayTicks=123, dischargeTicks=3, dischargePositive=1, dischargeNegative=1)
        jobs.extend(upload_requests(ch, config, [0, 20]))
        for offset, expected in ((0x20,123),(0x22,0x82),(0x23,2),(0x24,0x81),(0x25,1),(0x26,0xC3)):
            jobs.append(Request("READ", (1, (ch-1)*64+offset), {"value":expected}))
        jobs += [Request("WIRQ", (ch, 1, 1, 127, 2)), Request("CLEAR", (2, ch, 1, 1))]
    jobs += [Request("LEAD", (3, 240, 240, 2, 2, 2, 0, 1, 1)), Request("CLEAR", (1,)),
             Request("READ", (0, 0x41), {"value": 0x16}), Request("READ", (0, 0x42), {"value": 0x16})]
    for threshold in range(5):
        jobs += [Request("LVD", (0, threshold, 0)), Request("READ", (0, 0x44), {"value": threshold})]
    jobs += [Request("CLEAR", (0,)), Request("STATUS"), Request("END")]
    return jobs
