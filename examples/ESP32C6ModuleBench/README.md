# ESP32-C6 模块板外设验证固件

此固件适用于固定引脚的模块板，使用外部可调高压电源。请核对本目录的 BoardConfig.h，再用与 ESP32C6Bringup 共用的 Python 上位机连接。参见[恒流配置](../../docs/CONTINUOUS_DC.md)和[校准说明](../../docs/VENDOR_CALIBRATION.md)。

```powershell
python examples/ESP32C6Bringup/pc/c6_console.py
```

当前接线：CHIP_EN=10、CS=21、RESET=15、INTB=18、MOSI=7、SCLK=6、MISO=2；GPIO22保持低电平，GPIO19为WSLED_DI。引脚定义见BoardConfig.h；INFO和BOARDINFO从同一ENABLE_PIN常量返回使能引脚。

上电灯光为白色 RGB(128,128,128)，END只关闭NNC，GPIO22保持低，灯光保持原状态。外部HV由可调电源控制，END不会切断外部电源。

新增板载协议（在 NNC 初始化之前也可使用）：

- `BOARDINFO`：读取能力、灯光输出码和BOOST/CHIP_EN引脚电平；当前variant为c6-module-bench-external-hv、power_source为external、boost_always_on为false。
- `BOARDLED r g b`：设置灯光 RGB，每项 0..255；返回新灯光状态。非法参数仅拒绝命令。
- `BOOSTINFO`：保留旧命令，返回相同板载信息，灯光为当前记录值。

上位机“板载外设 / 电量 / 指示灯”先点击读取板载信息，再应用灯光或关灯。输入亮度按 RGB 码值比例计算；50%白色对应128/128/128，不是光通量标定。连接、编辑数值均不会自动改灯。

IMU、电量能力暂为 false，界面显示未接入，不返回模拟读数。需要补充 IMU 型号/总线/引脚，以及电池 ADC 分压电路或电量计型号；电量百分比还需电池参数。现有 NNC 波形、检测和心跳协议保持 Manual-1.3。

编译（此命令不烧录）：

```powershell
$cli = "$env:LOCALAPPDATA/Programs/Arduino IDE/resources/app/lib/backend/resources/arduino-cli.exe"
& $cli compile --fqbn 'esp32:esp32:esp32c6:CDCOnBoot=cdc,UploadSpeed=115200' --library . --build-path tmp/arduino-build/ESP32C6ModuleBench --jobs 4 examples/ESP32C6ModuleBench
```

本次未烧录、未进行灯光或传感器实测。旧板上固件没有 BOARDINFO/BOARDLED，只更新 Python 不会获得硬件灯光控制能力。

2026-12-02保护更新：电极脱落、低压和普通模式心跳超时仅停止AWG/IDAC并解除输出许可，保留CHIP_EN和波形配置；清除故障后手动启动。停机写入失败、状态读取失败和专家会话超时仍彻底关闭NNC。BOOST和灯光不受保护停机影响。此变更需烧录后才生效，尚未实机验证。
