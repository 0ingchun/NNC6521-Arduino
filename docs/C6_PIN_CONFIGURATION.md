# ESP32C6Bringup 引脚配置与手动 BOOST

Bringup 固件 **1.6** 与 `examples/ESP32C6Bringup/pc/c6_console.py` 配套使用。ModuleBench 1.5 仍采用固定引脚；连接旧固件时，新页面显示不支持，不发送新命令。库版本仍为0.3.0。

## 操作

1. 烧录 `examples/ESP32C6Bringup`，然后运行 `python examples/ESP32C6Bringup/pc/c6_console.py`。
2. 连接串口，进入 **引脚 / BOOST**。连接只自动读取引脚，不初始化、不启动刺激、不打开 BOOST。
3. 选择 CSN、INTB、RESETN、CHIP_EN、MOSI、SCLK、MISO 和 BOOST_EN。填写的是 **GPIO 编号**。BOOST可选“不使用”。
4. 点击 **应用引脚配置**。实际发生改变时，旧 BOOST 置低，SPI与中断改绑到新引脚，芯片初始化及上传状态清除；随后在连接页重新初始化、重新配置波形。完全相同的配置是无操作，保留现状。
5. 点击 **开启 BOOST** 拉高已应用的 BOOST_EN，点击 **关闭 BOOST** 拉低。开 BOOST 不启动刺激；关 BOOST 时若刺激正在运行，先停止双路输出并保留初始化和波形配置。

默认接线：CSN=21，INTB=18，RESETN=15，CHIP_EN=10，MOSI=7，SCLK=6，MISO=2；BOOST=不使用。若你的 BOOST_EN 接 GPIO22，选择22并应用，再手动开启。仅支持高电平有效的升压使能。

当前COM57实板烧录使用编译参数 `compiler.cpp.extra_flags=-DNNC6521_C6_DEFAULT_BOOST_PIN=22`，启动时主动将GPIO22拉低，适配仍由外部电源供HV的当前平台。它复位后恢复BOOST=22且关闭，通用源码默认仍为“不使用”；运行中同样可切换为“不使用”。

系统设置导出保存引脚选择，导入仅填表，不写硬件，也不保存或恢复“开启BOOST”的状态。引脚选择不写入ESP32 Flash，复位后恢复 `BoardConfig.h` 默认值。重启上位机后可先导入系统设置，再连接、核对并应用。

## 状态与操作边界

- 固件读回显示实际引脚和BOOST使能状态，未应用的选项不会冒充硬件状态。BOOST状态不代表HV实测电压。
- 同一GPIO不能分配给两个信号。USB 12/13、UART0 16/17及Flash 24–30不在本测试固件允许列表内，避免重新分配通信/存储引脚。
- GPIO4/5/8/9/15为启动配置脚；GPIO是否引出、是否已接板载LED或其他电路，还需按实际开发板确认。封装差异可使某些GPIO未引出。参考[Espressif GPIO说明](https://docs.espressif.com/projects/esp-idf/en/v5.5.5/esp32c6/api-reference/peripherals/gpio.html)及[UART0默认引脚说明](https://docs.espressif.com/projects/esp-hardware-design-guidelines/en/latest/esp32c6/schematic-checklist.html)；保留上述引脚是本固件的选择限制。
- 更换引脚要求刺激已停止、专家会话已结束。无效输入在改硬件之前被拒绝，不触发END，也不清除已有初始化。
- 普通停止刺激和普通故障停止不改变手动BOOST状态。显式END、硬件复位命令、更换引脚、上位机正常断开以及心跳超时关闭BOOST；心跳超时约1.5秒。重新连接或恢复心跳不会自动开启。
- 切换掉的旧BOOST GPIO若未被重新分配，保持低输出，避免立即悬空。选择“不使用”时不控制任何新BOOST引脚；MCU硬复位/掉电期间GPIO不受软件控制，实际升压使能的默认关闭状态需要电路下拉保证。

## 串口接口

协议仍为1，每行保留请求编号。HELLO增加 `pin_config:true`。

```text
1 PININFO
2 PINSET 21 18 15 10 7 6 2 22
3 BOOST 1
4 BOOST 0
```

`PINSET` 参数顺序：`cs intb reset en mosi sclk miso boost`，BOOST=255表示不使用。返回 `pin_config_version:1`、`pins`、`changed`、`boost_enabled`、`boost_level` 和芯片运行状态。`INFO`中的引脚也改为真实运行配置。`boost_level=-1`表示没有分配BOOST引脚。

## 验证范围

已增加固件仿真回归和上位机操作测试，覆盖：重复/保留引脚拒绝、不重置的错误处理、SPI改绑、相同配置不重置、旧BOOST置低、未初始化时手动开关、运行时关闭BOOST保留配置、心跳关闭、系统设置导入导出、旧固件兼容。

2026-12-10完成[COM57烧录及实板验证](../hardware/bringup/2026-12-09-pin-config/20261209-235221/README.md)：12次BOOST选择切换及重新初始化、204条无刺激配置自检、两路五种波形校准配置、11项真实上位机联机流程通过。联机发现的部分状态回复显示异常已修复并重测。

按用户要求全程未拉高GPIO22、未启动刺激；实际升压、电流波形和更换其他NNC6521物理接线未在本轮测量。最终GPIO22回读低，EN=0，双路输出关闭。

当前实板构建产物：`tmp/arduino-build/esp32c6/ESP32C6Bringup-boost22/`；通用默认构建产物：`tmp/arduino-build/esp32c6/ESP32C6Bringup/`。准确烧录命令及二进制哈希见实板验证记录。
