# NNC6521 Arduino 库

**[最新实验结果 · 2026-12-14 双通道换线复测](docs/EXPERIMENT_RESULTS.md)**　查看 CH1 / CH2 的脱落检测、双相波形和放电时序对照图表。

> **已知问题 · 电极脱落检测（LOD）存在带载误报和空载漏报。** 在 10 V、100 Ω 台架上，CH2 在 5 mA 下重放六种波形、三档 VDAC，18 组均带载报警。应用开发时请区分芯片报警标志、实际负载状态与示例的停机行为。详见[检测与错误处理](#检测与错误处理)。

**0.5.0 · 2026-12-14**　[下载 Arduino 安装包](https://github.com/0ingchun/NNC6521-Arduino/releases/download/v0.5.0/NNC6521-0.5.0.zip) · [脱落检测与放电变更](docs/RELEASE_0.5.0.md) · [ESP32-C6 上位机](examples/ESP32C6Bringup/README.md)

公开版包含驱动、示例、上位机及开发文档。文中指向 `hardware/` 和 `datasheet/` 的引用仅供本地归档定位，原始测试记录、硬件设计及厂商资料未公开。

2026-12-10第二轮厂商答复：库0.4.1 / Bringup1.8将不缩放改为推荐的0x80，增加LVD原始码别名，修复上位机1.7/1.8固件连接兼容。变更及验证（本地归档）。

2026-12-10新增[上位机自动分频与初始化](docs/AUTO_CLOCK_CONFIGURATION.md)：物理量配置实时显示范围并自动选择分频，上传时补齐必要初始化/时钟写入，单纯分频变化不复位。测试报告（本地归档）。

**2026-12-10 电流与波形测试（本地归档）**　 汇总10V全码、15V高码续测、小电流步长及32项主波形。已测到100mA附近输出，但存在码段回落、顶端压缩、100mA波形中段偏高和约+8.7%的时序偏差；不是全功能/全精度验收。

NNC6521 非官方 Arduino SPI 驱动。当前库版本为 `0.5.0`（以 `library.properties` 为准），ESP32C6Bringup 固件为 `1.9`，ESP32C6ModuleBench 为 `1.5`。2026-12-05已按厂商 A/6 勘误和新版驱动加入模拟修调、新旧 OTP 布局识别及出厂电流换算。

2026-12-10新增[统一电流配置与厂商兼容策略](docs/CURRENT_PIPELINE.md)：显式系数回退和截顶、修调后重读系数、实例内分段缓存与波形预计算。上位机波形/恒流共用换算路径，显示固件返回的模型电流和系数来源，修改参数后需重新配置；配置不启动。

2026-12-09：Bringup新增[上位机引脚配置与手动BOOST](docs/C6_PIN_CONFIGURATION.md)，可选择NNC6521的SPI/控制引脚和BOOST_EN，独立开关升压，系统设置可保存引脚选择。

2026-12-06新增[正向/反向持续恒流测试](docs/CONTINUOUS_DC.md)：仍使用同一个Python上位机，单独配置和手动启动，停止保留配置。COM59已烧录1.5并完成输出关闭的配置验证，见验证记录（本地归档）。

**2026-12-05 [厂商校准使用说明](docs/VENDOR_CALIBRATION.md) · COM59实板验证（本地归档）。** 模块板固件已烧录；36组校准配置和204条无输出自检通过。本轮空载，未测量电流精度或确认127/128回落已修复。上位机使用“校准电流配置…”才会按出厂系数换算；普通码值配置仍保留原始行为。

**资料入口：[资料总览](docs/INDEX.md) · [当前状态](docs/PROJECT_STATUS.md) · 全部实测记录（本地归档）。**

截至2026-11-30，CH2五种倍率已采集1270个可执行码值组合并完成补测；发现可重复的码段电流回落和高码压缩，尚未完成电流校准或全功能验收。见全码结论（本地归档）和边界重复测试（本地归档）。

支持标准 Arduino `SPIClass`，不使用动态内存。包含中文说明、6 个通用示例、ESP32-C6 专用手动验证台、主机模拟测试和打包脚本。2026-11-29已进行摄像头辅助实物台架测试，并发布库 **0.2.2**／C6固件 **1.3**：修复无缩放写零、非对称控制位、波形中断读写位映射和故障快照。CH1电流档位有对应变化，CH2空载脱落停机及两路中断清除后再次触发已验证；电流精度、低压阈值电压映射等仍有未解决项。见本次实测结果（本地归档）及[资料差异](docs/DATASHEET_NOTES.md)。

功能范围已逐项对照手册，见[功能覆盖核对](docs/FEATURE_COVERAGE.md)。主要刺激与常用检测已有实现；休眠/唤醒、模块独立复位与时钟门控、直接比较器中断等尚未完整封装，不能将原始寄存器访问或配置自检视为芯片全功能支持。

本次 ESP32-C6 接线请使用 [ESP32C6Bringup 手动验证台](examples/ESP32C6Bringup/README.md)：双击 `examples/ESP32C6Bringup/pc/run_console.bat`，选择实际串口。新增 PMU/模拟单元字段、连续实验脚本、INTB 边沿计数和26组逐项验收记录。新版已烧录，204条无刺激配置请求及会话控制实测通过，见验证证据（本地归档）。手册冲突和需额外硬件的项目单独标注。

## 新增平台和测试工具

本版增加 STM32、nRF51/nRF52、CH32、RP2040/RP2350、ESP8266 的代表板编译验证，并提供 CH57x/CH58x/CH59x 蓝牙 SoC 的 WCH SDK 桥接工程。标准 Arduino 核心直接使用本库；CH5xx 桥接复用库与 Arduino 测试代码，通过 UART 接电脑，不增加 BLE 无线功能。具体支持范围、编译代表及引脚见 [平台说明](docs/PLATFORMS.md)。

完整示例位于 [FullControl](examples/FullControl/FullControl.ino)，配套 [Python 图形上位机](examples/FullControl/pc/nnc6521_console.py)。支持波形编辑与预览、双路独立/同步控制、时钟、检测、中断、寄存器读写、配置文件和日志；固件带输出时限和心跳超时停机。[使用步骤与串口协议](docs/TEST_CONSOLE.md)。

```sh
python -m pip install -r examples/FullControl/pc/requirements.txt
python examples/FullControl/pc/nnc6521_console.py
```

引脚参数现为32位。可选引脚请使用 `NNC6521::NoPin`，不要使用旧的字面值255。ESP32-C6 已有通信、假负载输出、检测及电流测试；其余平台主要为软件/编译验证，未据此宣称其刺激输出经过实物验证。

## 安装

在 Arduino IDE 中选择“项目/Sketch → 加载库/Include Library → 添加 .ZIP 库”，导入 [NNC6521-0.5.0.zip](https://github.com/0ingchun/NNC6521-Arduino/releases/download/v0.5.0/NNC6521-0.5.0.zip)。也可将包含 `library.properties`、`src`、`examples` 的目录复制为 Arduino libraries 下的 `NNC6521`。

PlatformIO：把本库复制到应用工程的 `lib/NNC6521/`，或在应用工程的 `platformio.ini` 中添加本地依赖：

```ini
lib_deps =
    NNC6521=symlink://C:/path/to/NNC6521-ardlib
```

## 接线

库只控制数字接口；模拟电源、高压电源、采样电阻与退耦请按数据手册应用电路设计。

| 芯片信号 | 芯片脚号 | MCU 连接 |
| --- | --- | --- |
| SCLK | 12 | 硬件 SPI SCK |
| MOSI | 9 | 硬件 SPI MOSI |
| MISO | 8 | 硬件 SPI MISO |
| CSn | 11 | 构造函数 `csPin` |
| CHIP_EN | 22 | `enablePin`，高有效 |
| RESET | 29 | `resetPin`，低有效 |
| INTB | 7 | 可选中断输入，也可直接轮询寄存器 |
| CLKSEL | 1 | 使用内部 2 MHz 时钟时拉低 |

`VDDIO` 推荐范围为 1.5–3.6 V，**5 V Uno/Nano GPIO 不能直接接入这些数字接口**；应使用合适的电平转换。`CHIP_EN` 电平按 AVDD 匹配，不能只根据 VDDIO 判断。示例的 AVR 引脚是 CS=10、EN=9、RESET=8；ESP32 分支为经典 ESP32 DevKit 的 CS=5、EN=27、RESET=26，其他 ESP32 型号需改引脚。

建议接入 CHIP_EN 与 RESET。省略引脚可传 `NNC6521::NoPin`，此时由外部电路管理对应信号；若没有 CHIP_EN 控制，通信失效时库无法保证硬件停止输出。首次验证使用假负载、限流供电和示波器；本库不提供人体使用参数或经过验证的保护系统。

## 最小用法

以下代码仅初始化和配置，输出保持关闭：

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

配置完成后，应用需显式调用 `start(CH1)` 或 `startSynchronized()` 才开始输出。重新配置前调用 `stopAll()`；配置完成后再次显式启动。库不自动恢复输出。

自定义 SPI 引脚/总线（ESP32 示例）：

```cpp
SPI.begin(18, 19, 23, 5); // SCK、MISO、MOSI、CS，按开发板修改
NNC6521::BeginOptions options;
options.initializeSPI = false;
bool ok = chip.begin(options); // chip 必须使用同一个 SPI 实例与 CS
```

另一条总线可通过构造函数第四个参数传入：`NNC6521 chip(cs, en, reset, spiBus)`。共享总线的其他设备应使用 SPI transactions；不要在 ISR 中调用本库，也不要由多个任务同时访问同一芯片。`end()` 不调用共享总线的 `SPI.end()`。

## 功能与接口

| 接口 | 作用 |
| --- | --- |
| `begin([options])` | 初始化引脚/总线，复位（若有 RESET），关闭双通道，寄存器读回检查 |
| `configureWaveform(ch, data, count, config)` | 上传波形与时序；保持关闭；任一通道运行时返回 `Busy` |
| `start(ch)` / `stop(ch)` | 独立通道启停；同步运行中停止任一通道会停止两通道 |
| `startSynchronized()` | 两通道均配置且停止时，通过全局使能寄存器启动 |
| `stopAll()` / `end()` | 关闭全局/局部使能和 IDAC；`end()` 还拉低已连接的 CHIP_EN 并使初始化失效 |
| `setClock(dividerPower, clockOutput)` | 设置 `/2^n`，n=0..7；仅停止时允许；不改变 CLKSEL 引脚 |
| `microsecondsToTicks(us, ticks)` | 依据源时钟和分频换算，四舍五入；溢出返回 false，小时间可能舍入为 0 |
| `configureLeadOff(config)` | 两通道选择、分设高低数字阈值、共享延时和计数、各自 VDAC 阈值和中断 |
| `configureLowVoltage(enabled, threshold, irq)` | 3.0/3.3/3.6/3.9/4.2 V 阈值、LVD 电路和中断 |
| `configureWaveformInterrupt(ch, enabled, addr1, addr2, waveCount)` | 配置采样地址和波形计数中断；停止时调用 |
| `readStatus(status)` | 读取低压、脱落及两通道波形中断原始状态，不自动清除或停机 |
| `clearLeadOffInterrupt()` | 保留中断使能，对清除位执行 0→1→0 |
| `clearLowVoltageInterrupt()` | 仅对低压标志写 1 清除 |
| `clearWaveformInterrupt(ch, first, second)` | 只清选中的 W1C 标志，保留使能 |
| `readRegister(bank, address, value)` | 读取明确列出的寄存器，拒绝保留地址 |
| `writeRegisterUnsafe(bank, address, value)` | 专家级原始写；第一次先停止受管输出，此后绕过位级/幅值检查；须重新 `begin()` 才能调用高层配置/启动 |
| `lastError()` / `errorText(error)` | 返回最近一次非 const 操作的错误；应在调用其他操作前保存/打印 |

完整参数和默认值见 [NNC6521.h](src/NNC6521.h)，地址常量见 [NNC6521Registers.h](src/NNC6521Registers.h)。`stopAll()` 也可用于原始寄存器模式；`isRunning()` 仅代表受管 API 的软件状态，不是硬件反馈。

## 波形、幅值和时间

对称模式：输入 1–128 个 `uint8_t` 样点，正负半周使用同一组数据。

非对称模式：`asymmetric=true`，必须传入 128 个样点；前 64 点为正半周、后 64 点为负半周，点数寄存器写 64。本板使用 CTRL bit6 选择64+64；不另提供手册中定义矛盾的连续128点极性模式，见资料差异说明。

交变/AM 模式：设置 `alternating=true`、`positiveEnabled=true`、`negativeEnabled=false`，保留 `sourceBEnabled=true`，配置非零 `alternatingPeriodTicks` 与可选 `alternatingSilentTicks`；输入数组作为包络。载波周期的实测解释见资料差异说明。

默认源时钟为 2 MHz、分频为 1，因此 1 tick = 0.5 µs。正/负半周点间隔为 1–65535 ticks；死区 0 表示关闭、1–65535 表示启用；静默 0 表示关闭，最大 `0xFFFFFF`；相位偏移 0–65535。配置值是 PCLK 周期数，不是微秒。`setClock()` 会改变已有波形的实际时间，不会重新计算寄存器值。

半周总时长 = 点数 × 该半周点间隔。手册将周期描述为两个半周、死区和静默之和；实际插入死区的位置和时间仍需示波器确认。`phaseDelayTicks` 用于同步启动前的相位设置。使用外部时钟时，硬件设置 CLKSEL/HSE_CLK，并把 `BeginOptions.sourceClockHz` 设为真实源频率（不高于 10 MHz）；该参数只参与换算，不产生外部时钟。

依据手册公式，标称电流：

```text
I_uA = ((sample >> shift) + offset) × gain × 25.5
gain = 1 / 2 / 4 / 8 / 16
```

库检查有效半周的右移/偏移结果不超过 255，并检查标称电流不超过 `maxCurrentMicroamps`（允许 1–100000 µA）。例如 code=40、X1 时标称峰值为 1020 µA。X16、code=255 的公式结果为 104.04 mA，高于芯片宣称的 100 mA，因此拒绝此组合。这个检查不是实际电流限幅或校准，实际误差、负载合规电压和电荷平衡必须实测。支持 0 样点用作零输出间隔，但不承诺低于手册规定范围的非零电流精度。

数组只需在 `configureWaveform()` 调用期间有效。AVR 上传入普通 RAM 数组；不直接支持 `PROGMEM` 指针，需先复制到 RAM。无预置波形 API；可在应用中生成正弦/三角采样数组后上传。

## 检测与错误处理

### 电极脱落标志的含义与限制

`readStatus(status)` 读取芯片状态，`status.electrodeOff()` 返回 `leadOff` 的 bit 0。置位时只能确认芯片报告了脱落事件，未置位也不能证明负载接触正常。请勿将该位作为判断接触状态的唯一依据。0.5.0 修复了低阈值的写入和回读，实测误报仍然存在。

2026-12-14 在同一块板上交换 100 Ω 假负载和空载通道，HV 为 10 V，使用 OTP 电流校准。下表统计两组指定双相脉冲设置下的**带载误报次数 / 测试次数**。每次最长 500 ms，两组的空载对照均为 7/7 次报警。

| 检测设置 | CH1 5 mA | CH2 5 mA | CH1 30 mA | CH2 30 mA |
|---|---:|---:|---:|---:|
| 高检测，VDAC 2，延时 1000 ticks | 0/7 | 6/7 | 0/7 | 0/7 |
| 低检测，低阈值 16，VDAC 0，延时 1200 ticks | 0/7 | 6/7 | 0/7 | 0/7 |

另一次 5 mA 低检测扫描中，低阈值 0、延时 20 ticks 时出现了空载也不报警的情况。以上为单板实验记录，不能推算其他板卡的误报概率或作为通用参数推荐。SR1/SR2 历史记录为 1 Ω，本轮未重测，原因尚未确定。详见[双通道换线复测报告](docs/EXPERIMENT_RESULTS.md)。

**库与示例的职责**　库的 `readStatus()` 不会自动停机或清除标志。ESP32C6Bringup 1.9 在受管输出期间由 `serviceSafety()` 检查报警，触发后通过 `protectionStop()` 停止两路输出、撤销输出许可并上报故障。正常停机保留芯片初始化状态和波形配置，停机失败才进入该路径的关断处理。

### 配置与错误处理

脱落检测参数需要结合实际电流、采样电阻和波形校准。`digitalThreshold` 为共享高阈值，新增 lowThreshold 设置低阈值，`vdac1/2` 为各通道 10 位原始码；库不将它们解释为可靠的物理电流/电压阈值。手册建议自定义脉冲第一个样点置零，并按电流范围选择采样电阻。`LeadOffConfig.channelMask=0` 可关闭两通道的相关模拟检测部分。设置脱落中断时会禁用直接比较器中断，保留 LVD 中断配置。

`readStatus()` 本身不构成持续保护：应用必须轮询，或在 INTB ISR 中只置标志后由主循环读取。INTB 极性需要实测确认；示例采用轮询。库不包含后台任务、硬件看门狗或自动限时关闭。刺激示例在主循环中检查故障，并在约 500 ms 后调用停止；这不能代替独立硬件保护。

普通可读写配置寄存器在写入后读回，不符则执行尽力 SPI 停机、拉低已连接的 CHIP_EN，使状态失效并返回 `ReadbackMismatch`。`begin()` 使用时钟分频寄存器的两种值检查通信，能发现 MISO 固定为 0/1；芯片没有文档化的 ID 寄存器，这不是身份鉴定。读取状态和原始读写没有 CRC/ACK，返回 true 只表示调用执行，不能保证传输正确。波形数据端口的存储阵列读回机制未定义，因此只验证上传地址，不声称验证了存储中的波形内容。

## 示例

所有示例上电均不启动刺激。串口波特率 115200。FullControl 使用独立的行协议，不接受单字符 s/x；其他5个简单示例保持原来的行为。

| 示例 | 行为 |
| --- | --- |
| `FullControl` | 配套 Python GUI，连接后显式初始化、配置和启动；协议与超时控制见专门说明 |
| `ReadStatus` | 初始化并显示状态，始终不启动输出 |
| `BiphasicPulse` | 双相脉冲，发送 `s` 启动约 500 ms，`x` 停止 |
| `AsymmetricWaveform` | 64+64 点、不同幅值和点间隔的正负半周，同上控制 |
| `DualChannelSync` | 双通道全局启动，CH2 设置相位延时，同上控制 |
| `AMEnvelope` | 8 点包络及交变载波，同上控制 |

## 验证与开发

以下命令在源码工程运行；Arduino 安装 ZIP 不包含开发测试脚本。

```powershell
# Windows 主机模拟测试，自动查找 Visual Studio C++ 工具链
powershell -ExecutionPolicy Bypass -File tests/run_host_tests.ps1

# 编译所有示例，不烧录；默认 Arduino Uno
python tools/build_examples.py

# 指定已安装的 PlatformIO 平台和开发板
python tools/build_examples.py --platform espressif32 --board esp32dev

# 生成可导入 Arduino IDE 的 ZIP
python tools/package_library.py
```

Linux/macOS 主机测试也可直接编译：

```sh
c++ -std=c++11 -Wall -Wextra -Werror -Itests/fakes -Isrc src/NNC6521.cpp tests/test_nnc6521.cpp -o /tmp/test_nnc6521
/tmp/test_nnc6521
```

测试范围及编译结果见 [验证记录](docs/VALIDATION.md)。ZIP 包含库源码、示例、Python 上位机、CH5xx 桥接源码和公开说明，不包含厂商 PDF、测试缓存或固件构建文件。
