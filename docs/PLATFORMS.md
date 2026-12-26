# 平台支持与接线

版本 0.2.0 将控制引脚类型扩展为 `NNC6521::Pin`（`uint32_t`），避免 STM32 等平台的扩展编号被截断。省略引脚使用 `NNC6521::NoPin`，不要继续写字面值 `255`；新哨兵值为 `0xFFFFFFFF`。库采用各核心自身的 `SPI_MODE0`、`MSBFIRST`、`SPISettings` 和 transactions，不假设这些宏的数值相同。

## 支持层级

| 系列 / 编译代表 | 使用方式 | 本次验证 |
| --- | --- | --- |
| STM32F103C8 | STM32duino 3.0.0，标准硬件 SPI | FullControl 编译链接通过 |
| nRF52840 | Adafruit nRF52 1.7.0，标准硬件 SPI | FullControl 编译链接通过 |
| nRF51822 | Sandeep Mistry nRF5 0.8.0，标准硬件 SPI | FullControl 编译链接通过 |
| CH32V203C8 | WCH CH32 1.0.4，标准硬件 SPI | FullControl 编译链接通过 |
| RP2040 / RP2350 | Earle Philhower RP2040 核心 6.3.0，Pico / Pico 2 | FullControl 编译链接通过 |
| ESP8266 | ESP8266 核心 3.1.2，NodeMCU ESP-12E | FullControl 编译链接通过 |
| ESP32 | Espressif Arduino 核心，经典 ESP32 | 原有支持；本版编译结果见验证记录 |
| CH582M / CH583M / CH592F | 本工程 WCH SDK 桥接，复用同一份库和 Arduino 测试代码 | FullControl 桥接工程编译链接通过 |
| CH573F | 同一 SDK 桥接，CH57x 分支 | FullControl 桥接工程编译链接通过 |
| AVR Uno | 标准 Arduino SPI | 库及示例可编译；FullControl 的 RAM 余量不足，不推荐使用完整控制台 |

**这些是编译验证，不是接线、电气或实物验证。** 同系列其他型号需确认封装引脚、SPI 路由、内存和所用核心；不能仅凭名称宣称所有 STM32/nRF/CH 型号均已验证。建议 FullControl 使用至少 8 KB RAM 的开发板。nRF52 的 Arduino Mbed 核心、不同厂商的旧 STM32 核心、CH55x 的纯 C/8051 核心不在本次验证范围内。

## 示例默认控制引脚

默认值统一定义于 `src/NNC6521ExamplePins.h`。它们只是示例接线，不能识别实际电路。

| 平台 | CS | CHIP_EN | RESET | SPI 引脚说明 |
| --- | --- | --- | --- | --- |
| STM32F103 / CH32V203 | PA4 | PB0 | PB1 | 通常 SPI1：SCK=PA5、MISO=PA6、MOSI=PA7；以核心 variant 为准 |
| 经典 ESP32 | GPIO5 | GPIO27 | GPIO26 | 默认 SPI；可在 BoardConfig.h 中调用自定义 `SPI.begin(...)` |
| ESP8266 NodeMCU | GPIO4(D2) | GPIO5(D1) | GPIO16(D0) | SCK=GPIO14(D5)、MISO=GPIO12(D6)、MOSI=GPIO13(D7) |
| Pico / Pico 2 | GP17 | GP20 | GP21 | 默认 SPI0：SCK=GP18、MISO=GP16、MOSI=GP19 |
| nRF51 / nRF52 | 逻辑10 | 逻辑9 | 逻辑6 | 必须查开发板逻辑编号映射；不是通用的 P0.10/P0.09/P0.06 |
| AVR | D10 | D9 | D8 | Uno：SCK=D13、MISO=D12、MOSI=D11，需电平转换 |

FullControl 修改 `examples/FullControl/BoardConfig.h`：

```cpp
#define NNC6521_CS_PIN PA4
#define NNC6521_ENABLE_PIN PB0
#define NNC6521_RESET_PIN PB1
#include <NNC6521ExamplePins.h>
```

三项一起覆盖。选择正确的 `CONTROL_SERIAL` 与 `CONTROL_SPI`。STM32/CH32 的默认 `Serial` 常为硬件 UART，若使用 USB 转串口，应连接 MCU 的 UART TX/RX，交叉连接并共地；不要假设插入开发板 USB 就会有测试串口。nRF51 Generic 默认 UART 为逻辑 RX0/TX1。Adafruit nRF52840 与 Pico 通常可使用 USB CDC。

SPI 引脚重映射由各核心负责；例如 STM32duino 支持在 begin 前调用 `setMOSI/setMISO/setSCLK`。参见 [STM32duino SPI API](https://github.com/stm32duino/Arduino_Core_STM32/wiki/API)。CH32 的标准 SPI 接口来自 [WCH Arduino 核心](https://github.com/openwch/arduino_core_ch32)。

所有 MCU 与芯片数字 IO 电压必须兼容；NNC6521 VDDIO 不可直接接受 5 V GPIO。CHIP_EN 还需按 AVDD 匹配电平。控制台要求 CHIP_EN 接入 MCU GPIO。

## CH5xx 蓝牙 SoC

“蓝牙 SoC”是 MCU 型号类别；这里使用 UART 连接电脑，**不新增 BLE 无线协议或 BLE GATT 服务**。

检查的 [ElectronicCats Arduino WCH58x 核心](https://github.com/ElectronicCats/arduino-wch58x)没有完整 SPI 库，其 [wiring.c](https://github.com/ElectronicCats/arduino-wch58x/blob/main/cores/arduino/wiring.c) 中 `millis()/micros()` 返回固定零。因此不能用该核心直接运行依赖超时保护的 FullControl。

本工程提供 `extras/ch5xx_fullcontrol/`：

- 基于 WCH 的 CH57x/CH58x/CH59x SDK，提供项目局部的 Arduino GPIO、Serial、计时与 SPI 兼容层。
- 直接编译 `src/NNC6521.cpp`，并包含同一个 `FullControl.ino`；没有复制另一套芯片寄存器驱动。
- SysTick 作为持续运行的 64 位计数器，实现真实 `millis()` 和延时；当前工程独占 SysTick。不要直接与使用相同定时资源的 BLE/RTOS 系统合并。
- SPI 使用 Mode0 / MSB-first 的软件实现；上限约 500 kHz，GPIO/计时开销会进一步降低实际速率。`spiHz` 是上限请求，不保证达到该速度；不宣称支持 16 MHz 软件 SPI。
- UART1 115200，RX=PA8、TX=PA9。电脑通过 3.3 V USB 转串口连接。无 USB CDC 和 BLE 依赖。

桥接引脚编码 `0..31=PA0..PA31`、`32..63=PB0..PB31`，只允许使用芯片实际封装引出的脚：

| NNC6521 信号 | 桥接默认引脚 |
| --- | --- |
| CS | PA4（4） |
| CHIP_EN | PA5（5） |
| RESET | PA6（6） |
| SCLK | PB2（34） |
| MISO | PB0（32） |
| MOSI | PB3（35） |

控制脚通过 `platformio.ini` 的三个宏修改；SPI 引脚通过 `bridge/SPI.h` 的构造默认值或 `src/bridge.cpp` 的 `SPI` 实例修改。

```sh
pio run --project-dir extras/ch5xx_fullcontrol -e ch582
pio run --project-dir extras/ch5xx_fullcontrol -e ch583
pio run --project-dir extras/ch5xx_fullcontrol -e ch592
pio run --project-dir extras/ch5xx_fullcontrol -e ch573
```

这些命令仅编译。本工程是专用测试桥接，不是可安装进 Arduino IDE 的完整 CH5xx board core。其他 CH57/58/59 型号需核对 SDK、启动代码、内存、封装及引脚；不要将此支持范围延伸到 CH55x/CH56x 或所有以 CH5 开头的器件。

## 可复现编译

安装对应 Arduino board core 后，在源码工程运行：

```sh
python tools/build_arduino.py --family stm32
python tools/build_arduino.py --family nrf52
python tools/build_arduino.py --family nrf5
python tools/build_arduino.py --family ch32
python tools/build_arduino.py --family rp2040
python tools/build_arduino.py --family rp2350
python tools/build_arduino.py --family esp8266
```

默认编译 FullControl。可加 `--example ReadStatus` 或 `--all-examples`。脚本不会安装核心或烧录板子。

本机 RP 核心随包 Python 报 `No module named 'encodings'`，本次通过 `--host-python` 将三个构建 hook 切换到已可用的主机 Python 后编译成功。该选项仅修改当前编译命令，不改系统或已安装核心；正常环境无需使用。
