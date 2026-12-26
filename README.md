# NNC6521 Arduino 库

通过 SPI 控制 NNC6521 的两路恒流输出。支持自定义波形、AM 包络、双通道同步、OTP 电流校准和中断读取，附带 Python 图形上位机。

**[下载 Arduino 库 0.5.0](https://github.com/0ingchun/NNC6521-Arduino/releases/download/v0.5.0/NNC6521-0.5.0.zip)** · [A/6 手册 PDF](https://github.com/0ingchun/NNC6521-Arduino/blob/main/reference/NNC6521-A6/NNC6521_A6.pdf) · [最新实验结果](docs/EXPERIMENT_RESULTS.md) · [ESP32-C6 上位机](examples/ESP32C6Bringup/README.md) · [文档目录](docs/INDEX.md)

> [!WARNING]
> **电刺激免责声明**　本项目仅供电子工程开发和电阻假负载测试。严禁将输出连接人体或动物，禁止用于诊断、治疗或康复。示例和台架数据不提供医疗用途的安全保证。改线前请切断高压，使用独立限流和断电措施，勿依赖软件报警作为唯一保护。

![CH2 双相脉冲实测，左图目标 5 mA，右图目标 30 mA](docs/figures/bench-pulses.png)

*CH2 双相脉冲实测 · HV 10 V · 100 Ω 跨接 S2/S3。电流由两端差分电压换算，两图纵轴量程不同。*

**已知限制**　同一台架上，CH2 在 5 mA 下仍可输出双相波形，但两组脱落检测设置各有 6/7 次带载误报。其他设置还出现过空载漏报。详见 [2026-12-14 双通道换线实验](docs/EXPERIMENT_RESULTS.md)。

## 快速开始

1. **安装库**　在 Arduino IDE 选择「项目 → 加载库 → 添加 .ZIP 库」，导入上方安装包。PlatformIO 可将库放入项目的 `lib/NNC6521/`。
2. **选择示例**　ESP32-C6 使用 [ESP32C6Bringup](examples/ESP32C6Bringup/ESP32C6Bringup.ino)。其他开发板可先用 [ReadStatus](examples/ReadStatus/ReadStatus.ino) 检查通信，该示例始终关闭输出。
3. **核对接线**　按下表检查 SPI 和控制引脚，确认电平匹配后烧录。通用示例的 ESP32 默认引脚适用于经典 ESP32，与 C6 不同。

| NNC6521 信号 | 芯片脚号 | ESP32-C6 默认 GPIO | 其他开发板 |
|---|---:|---:|---|
| SCLK / MOSI / MISO | 12 / 9 / 8 | 6 / 7 / 2 | 硬件 SPI 总线 |
| CSn | 11 | 21 | 片选，低有效 |
| CHIP_EN | 22 | 10 | 使能，高有效 |
| RESET | 29 | 15 | 复位，低有效 |
| INTB | 7 | 18 | 可选中断输入，也可轮询 |

VDDIO 推荐范围为 1.5–3.6 V。5 V GPIO 需做电平转换，CHIP_EN 的电平按 AVDD 核对。使用内部时钟时将 CLKSEL 拉低。C6 通用固件默认不分配 BOOST 引脚，详见[引脚配置](docs/C6_PIN_CONFIGURATION.md)。

## ESP32-C6 上位机

安装 Python 3.10+ 和 Tkinter，在解压后的库根目录运行以下命令。Windows 安装依赖后也可双击 [run_console.bat](examples/ESP32C6Bringup/pc/run_console.bat)。

```sh
python -m pip install -r examples/ESP32C6Bringup/pc/requirements.txt
python examples/ESP32C6Bringup/pc/c6_console.py
```

关闭占用串口的监视器，选择串口并连接。在「连接 / 时钟」页初始化芯片，再到「CH1 波形」或「CH2 波形」页配置。**连接、初始化和上传波形都不会启动输出。** 参见[首次配置步骤](examples/ESP32C6Bringup/FIRST_WAVE.md)。

## 示例与资料

| 需求 | 入口 |
|---|---|
| 自己写 Arduino 程序 | [最小示例与 API](docs/ARDUINO_API.md) · [平台与引脚](docs/PLATFORMS.md) |
| 配置波形 | [双相脉冲](examples/BiphasicPulse/BiphasicPulse.ino) · [非对称 64+64](examples/AsymmetricWaveform/AsymmetricWaveform.ino) · [双通道同步](examples/DualChannelSync/DualChannelSync.ino) · [AM 包络](examples/AMEnvelope/AMEnvelope.ino) |
| 选择固件和上位机 | [通用 FullControl](docs/TEST_CONSOLE.md) · [C6 手动验证台](examples/ESP32C6Bringup/README.md) · [C6 模块板](examples/ESP32C6ModuleBench/README.md) |
| 核对精度和功能 | [原始码与 OTP 校准](docs/CURRENT_PIPELINE.md) · [功能覆盖](docs/FEATURE_COVERAGE.md) · [0.5.0 变更](docs/RELEASE_0.5.0.md) |

实物测试主要使用 ESP32-C6。STM32、nRF、CH32、RP2040/RP2350 和 ESP8266 等平台以代表板编译验证为主，CH5xx 使用 WCH SDK 桥接。

## 芯片资料

| 文档 | 内容 | 阅读方式 |
|---|---|---|
| NNC6521 数据手册 A/6 重排版 | 34 页，含引脚、电气规格、寄存器、应用电路与封装图 | [PDF](https://github.com/0ingchun/NNC6521-Arduino/blob/main/reference/NNC6521-A6/NNC6521_A6.pdf) · [Markdown](https://github.com/0ingchun/NNC6521-Arduino/blob/main/reference/NNC6521-A6/NNC6521_A6.md) · [下载离线 HTML](https://github.com/0ingchun/NNC6521-Arduino/raw/refs/heads/main/reference/NNC6521-A6/NNC6521_A6.html) |
| Arduino 开发参考 | 4 页，含 ESP32-C6 接线、时序换算和台架结果 | [PDF](docs/NNC6521_REFERENCE.pdf) · [Markdown](docs/NNC6521_REFERENCE.md) |

两份文档均仅供参考。手册重排版按暖芯迦 A/6 原页次整理，省略修订人姓名和第 34 页末行，保留原厂技术说明与免责声明。完整规格和最新勘误请向 [Nanochap](https://www.nanochap.com/chip_del/id-3.html) 查询。
