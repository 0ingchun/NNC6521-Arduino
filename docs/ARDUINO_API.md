# NNC6521 Arduino API

[项目首页](../README.md) · [接线与寄存器](NNC6521_REFERENCE.md) · [示例与上位机](INDEX.md)

## 最小用法

以下示例仅初始化和配置。请按实物修改引脚并核对逻辑电平，5 V 开发板需使用电平转换。

```cpp
#include <NNC6521.h>

NNC6521 chip(10, 9, 8); // 修改为实际 CS、CHIP_EN、RESET 引脚
const uint8_t samples[] = {0, 40};

void setup() {
  Serial.begin(115200);
  if (!chip.begin()) {
    Serial.println(NNC6521::errorText(chip.lastError()));
    return;
  }
  NNC6521::WaveformConfig config;
  config.positiveTicks = 200;
  config.negativeTicks = 200;
  config.restTicks = 20;
  config.silentTicks = 19180;
  config.maxCurrentMicroamps = 2000;
  if (!chip.configureWaveform(NNC6521::Channel::CH1, samples, sizeof(samples), config)) {
    Serial.println(NNC6521::errorText(chip.lastError()));
    chip.end();
  }
}

void loop() {}
```

配置完成后，应用需显式调用 `chip.start(NNC6521::Channel::CH1)` 或 `startSynchronized()` 才开始输出。重新配置前调用 `stopAll()`。配置完成后再次显式启动。库不自动恢复输出。

经典 ESP32 可自定义总线引脚。以下片段在 setup() 中使用，CS 与构造函数保持一致。

```cpp
static NNC6521 customChip(5, 27, 26);
SPI.begin(18, 19, 23, 5); // SCK、MISO、MOSI、CS，按开发板修改
NNC6521::BeginOptions options;
options.initializeSPI = false;
bool ok = customChip.begin(options);
```

使用另一条 SPI 总线时，将它作为第四个参数传入构造函数，如 `NNC6521 chip(cs, en, reset, spiBus)`。共享总线的其他设备应使用 SPI transactions。不要在 ISR 中调用本库，也不要由多个任务同时访问同一芯片。`end()` 不调用共享总线的 `SPI.end()`。

## 功能与接口

| 接口 | 作用 |
| --- | --- |
| `begin([options])` | 初始化引脚/总线，复位（若有 RESET），关闭双通道，寄存器读回检查 |
| `configureWaveform(ch, data, count, config)` | 上传波形与时序。保持关闭。任一通道运行时返回 `Busy` |
| `configureCalibratedWaveform(...)` | 按 OTP 出厂电流模型换算并配置波形，详见[电流配置](CURRENT_PIPELINE.md) |
| `start(ch)` / `stop(ch)` | 独立通道启停。同步运行中停止任一通道会停止两通道 |
| `startSynchronized()` | 两通道均配置且停止时，通过全局使能寄存器启动 |
| `stopAll()` / `end()` | 关闭全局/局部使能和 IDAC。`end()` 还拉低已连接的 CHIP_EN 并使初始化失效 |
| `setClock(dividerPower, clockOutput)` | 设置 `/2^n`，n=0..7。仅停止时允许。不改变 CLKSEL 引脚 |
| `microsecondsToTicks(us, ticks)` | 依据源时钟和分频换算，四舍五入。溢出返回 false，小时间可能舍入为 0 |
| `configureLeadOff(config)` | 两通道选择、分设高低数字阈值、共享延时和计数、各自 VDAC 阈值和中断 |
| `configureLowVoltage(enabled, threshold, irq)` | 设置 LVD 电路、中断和原始阈值码 Code0–Code4。旧电压名仅为兼容别名，触发电压需实测 |
| `configureWaveformInterrupt(ch, enabled, addr1, addr2, waveCount)` | 配置采样地址和波形计数中断。停止时调用 |
| `readStatus(status)` | 读取低压、脱落及两通道波形中断原始状态，不自动清除或停机 |
| `clearLeadOffInterrupt()` | 保留中断使能，对清除位执行 0→1→0 |
| `clearLowVoltageInterrupt()` | 仅对低压标志写 1 清除 |
| `clearWaveformInterrupt(ch, first, second)` | 只清选中的 W1C 标志，保留使能 |
| `readRegister(bank, address, value)` | 读取明确列出的寄存器，拒绝保留地址 |
| `writeRegisterUnsafe(bank, address, value)` | 专家级原始写。第一次先停止受管输出，此后绕过位级/幅值检查。须重新 `begin()` 才能调用高层配置/启动 |
| `lastError()` / `errorText(error)` | 返回最近一次非 const 操作的错误。应在调用其他操作前保存/打印 |

完整参数和默认值见 [NNC6521.h](../src/NNC6521.h)，地址常量见 [NNC6521Registers.h](../src/NNC6521Registers.h)。`stopAll()` 也可用于原始寄存器模式。`isRunning()` 仅代表受管 API 的软件状态。

## 波形、幅值和时间

对称模式下，输入 1–128 个 `uint8_t` 样点，正负半周使用同一组数据。

非对称模式下，`asymmetric=true`，必须传入 128 个样点。前 64 点为正半周、后 64 点为负半周，点数寄存器写 64。本板使用 CTRL bit6 选择 64+64。有关连续 128 点极性模式的歧义，见[资料差异说明](DATASHEET_NOTES.md)。

交变 AM 模式下，设置 `alternating=true`、`positiveEnabled=true`、`negativeEnabled=false`，保留 `sourceBEnabled=true`，配置非零 `alternatingPeriodTicks` 与可选 `alternatingSilentTicks`。输入数组作为包络。载波周期的实测解释见[资料差异说明](DATASHEET_NOTES.md)。

默认源时钟为 2 MHz、分频为 1，因此 1 tick = 0.5 µs。正/负半周点间隔为 1–65535 ticks。死区 0 表示关闭、1–65535 表示启用。静默 0 表示关闭，最大 `0xFFFFFF`。相位偏移 0–65535。配置值是 PCLK 周期数，不是微秒。`setClock()` 会改变已有波形的实际时间，不会重新计算寄存器值。

半周总时长 = 点数 × 该半周点间隔。手册将周期描述为两个半周、死区和静默之和。实际插入死区的位置和时间仍需示波器确认。`phaseDelayTicks` 用于同步启动前的相位设置。使用外部时钟时，硬件设置 CLKSEL/HSE_CLK，并把 `BeginOptions.sourceClockHz` 设为真实源频率（不高于 10 MHz）。该参数只参与换算，不产生外部时钟。

原始样点按下式估算标称电流。

```text
I_uA = ((sample >> shift) + offset) × gain × 25.5
gain = 1 / 2 / 4 / 8 / 16
```

库检查有效半周的右移/偏移结果不超过 255，并检查标称电流不超过 `maxCurrentMicroamps`（允许 1–100000 µA）。例如 code=40、X1 时标称峰值为 1020 µA。X16、code=255 的公式结果为 104.04 mA，高于芯片宣称的 100 mA，因此拒绝此组合。这个检查不是实际电流限幅或校准，实际误差、负载合规电压和电荷平衡必须实测。支持 0 样点用作零输出间隔，但不承诺低于手册规定范围的非零电流精度。

数组只需在 `configureWaveform()` 调用期间有效。AVR 上传入普通 RAM 数组。不直接支持 `PROGMEM` 指针，需先复制到 RAM。无预置波形 API。可在应用中生成正弦/三角采样数组后上传。

## 检测与错误处理

### 电极脱落标志的含义与限制

`readStatus(status)` 读取芯片状态，`status.electrodeOff()` 返回 `leadOff` 的 bit 0。置位时只能确认芯片报告了脱落事件，未置位也不能证明负载接触正常。请勿将该位作为判断接触状态的唯一依据。0.5.0 修复了低阈值的写入和回读，实测误报仍然存在。

[双通道换线复测报告](EXPERIMENT_RESULTS.md)列出了检测参数、带载误报次数和空载漏报条件。

**库与示例的职责**　库的 `readStatus()` 不会自动停机或清除标志。ESP32C6Bringup 1.9 在受管输出期间由 `serviceSafety()` 检查报警，触发后通过 `protectionStop()` 停止两路输出、撤销输出许可并上报故障。正常停机保留芯片初始化状态和波形配置，停机失败才进入该路径的关断处理。

### 配置与错误处理

脱落检测参数需要结合实际电流、采样电阻和波形校准。`digitalThreshold` 为共享高阈值，`lowThreshold` 设置低阈值，`vdac1/2` 为各通道 10 位原始码。库不将它们解释为可靠的物理电流/电压阈值。手册建议自定义脉冲第一个样点置零，并按电流范围选择采样电阻。`LeadOffConfig.channelMask=0` 可关闭两通道的相关模拟检测部分。设置脱落中断时会禁用直接比较器中断，保留 LVD 中断配置。

`readStatus()` 仅返回调用时的状态。应用应轮询，或在 INTB ISR 中只置标志后由主循环读取。INTB 极性需要实测确认。示例采用轮询。库不包含后台任务、硬件看门狗或自动限时关闭。基础脉冲示例在主循环中检查故障，并在约 500 ms 后调用停止。这不能代替独立硬件保护。

普通可读写配置寄存器在写入后读回，不符则执行尽力 SPI 停机、拉低已连接的 CHIP_EN，使状态失效并返回 `ReadbackMismatch`。`begin()` 使用时钟分频寄存器的两种值检查通信，能发现 MISO 固定为 0/1。芯片没有文档化的 ID 寄存器，这不是身份鉴定。读取状态和原始读写没有 CRC/ACK，返回 true 只表示调用执行，不能保证传输正确。波形数据端口的存储阵列读回机制未定义，因此只验证上传地址，不声称验证了存储中的波形内容。

## 验证与开发

以下命令在源码工程运行。Arduino 安装 ZIP 不包含开发测试脚本。

```powershell
# Windows 主机模拟测试，自动查找 Visual Studio C++ 工具链
powershell -ExecutionPolicy Bypass -File tests/run_host_tests.ps1

# 编译所有示例，不烧录。默认 Arduino Uno
python tools/build_examples.py

# 指定已安装的 PlatformIO 平台和开发板
python tools/build_examples.py --platform espressif32 --board esp32dev

# 生成可导入 Arduino IDE 的 ZIP
python tools/package_library.py
```

Linux/macOS 可直接编译主机测试。

```sh
c++ -std=c++11 -Wall -Wextra -Werror -Itests/fakes -Isrc src/NNC6521.cpp tests/test_nnc6521.cpp -o /tmp/test_nnc6521
/tmp/test_nnc6521
```

测试范围及编译结果见 [验证记录](VALIDATION.md)。ZIP 包含库源码、示例、Python 上位机、CH5xx 桥接源码和公开说明，不包含厂商 PDF、测试缓存或固件构建文件。
