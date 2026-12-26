# FullControl：Arduino 固件 + Python 上位机

2026-11-29补充：库0.2.2对本板实测修复非对称控制位（W01/W41 bit6）及波形中断读写位差异（写bit0使能，读bit3反馈）。FullControl和C6故障停机现在报告具体原因并附带停机前`fault`快照；C6固件为1.3。

C6新增只读`OTP channel index`命令：通道1/2、索引0..24，仅初始化且输出停止时允许，返回16位工厂原始值。参考工程序列仅使用OTP READ/退出READ命令，不提供烧写或擦除接口。数据未自动应用，须核验批次、重复读取一致性和有效范围；本板CH1开头数据异常。此命令不属于通用FullControl协议。

本例覆盖库当前已实现的 NNC6521 控制接口，并提供寄存器调试入口。它不能通过串口自动测得实际输出电流、波形、脱落灵敏度或高压；这些项目需配合假负载、电源和示波器。逐项覆盖和缺口见[功能覆盖核对](FEATURE_COVERAGE.md)，手册矛盾见[资料差异说明](DATASHEET_NOTES.md)。

## 启动步骤

1. 根据 `PLATFORMS.md` 选择开发板，修改 `examples/FullControl/BoardConfig.h` 的 CS、CHIP_EN、RESET、串口和 SPI 引脚。
2. Arduino IDE 打开 `examples/FullControl/FullControl.ino`，选择板卡并自行编译、上传。CH573/582/583/592 使用 `extras/ch5xx_fullcontrol` 的 SDK 桥接工程。
3. 将芯片输出接到合适假负载，连接串口。固件上电拉低 CHIP_EN，不自动初始化芯片。
4. 安装依赖并启动上位机：

```sh
python -m pip install -r examples/FullControl/pc/requirements.txt
python examples/FullControl/pc/nnc6521_console.py
```

Windows 也可双击 `examples/FullControl/pc/run_console.bat`。需 Python 3.8+、Tkinter 和 pyserial；Linux 若缺 Tkinter，安装发行版对应的 python3-tk。当前交付为可编辑 Python 源码，不是免安装 EXE。

5. 选择串口并点击“连接”。连接仅查询固件身份，不初始化或启用输出。
6. “连接 / 时钟”页点击“初始化芯片”。根据接线设置源时钟参数；该参数不会切换 CLKSEL。
7. 在“检测 / 中断”页按需要配置低压检测；脱落检测参数应先结合实际电路校准。初始化默认不启用这两项检测，不要把界面勾选状态误认为已经发送成功。
8. 在 CH1/CH2 页生成或输入波形、编辑参数，点击“配置 CHx（不启动）”。等待任务完成。
9. 设定输出时长，显式选择 CH1、CH2、同步启动，或独立启动两路。独立启动依次打开两路，不承诺同时起始。
10. 单次输出到期、检测到已配置的故障或心跳超时后，固件关闭芯片。再次输出需重新初始化并上传配置。

红色“停止输出 / END”在串口工作线程中优先处理，取消待执行任务并关闭 CHIP_EN。普通“停止 CHx”保留配置；同步模式中停止任一通道会停止两路。退出或断开会尽力发送 END；电脑崩溃/串口拔出依靠固件 1.5 秒心跳超时。检测、超时和串口收发均为主循环软件机制，不能替代独立硬件保护或应对 MCU 卡死。

## 界面和功能覆盖

| 项目 | 界面 / 操作 | 可验证内容 |
| --- | --- | --- |
| 初始化、复位、结束 | 连接页；红色 END | 读回检查、输出默认关闭、硬件使能脚控制 |
| SPI 频率与读等待 | 连接页 | 协议通信；时序边沿仍需逻辑分析仪 |
| 分频和时钟输出 | 连接页 | CLOCK 寄存器与时间换算；实际引脚需接线测量 |
| 正/负半周、Source B | 各通道页 | 配置、独立启停 |
| 对称 / 非对称 64+64 | 各通道页 | 上传 1..128 或固定 128 点；各半周时序与幅值 |
| 死区、静默、相位延时 | 各通道页 | 16/24 位参数写入与双通道运行 |
| 缩放、偏移、倍率 | 各通道页 | 每半周独立参数、8 位溢出与标称电流上限检查 |
| AM 交变包络 | 预设 AM、各通道页 | 包络、交变周期/间隔；载波定义仍需实测 |
| 电极放电 | 各通道页 | 两个放电标志与 6 位计数配置 |
| 脱落检测 | 检测页 | 通道选择、共享阈值/延时/计数、各通道 VDAC、状态与清除 |
| 低压检测 | 检测页 | 5 个合法阈值、电路和中断使能、状态与清除 |
| 波形中断 | 检测页 | 第一/第二地址、计数、使能及选择性清除 |
| 同步 / 独立双路运行 | 顶部控制栏 | 全局启动或分别使能、通道停止 |
| 原始寄存器 | 寄存器页 | 两个 bank 的合法地址；GUI仅单次写入，不提供多步骤寄存器配置实验 |
| 保存 / 载入配置 | 底部按钮 | JSON 本地文件；载入不会自动发送或输出 |
| 记录 | 底部日志、导出日志 | 命令、响应、失败原因和自动停机事件 |

预览图是**输入样点的标称幅值预览**，横轴按样点绘制，未模拟所有死区、静默或 AM 载波时序；不是实时采样曲线。

“运行寄存器 / 配置自检”会重新初始化、覆盖已有配置，遍历分频、两通道各种波形与倍率、缩放/偏移、放电、检测和中断配置，并检查可读回寄存器。它不包含 START、WRITE 或 RAWARM，结束后 END。可在日志中定位失败的命令；通过不代表波形存储阵列内容读回、实际波形或保护触发已验证。

原始寄存器写必须勾选专家模式。每次“原始写入一次”先进入固定 2 秒窗口，随后写入和读回，窗口到期硬关 CHIP_EN；窗口不会被写命令延长。原始写可能直接启用输出、改变时钟/电源或使读回失败。先排查接线和电平，使用假负载；完成后重新初始化，不将原始状态与高层 API 混用。保留地址始终被库拒绝。

当前GUI每次点击都会重新发送RAWARM；同一原始窗口内再次点击会被固件以`BEGIN required`拒绝。协议本身支持一次RAWARM后连续多条WRITE，但GUI尚无批量入口，因此原始写按钮不能补足未封装功能的完整测试流程。

## 串口协议 v1

Bringup 1.6 还提供 `PININFO`、`PINSET`、`BOOST`，参见[可配置引脚与手动BOOST](C6_PIN_CONFIGURATION.md)。这些命令不适用于固定接线的ModuleBench 1.5。

串口 115200、8N1。请求是 ASCII 行：

```text
请求ID 命令 参数1 参数2 ...\n
```

ID 范围 1..4294967295，命令大写，参数仅十进制无符号 32 位整数；不接受负数、十六进制、溢出或额外参数。最大行长为255字节，不含换行。DATA 每次最多16个样点。上位机单任务串行发送，收到响应后才发下一条。

响应与主动事件为 JSON 行，例如：

```json
{"id":1,"ok":true}
{"id":2,"ok":false,"error":"Apply waveform first"}
{"id":3,"ok":true,"value":64}
{"id":0,"event":"shutdown","reason":"heartbeat_timeout"}
```

`id=0` 保留给事件或无法识别请求ID时的错误。电脑端按ID匹配响应，兼容分片、启动日志和异步事件；超过4096字节的未完成响应会断开连接。普通错误会中止当前任务并发送END，不自动重试输出。

| 命令 | 参数 |
| --- | --- |
| HELLO | 无；返回协议版本、固件版本、128点上限和心跳时限 |
| HB | 无；续期心跳 |
| BEGIN | SPI_Hz 源时钟_Hz 读等待_us 启动等待_ms RESET低电平_ms |
| END | 无；停机、拉低EN、配置失效 |
| CLOCK | 分频指数0..7 软件时钟输出位0/1；HSI_OUT_EN高电平可保持引脚输出 |
| TICKS | 微秒；返回ticks，四舍五入 |
| WRESET | 通道1/2；清空该通道暂存标记、恢复默认配置 |
| WAVE | 通道 后跟下列21项配置参数 |
| DATA | 通道 起始地址 数据0 ... 数据15 |
| APPLY | 通道 点数；全部需要的样点到齐才上传至芯片 |
| START | 模式1=CH1/2=CH2/3=同步/4=独立两路 时长1..30000ms |
| STOP | 0=两路/1=CH1/2=CH2；普通模式保留配置，原始模式执行END |
| STATUS | 无；返回analog/lead/wave1/wave2/running1/running2/applied1/applied2 |
| LEAD | 通道掩码0..3 数字阈值 延时 计数阈值 VDAC1 VDAC2 模式0..2 延时使能 中断使能 |
| LVD | 电路使能 阈值码0..4 中断使能 |
| WIRQ | 通道 中断使能 第一地址 第二地址 计数阈值 |
| CLEAR | `0`清低压；`1`清脱落；`2 通道 清第一0/1 清第二0/1`清波形中断 |
| READ | bank0通用/1波形 地址；返回value |
| RAWARM | 无；停止受管输出、开启固定2秒原始模式窗口 |
| WRITE | bank 地址 值；必须处于原始模式，写后高层配置失效 |

WAVE 的21项顺序（固定为协议 v1）：

```text
asymmetric positiveEnabled negativeEnabled sourceBEnabled
positiveTicks negativeTicks restTicks silentTicks phaseDelayTicks
positiveShift negativeShift positiveOffset negativeOffset
gain maxCurrentMicroamps
alternating alternatingPeriodTicks alternatingSilentTicks
dischargeTicks dischargePositive dischargeNegative
```

修改暂存数组或配置会撤销该通道的“已应用”标志；只有 APPLY 成功后才能 START。所有配置类命令要求输出已停止。开始一次运行后不能再次 START 延长时长；先停止，再决定是否重新运行。自定义点数、偏移溢出、电流上限和模式约束同时由上位机和固件检查，不能仅通过修改 Python 绕过库的检查。

## 软件测试

```sh
python examples/FullControl/pc/nnc6521_console.py --smoke-test
powershell -ExecutionPolicy Bypass -File tests/run_host_tests.ps1
python -m unittest discover -s tests -p test_console.py -v
```

GUI smoke-test 创建控件、遍历全部波形预设，不打开串口。C++模拟测试运行真实FullControl解析器，覆盖参数边界、缺失样点、缓冲溢出恢复、心跳超时、时间上限、故障、原始模式超时及millis回绕。Python集成测试把整套配置自检命令发给该模拟固件并检查响应。它们不替代真实芯片、开发板和串口链路的验证。
