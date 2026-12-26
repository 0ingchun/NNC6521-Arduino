# 软件验证记录

2026-12-05：库0.3.0/C6固件1.4，C++主机套件和131项Python测试通过，COM59模块板编译、烧录校验及36组校准配置+204条无输出自检通过。详见[验证记录](../hardware/bringup/2026-12-05-vendor-calibration/README.md)。本轮没有刺激输出或模拟电流测量。

最新资料整理：2026-11-30；当前库0.2.2 / C6固件1.3。0.2.2的软件回归、目标编译与烧录记录见[台架修复报告](../hardware/bringup/2026-11-29-camera-bench/RESULTS.md)，后续实物结果见[当前状态](PROJECT_STATUS.md)及[台架索引](../hardware/bringup/README.md)。本轮仅检查文档、版本及链接，没有重新运行历史测试或重新编译。

下文为2026-11-10的0.2.0历史验证，版本和测试数量只代表当时结果。

## 0.2.0 主机与上位机验证

- 驱动原有5组测试通过，新增大于255的引脚编号完整保留检查。
- 实际 FullControl 解析器通过参数范围、样点暂存、独立双路启停、行溢出恢复、心跳超时、运行时限、故障停机、原始模式窗口和32位millis回绕测试。
- CH5xx 软件SPI通过MSB优先、Mode0采样边沿、返回字节、时钟空闲电平和延时请求测试。
- Python 5项测试通过，覆盖分片接收、事件交织、过期ID、错误、超时、过长响应、波形参数/帧长度、自检无输出命令，以及与真实C++解析器的204条配置自检端到端交互。
- Tkinter界面构造和全部波形预设 smoke-test 通过，未打开串口。Windows界面自动截图工具返回 `Computer Use native pipe is unavailable`，重试仍无法连接，因此**未完成截图视觉验收**。

这些测试使用模拟Arduino/SPI，不包含任何真实NNC6521、USB串口或开发板操作。软件定时不能证明MCU故障时的硬件安全性。

## 0.2.0 FullControl 目标编译

通过安装的真实核心编译和链接，没有烧录。默认例程包含库的全部高层API、状态读取及原始寄存器接口。

| 目标 | 核心 / 环境 | Flash或代码字节 | 静态 RAM 字节 |
| --- | --- | ---: | ---: |
| STM32F103C8 | STM32duino 3.0.0 | 25132 | 2076 |
| nRF52840 Feather | Adafruit nRF52 1.7.0 | 66272 | 9464 |
| Generic nRF51822 | Sandeep Mistry nRF5 0.8.0 | 18324 | 核心未报告 |
| CH32V203C8 | WCH CH32 1.0.4 | 22236 | 1780 |
| RP2040 Pico | Earle Philhower 6.3.0 | 67552 | 10044 |
| RP2350 Pico 2 | Earle Philhower 6.3.0 | 64756 | 10796 |
| ESP8266 NodeMCU | ESP8266 3.1.2 | 247576（IROM） | 此处不汇总 |
| ESP32 Dev Module | Espressif 3.3.12 | 286524 | 22908 |
| AVR Uno | Arduino AVR 1.8.8 | 15406 | 1657 |
| CH573F | WCH SDK桥接 | 13552 | 828 |
| CH582M | WCH SDK桥接 | 13672 | 1348 |
| CH583M | WCH SDK桥接 | 13672 | 1348 |
| CH592F | WCH SDK桥接 | 13564 | 1340 |

AVR Uno的FullControl只剩391字节静态RAM余量，未计入解析器和库调用栈。该结果仅表示能编译，不推荐在Uno运行完整控制台；建议至少8KB RAM。普通小型示例不受此限制。

RP核心自带Python缺失encodings，通过构建脚本的 `--host-python` 覆盖三个Python hook后成功；未修改已安装核心。CH5xx使用Community-PIO-CH32V平台1.1.0（100e1c1）、WCH NoneOS SDK 2.30000.0（4fcf972）和RISC-V GCC 12.2.0。CH573使用该SDK对应的SysTick控制位与寄存器布局。SDK I2C/LSI校准源码有既有编译警告，这些模块未被测试固件调用；nRF51旧工具链有链接段对齐警告。不能将编译成功解释为完整BSP或BLE栈验证。

## 0.1.0 历史验证记录

下列记录针对初版5个小型示例，保留原始工具链和尺寸数据，不与本版FullControl混算。

## 主机模拟测试

命令：`powershell -ExecutionPolicy Bypass -File tests/run_host_tests.ps1`。

使用 Visual Studio 2022 MSVC，以 `/W4 /WX` 编译库源码和模拟 Arduino/SPI 环境，5 组测试通过：

- SPI 两个寄存器 bank、地址/CMD顺序、读3字节/写4字节、padding、CS与读等待；固定0/FF返回的初始化失败。
- 未配置禁止启动、配置后保持关闭、独立/同步启停、运行中禁止配置、原始写后状态失效。
- 点数与非对称长度、大小端、128点上传、幅值溢出、100mA标称上限、缩放、AM、时钟转换溢出。
- 12位阈值、32位延时、10位VDAC、保留LVD使能、脱落清除边沿、W1C选择性清除。
- 配置/启动读回不一致时关闭全局/局部使能、关闭IDAC、拉低CHIP_EN并使初始化失效。

模拟器验证的是库输出的数据和软件状态机。模拟器不是厂商模型，不能证明芯片内部时序或电流输出正确。波形存储内容通过模拟器检查写入序列，真实芯片的阵列读回未实现。

## 目标平台编译

Arduino Uno（ATmega328P）：PlatformIO Atmel AVR 5.1.0、framework-arduino-avr 5.2.0、AVR GCC 7.3.0。5个示例全部编译和链接成功：

| 示例 | Flash 字节 | 静态 RAM 字节 |
| --- | ---: | ---: |
| AMEnvelope | 5088 | 416 |
| AsymmetricWaveform | 5132 | 408 |
| BiphasicPulse | 4986 | 408 |
| DualChannelSync | 6110 | 442 |
| ReadStatus | 4122 | 407 |

静态RAM统计不包含局部数组和运行时栈，非对称示例另有128字节局部采样数组。

经典 ESP32 Dev Module（`esp32dev`）：本机 Espressif32 平台2025.11.31、Tasmota Arduino ESP32框架3.3.4+sha.5af23d27、Xtensa GCC 15.1.0。5个示例全部编译和链接成功，生成 `.bin`：

| 示例 | Flash 字节 | 静态 RAM 字节 |
| --- | ---: | ---: |
| AMEnvelope | 146843 | 15504 |
| AsymmetricWaveform | 146887 | 15504 |
| BiphasicPulse | 146771 | 15504 |
| DualChannelSync | 147463 | 15504 |
| ReadStatus | 145967 | 15496 |

检查使用了本机已安装的Espressif32平台路径。PlatformIO在首次构建时重新安装了同版本Arduino框架包；后续全部正常完成。构建过程有终端编码导致附加metrics无法显示的提示，但标准Flash/RAM统计、链接和固件镜像生成成功。这一结果不代表所有Arduino ESP32核心版本、ESP32变体或引脚组合均已验证。

## 尚未验证

没有烧录开发板，没有开启实际刺激，没有进行真人或动物测试。尚未验证 SPI 电气时序、实际波形/电流、同步相位、AM载波定义、脱落检测灵敏度、低压触发、INTB极性、长时间运行或故障时硬件输出状态。相关手册疑点见 `DATASHEET_NOTES.md`。
