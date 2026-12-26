# 厂商初始化与电流校准（2026-12-05）

2026-12-10补充：[直接编译厂商原版驱动的实板对照](../hardware/bringup/2026-12-10-platform-completion/vendor-source-compare/REPORT.md)已完成。HV15V、100Ω在S2/S3，两套流程得到相同默认修调和50个系数；60/80mA双相平台电流在本次示波器分辨率下基本一致。初始化后不插入额外OTP/寄存器读数的严格组也如此。尚无证据支持仅靠改为厂商系数填补或截顶就能改善当前精度；两种异常分支本次没有触发。

当前库版本 0.4.0，C6 手动固件 1.7。新增[统一电流路径、显式兼容回退/截顶及预计算](CURRENT_PIPELINE.md)。依据本工程收到的 A/6 资料和 V2.0.3 资料包中的驱动 2.5.0；[厂商回复](../datasheet/vendor-reply-2026-12-05/reply.txt)、[早期实板验证](../hardware/bringup/2026-12-05-vendor-calibration/README.md)。

后续[扩展测试](../hardware/bringup/2026-12-05-vendor-calibration/EXTENDED_TESTS.md)发现修调快照不一致，待冷启动与电源测量复核；本板整数1mA步进的可配置目标到CH1 99mA、CH2 96mA，更高目标被原始码名义上限拒绝。这不是实测最大电流。

2026-12-09更新：校准配置增加 `configureCalibratedWaveform()`，按OTP模型检查目标电流；不再把校准后的码值套入25.5µA原始码上限。普通原始码接口保持原有限制。上述2026-12-05的拒绝边界属于旧实现及当时那块板，不能当作芯片极限。[100mA拒绝原因与修复](../hardware/bringup/2026-12-09-hv15-100ohm/target-100ma-config/README.md)。

## 使用方式

2026-12-05模块板使用EN=14、BOOST=22、LED=19。当前 `ESP32C6ModuleBench` 已改为外部HV供电测试台：EN=10、GPIO22保持低、LED=19；通用 `ESP32C6Bringup` 的 EN=10。烧录前按对应 `BoardConfig.h` 核对实物。两者都使用下面的上位机：

```powershell
python examples/ESP32C6Bringup/pc/c6_console.py
```

连接后初始化芯片，在 CH1/CH2 页面设置形状，点击 **校准电流配置…**，输入目标峰值 µA。该操作读取校准状态，使用出厂系数转换并上传实际样点、倍率，不启动输出。目标范围 1000–100000µA，仍须满足界面电流上限；正负右移和偏移须为零。返回的实际码值会替换当前数组，启动前的“参数是否改动”检查仍有效。

**1.7起，普通“配置 CH…”按页面选择的电流模式上传；按物理量调整幅度会保留目标峰值并选择出厂系数路径。** 直接编辑原始码的默认模式仍为25.5µA名义换算，旧 `current_test.py` 的原始码诊断语义不变。按系数上传成功后，图中电流按固件回读系数计算，明确标注模型、非实测；上传前显示待换算目标。

按系数上传后动态脱落阈值采用实际上传码乘本次系数的模型峰值；修改数组后须重新配置。导出波形保存数组、电流目标及策略，不携带本次板上校准身份；导入后须重新配置，由当前板换算。

## Arduino 接口

`begin()` 自动执行：关闭输出 → SPI 读回检查 → OTP 布局探测 → 模拟修调装载 → 重新读取两路各 25 个校准点。读取要求 VPP=1.8V，只读 OTP、只写易失寄存器，不烧写 OTP。

```cpp
// chip 已构造并成功 begin()；以下仅配置，不启动。
const uint8_t shape[] = {0, 255};
uint8_t codes[2];
NNC6521::WaveformConfig cfg;
uint16_t coefficientNa;
cfg.maxCurrentMicroamps = 100000; // 此校准接口使用OTP电流模型；不是硬件限流
if (chip.configureCalibratedWaveform(NNC6521::Channel::CH1, shape, 2,
                                     5000, cfg, codes, coefficientNa)) {
  // 配置成功；codes、cfg.gain和coefficientNa可用于显示。输出仍关闭。
}
```

`calibrationInfo()` 提供布局、各通道有效标志、修调来源和六个修调值。`readCalibrationPoint()` 按识别出的布局读点。`makeCalibratedSamples()` 将整个数组按其最大值归一化，用完整波形的目标峰值选择一个分段系数，整条波形共用倍率。双相及非对称均传入非负幅值，极性由 AWG 控制。

2026-12-10已实测区分这两类数据：当前板两路电流系数有效，但模拟Trim副本全零，初始化采用默认值。其中时钟默认64对应约2.178281MHz；临时改82并执行影子装载后约1.997082MHz。只写数据寄存器不装载不会改变频率。实验结束已恢复默认64，正式库没有自动套用单板实测修调码。见[OTP与时钟修调报告](../hardware/bringup/2026-12-10-platform-completion/OSC_TRIM_OTP_REPORT.md)。

无效或不稳定 OTP 不会被称为“已校准”；初始化仍可使用厂商默认修调进行原始码诊断，但校准接口拒绝执行。无法用 12 位有效码表示的目标也会拒绝，不会静默截顶。`configureCalibratedWaveform()` 检查目标及生成码值的OTP模型电流不超过配置上限，禁止移位/偏移；它不启动输出。普通 `configureWaveform()` 仍限制25.5µA名义值不超过100mA。只调用 `makeCalibratedSamples()` 后再走普通原始码配置，仍可能遭遇这两个模型的上限差异。

修调优先级为：通过校验的新布局 OTP 副本 → 已由硬件装载的修调 → 厂商标称默认值。副本验证还检查三次读取稳定性、字段位宽和原始区位包含关系。两种布局同时有效时按厂商选择新布局，同时报告 ambiguous。

## 串口新增命令

每行前置请求编号，沿用现有协议：

- `CALINFO`：布局 0未知/1旧/2新；trim_source 0无/1默认/2硬件/3OTP副本；valid1/valid2。
- `CALAPPLY channel count peak_ua`：先用 WRESET/WAVE/DATA 暂存形状，最后用本命令替代 APPLY。返回 coefficient_na、gain、samples。不会 ARM 或 START。

普通参数拒绝仍保留芯片初始化状态，不触发 HOST END；本通道失败的配置不会被标为可启动。

## 此次修正与验证边界

- SPI 读等待默认改为 0µs，事务中的 CS 时序和时钟间隔仍保留；厂商勘误的 t6 为 62ns。
- 波形中断按写入使能状态清 W1C，不把读到的位重新当成使能写回；地址限定 0–127。自检和默认配置已同步。
- 保留本板此前验证的“无右移写1”和非对称 bit6，厂商尚未解决这两项手册冲突。
- 规格电流为 1–100mA；零码和小于 1mA 的精度不在厂商保证范围内。
- 36V 空载下本轮只验证初始化/配置。模拟修调的电气效果、电流误差、127→128 回落、LVD 电压和脱落触发均未重新测量。
- 真正输出前须按负载电压调整 HV；厂商要求 HVDD 与负载电压之差不超过 10V。不能直接用本轮 36V 空载条件进行小电阻、大压差的持续电流测试。
