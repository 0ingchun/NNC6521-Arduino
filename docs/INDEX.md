# NNC6521 资料总览

**[最新实验结果 · 2026-12-14 双通道换线复测](EXPERIMENT_RESULTS.md)**　含脱落误报、空载漏报、波形和放电时序对照。

当前版本为 [Arduino 库 0.5.0 和 ESP32C6Bringup 1.9](RELEASE_0.5.0.md)。下方按日期记录的版本号仅供历史对照。硬件实验记录、原厂资料和本地构建产物不随库分发。

- [上位机自动分频与初始化使用说明](AUTO_CLOCK_CONFIGURATION.md) · [2026-12-10验证报告](../hardware/bringup/2026-12-10-auto-clock/REPORT.md)

**2026-12-10 最新入口：[新版电流与波形报告](../hardware/bringup/reports/2026-12-10-current-waveform-v2/REPORT.md) · [可打印HTML](../hardware/bringup/reports/2026-12-10-current-waveform-v2/report.html) · [18张曲线图集](../hardware/bringup/reports/2026-12-10-current-waveform-v2/figures/index.html) · [资料包](../hardware/bringup/reports/2026-12-10-current-waveform-v2.zip)。** 以下旧日期条目保留当时版本；新版实测范围、缺项及精度结论以上述汇总为准。

2026-12-06更新：当前C6固件1.5，新增[正向/反向持续恒流](CONTINUOUS_DC.md)与[验证记录](../hardware/bringup/2026-12-06-continuous-dc/README.md)。库仍为0.3.0，以下日期条目保留各次变更。

更新日期：2026-12-05。软件版本以 [library.properties](../library.properties) 和 [library.json](../library.json) 为准，当前均为0.3.0；ESP32-C6配套固件标识为1.4。新增[厂商校准说明](VENDOR_CALIBRATION.md)和[无输出实板验证](../hardware/bringup/2026-12-05-vendor-calibration/README.md)。历史记录保留当时版本和测试条件。

## 建议阅读顺序

1. [当前状态与测试结论](PROJECT_STATUS.md)：已验证什么、仍有什么问题。
2. [ESP32-C6上位机使用说明](../examples/ESP32C6Bringup/README.md)：本次台架的接线、初始化、配置和输出。
3. [新版电流与波形汇总](../hardware/bringup/reports/2026-12-10-current-waveform-v2/REPORT.md)：10V双向2560组合合并覆盖、15V高码272项续测、小电流与32项主波形；另保留[11月历史全码结论](../hardware/bringup/2026-11-29-ch2-full-code-hv10/224242/REVIEW.md)。
4. [全部台架记录索引](../hardware/bringup/README.md)：按主题定位原始照片、串口日志和条件。

## 手册、接口与实现

| 资料 | 用途 |
|---|---|
| [NNC6521 A/3数据手册](../datasheet/NNC6521_Datasheet_20260325.PDF) | 芯片引脚、寄存器、时序和应用电路 |
| [EVK开发板手册](../datasheet/NNC6521EVKA-DevBoard_Datasheet.pdf) | 开发板及升压参考；不直接替代较新芯片手册 |
| [手册差异与实现依据](DATASHEET_NOTES.md) | 已发现的手册/参考工程/本板实测差异 |
| [当前功能覆盖及早期审计](FEATURE_COVERAGE.md) | 高层库、专家工具和硬件验证的边界 |
| [公共API与默认参数](../src/NNC6521.h) / [寄存器定义](../src/NNC6521Registers.h) | 编程接口的源码依据 |
| [平台支持](PLATFORMS.md) | STM32、nRF、CH32/CH5xx、RP、ESP8266/ESP32等编译代表与接线 |
| [软件验证记录](VALIDATION.md) | 软件测试、目标编译、实物测试分别记录 |

## 软件、配置与运行入口

| 入口 | 说明 |
|---|---|
| [项目README](../README.md) | 安装、最小用法、API概要 |
| [C6固件](../examples/ESP32C6Bringup/ESP32C6Bringup.ino) / [引脚配置](../examples/ESP32C6Bringup/BoardConfig.h) | 当前台架专用 |
| [启动C6上位机](../examples/ESP32C6Bringup/pc/run_console.bat) | Windows双击；使用前释放串口 |
| [C6首次波形操作](../examples/ESP32C6Bringup/FIRST_WAVE.md) | 历史首次控制流程；电气验证看新记录 |
| [系统设置](../examples/ESP32C6Bringup/pc/profiles/system_defaults.json) | 用“导入系统设置”，不等同上传波形 |
| [双相波形](../examples/ESP32C6Bringup/pc/profiles/first_biphasic_waveform.json) | 用通道页“导入波形”，再检查并上传 |
| [恒流测试波形](../examples/ESP32C6Bringup/pc/profiles/constant_positive_2p5mA.json) | 2.5mA是标称设定，不是校准保证 |
| [通用FullControl](../examples/FullControl/FullControl.ino) / [通用控制台说明](TEST_CONSOLE.md) | 与C6专用控制台区分，协议和功能不能混用 |
| [CH5xx桥接源码](../extras/ch5xx_fullcontrol/) | WCH SDK兼容层；不是BLE无线控制实现 |
| [安装包](https://github.com/0ingchun/NNC6521-Arduino/releases/download/v0.5.0/NNC6521-0.5.0.zip) | 在工程根目录运行 `python tools/package_library.py` 生成 |

简单Arduino示例位于 [examples](../examples/)；软件测试位于 [tests](../tests/)；编译和打包工具位于 [tools](../tools/)。具体命令见对应README。

## 原理图与PCB

| 资料 | 说明 |
|---|---|
| [硬件设计说明](../hardware/NNC6521_Module/README.md) | 双板接口、供电、装配、参考依据 |
| [可编辑EDA工程](../hardware/NNC6521_Module/NNC6521_Module.epro2) | 两张原理图及两块PCB |
| [PCB交付说明](../hardware/NNC6521_Module/pcb/README.md) | 升压板60×42mm、芯片板35×32mm，2.54mm板间接口 |
| [接地整理检查](../hardware/NNC6521_Module/pcb/ground_cleanup_summary.json) | 保存的两板DRC均为空；本轮没有连接EDA重新检查 |
| [参考BOM](../hardware/NNC6521_Module/BOM_reference.csv) | 采购前仍需核实料号、耐压和功率 |
| [设计备份](../hardware/NNC6521_Module/backups/) | 修复、拆板、接地调整前的历史版本 |

## 资料保存约定

- 原始照片、串口记录、失败实验及无效档位记录均保留，不按预期线性关系补值。
- 测试目录名是建立日期，不一定覆盖全部运行日期；例如11月29日全码目录继续记录了11月30日补测。
- `summary.json` / `report.json` 表示执行状态；`completed=true`不等于电气性能合格。`RESULTS.md` / `REVIEW.md`提供解释。
- `combined-readings.csv`保留每点来源；合并读数不是一次同时测量。历史高压、不同负载及µA/mA挡不能直接混拟合。
- `tmp/`是工作区，不是最终证据入口；最新诊断工具另有[审计快照](../hardware/bringup/support-scripts-2026-11-30/README.md)。不从归档副本直接运行刺激测试。
