# NNC6521 文档目录

[项目首页](../README.md) · [开发参考 PDF](NNC6521_REFERENCE.pdf) · [最新实验结果](EXPERIMENT_RESULTS.md)

## 芯片手册

NNC6521 中文数据手册 A/6 重排版，共 34 页，仅供参考。可[查看 PDF](https://github.com/0ingchun/NNC6521-Arduino/blob/main/reference/NNC6521-A6/NNC6521_A6.pdf)、[在线阅读 Markdown](https://github.com/0ingchun/NNC6521-Arduino/blob/main/reference/NNC6521-A6/NNC6521_A6.md) 或[下载离线 HTML](https://github.com/0ingchun/NNC6521-Arduino/raw/refs/heads/main/reference/NNC6521-A6/NNC6521_A6.html)。离线版内嵌插图，下载后用浏览器打开。

## 接线与编程

- [NNC6521 开发参考](NNC6521_REFERENCE.md)　引脚、电源、时钟、样点和常用寄存器。依据 A/6 资料整理，仅供参考。
- [平台与引脚](PLATFORMS.md)　各开发板的编译范围和 CH5xx 桥接方式。
- [Arduino API](ARDUINO_API.md)　最小配置、SPI 共享、启停、状态读取和错误处理。
- [功能覆盖](FEATURE_COVERAGE.md)　区分库接口、寄存器访问和待验证功能。

## 上位机与实验

| 入口 | 适用范围 |
|---|---|
| [FullControl](TEST_CONSOLE.md) | 通用 Arduino 固件、Python 上位机和串口协议 |
| [ESP32C6Bringup](../examples/ESP32C6Bringup/README.md) | C6 手动验证台与[第一组双相脉冲](../examples/ESP32C6Bringup/FIRST_WAVE.md) |
| [ESP32C6ModuleBench](../examples/ESP32C6ModuleBench/README.md) | 带外设的模块板固件 |
| [引脚和 BOOST](C6_PIN_CONFIGURATION.md) · [自动时钟配置](AUTO_CLOCK_CONFIGURATION.md) | 引脚分配、分频选择和初始化 |
| [恒流模式](CONTINUOUS_DC.md) · [电流换算](CURRENT_PIPELINE.md) | 正反向恒流、原始码与校准模型 |
| [厂商校准](VENDOR_CALIBRATION.md) | OTP 读取、模拟修调和系数处理 |

## 结果与版本

- [双通道换线实验](EXPERIMENT_RESULTS.md)　2026-12-14 的脱落检测、双相波形与放电时序。
- [0.5.0 变更](RELEASE_0.5.0.md) · [历次台架结论](PROJECT_STATUS.md) · [编译与测试](VALIDATION.md)
- [资料差异](DATASHEET_NOTES.md) · [应用笔记核对](APPLICATION_NOTES_REVIEW.md) · [原厂产品页](https://www.nanochap.com/chip_del/id-3.html)

历史记录中的版本、接线和实测数值仅适用于对应实验。仓库只收录手册重排版，未收录原厂资料包和原始采集文件。
