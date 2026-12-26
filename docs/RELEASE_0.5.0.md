# NNC6521 0.5.0 · ESP32C6Bringup 1.9

2026-12-14。本版本修复脱落检测低阈值写入路径，拦截新片两路均未观测到输出的放电配置。仅在电阻台架使用。寄存器回读正确不代表电极保护经过验证。

## 如何升级

用 Arduino IDE 安装 0.5.0 ZIP，重新编译 ESP32C6Bringup，并使用随包的 [Python 上位机](../examples/ESP32C6Bringup/pc/c6_console.py)。旧程序的固件版本白名单不认识 1.9。通用 C6 构建默认 CHIP_EN 为 GPIO10，BOOST 未分配。1.9 不会自动启动波形或改变板上的采样电阻。

## 脱落检测

| checkMode | G31/G32 高阈值 | G33/G34 低阈值 |
|---|---|---|
| 0 双检测 | digitalThreshold | 显式 lowThreshold，省略用 16 |
| 1 高检测 | digitalThreshold | 写 0，与厂商例程一致 |
| 2 低检测 | digitalThreshold | 显式 lowThreshold，省略沿用 digitalThreshold |

每组阈值在两通道间共享，低字节在前。两组都写入并逐字节回读，失败走原有回读异常停机路径。lowThreshold 默认为 -1，表示按表选取默认值。显式值接受 0–4095，这是软件实验范围。G33/G34 的完整位宽、物理含义与检测方向仍待厂商确认。低阈值不要套用高阈值的电流换算公式。

以下为停机状态下的寄存器验证示例。前提是 chip 已初始化。示例不启动波形。

```cpp
NNC6521::LeadOffConfig lod;
lod.channelMask = 1;
lod.checkMode = 2;
lod.digitalThreshold = 160;
lod.lowThreshold = 291;  // 0x0123, for register readback only
lod.delayTicks = 20;
lod.countThreshold = 2;
if (!chip.configureLeadOff(lod)) return;
uint8_t lo, hi;
if (!chip.readRegister(NNC6521::Bank::General, 0x33, lo) ||
    !chip.readRegister(NNC6521::Bank::General, 0x34, hi) ||
    lo != 0x23 || hi != 0x01) return;
lod.channelMask = 0;
if (!chip.configureLeadOff(lod)) return;
```

- C++ 保留 checkMode 默认 0。C6 上位机新建配置默认高检测，通道掩码为 0。旧文件保留原模式，缺少 low 时，模式 2 使用原阈值，其余模式填入 16。导入只修改界面。
- 串口 LEAD 仍接受原 9 个参数。第 10 个可选参数为显式低阈值，例如 `LEAD 1 160 20 2 4 4 2 1 1 291`，实际串口帧还需在前面加请求 ID。C6 GUI 根据 HELLO 的 lead_low 字段决定是否发送第 10 个参数。连接 1.3–1.8 时只允许显式配置高检测或关闭检测，快照略过低阈值地址。
- C6 动态高阈值默认按较小的参与峰值乘 32 向下取整，峰值单位为 mA。旧配置保留自身来源。仅低检测时须关闭动态阈值。双检测时低阈值仍由用户手填。
- SR1/SR2 是板上采样电阻，和跨输出的假负载不同。上位机会根据 AN006 提示核对实装值。1–40 mA 对应 33 Ω，40–100 mA 对应 1 Ω，两档在 40 mA 重叠。不能根据界面选项推断硬件已更换。

## 放电与中断

受管波形路径在写硬件前拒绝 W26/W66 = 0x80，即仅正相放电且时长为零。关闭放电仍写 0，保留 0x40、0xC0 等可测配置。W22/W24 等缩放寄存器的 0x80 仍表示不缩放。专家原始写绕过常规波形校验。

上位机对普通双相波形另列新片台架经验值。设放电计数为 N，仅正相约增加 N ticks，仅负相约增加 N+64，双相约增加 2×(N+64)。不修改静默时间、自动分频或实际下发参数。该估计没有厂商时序保证。

中断使能仍由驱动保存，清除时只按指定标志构造写值。保留故障停机、心跳超时和输出许可检查。本版没有改动 OTP 内容或校准公式。
