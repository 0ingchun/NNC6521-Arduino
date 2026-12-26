"""Datasheet A/3 register fields, bounded scripts and manual acceptance checklist."""
from protocol import Request

# A field is (label, least-significant bit, width, largest defined value).
REGISTERS=[]
def reg(bank,address,name,fields=None,note='',experimental=False):
    REGISTERS.append(dict(bank=bank,address=address,name=name,fields=fields or [('值',0,8,255)],note=note,experimental=experimental))
def bit(label,n):return (label,n,1,1)
reg(0,1,'PMU / 休眠 / 模块复位',[bit('脱落模块复位',7),bit('关闭脱落时钟',6),bit('波形模块复位',5),bit('关闭波形时钟',4),bit('唤醒请求',2),bit('休眠',1),bit('PMU使能',0)],'复位位应先置1再清0；休眠/时钟关闭可能中断SPI，使用END或硬件复位恢复。')
reg(0,2,'时钟控制',[bit('时钟输出',3),('分频指数 /2^n',0,3,7)])
reg(0,3,'全局同步使能',[bit('同时启动两路',0)],'输出操作受固件输出锁控制。')
reg(0,0x23,'比较器输出映射2',[bit('选择COMP2',1),bit('输出使能',0)],'A/3修订记录删除输出管脚，但p22保留寄存器；映射未验证。',True)
reg(0,0x30,'脱落检测控制',[bit('CH2 VDAC上电',5),bit('CH1 VDAC上电',4),('检测0双/1高/2低/3双',2,2,3),bit('禁用延时',0)])
reg(0,0x31,'脱落高阈值低8位')
reg(0,0x32,'脱落高阈值高4位',[('高4位',0,4,15)])
reg(0,0x33,'脱落低阈值低字节',experimental=True)
reg(0,0x34,'脱落低阈值高字节',note='低阈值位宽与判定规则待厂商确认。',experimental=True)
for i in range(4):reg(0,0x35+i,f'脱落延时[{8*i+7}:{8*i}]')
reg(0,0x39,'脱落计数阈值')
reg(0,0x3A,'脱落中断',[bit('中断使能',4)],'bit0状态只读；清除使用bit1的0→1→0序列，见脚本模板。')
reg(0,0x40,'HSI / LVD',[bit('内部2MHz使能',1),bit('低压检测使能',0)],'当前CLKSEL接地。关闭HSI可能丢失通信；不得把源频率输入框当作外部时钟。')
for ch in (1,2):reg(0,0x40+ch,f'CH{ch} 模拟单元',[bit('VDAC使能',4),bit('IDAC使能',3),bit('比较器使能',2),bit('检测运放使能',1),bit('驱动放大器使能',0)],'正式启动同时使能IDAC和驱动放大器；输出操作需要解锁。')
reg(0,0x43,'比较器输出映射1',[('映射码13=COMP1',1,4,15),bit('输出使能',0)],'A/3删除了相关输出管脚，此项仅供核查寄存器，不承诺管脚存在。',True)
reg(0,0x44,'低压阈值原始码',[('阈值码0..4（电压映射待确认）',0,3,4)],'厂商2026-12-10在官方板复现3.3V下码0/1不触发、2/3/4触发。实际阈值及迟滞未确认，不按旧电压枚举名称判断。',True)
for ch,base in ((1,0x45),(2,0x47)):
    reg(0,base,f'CH{ch} VDAC低8位')
    reg(0,base+1,f'CH{ch} VDAC / 比较器',[bit('缓冲运放',4),bit('比较对象来自外部',3),bit('斩波运放',2),('VDAC高2位',0,2,3)],'VDAC为原始码；外部比较对象接法需依据具体芯片管脚资料确认。')
reg(0,0x52,'模拟中断使能',[bit('CH2直接比较器中断',2),bit('CH1直接比较器中断',1),bit('低压中断',0)],'启用计数后的脱落中断时，应关闭对应直接比较器中断。')
reg(0,0x53,'模拟中断状态',[bit('低压状态写1清除',0)],'bit2/1分别为CH2/CH1比较器只读状态；不可通过写值制造硬件故障。')
for ch,base in ((1,0),(2,0x40)):
    def w(a,name,fields=None,note='',experimental=False):reg(1,base+a,f'CH{ch} {name}',fields,note,experimental)
    w(0,'波形配置',[bit('禁用正半周',7),bit('多电极必须为1',6),bit('AM交变',4),bit('Source B',3),bit('静默',2),bit('负半周',1),bit('死区',0)])
    w(1,'波形控制/内部预置',[bit('参考AM辅助位[待核验]',7),bit('非对称64+64[本板实测]',6),('0内部正弦/1脉冲/2三角/3自定义',1,2,3),bit('AWG启动',0)],'本板非对称使用bit6：0x47运行、0x46停止；A/3的bit7说明与实物不符。内部预置已被手册修订删除，仍属实验。',True)
    w(2,'样点数量',[('点数0..128',0,8,128)],'常规配置只用1..128；0的实际语义未明确。')
    w(3,'样点写地址',[('地址0..127',0,7,127)])
    w(4,'样点数据',note='波形存储阵列读回机制未定义。')
    for start,count,name in [(5,2,'死区'),(7,3,'静默'),(0xA,2,'正点间隔'),(0xC,2,'负点间隔'),(0x20,2,'相位偏移'),(0x2B,2,'AM周期'),(0x2D,2,'AM间隔')]:
        for i in range(count):w(start+i,f'{name}[{i*8+7}:{i*8}]',note='小端；单位为PCLK ticks。零点间隔仅供手册边界实验。')
    for a,name in ((0x22,'负缩放'),(0x24,'正缩放')):w(a,name,[bit('右移模式',7),('右移次数',0,4,8)],'厂商2026-12-10建议：不缩放写0x80，右移n写0x80|n；0x01为历史上电读回值，禁止使用0x00。高层右移0写0x80。')
    w(0x23,'负偏移');w(0x25,'正偏移')
    w(0x26,'放电',[bit('正放电',7),bit('负放电',6),('放电ticks',0,6,63)],'本板 0x80 无可检出输出。专家原始写不执行常规波形校验。')
    w(0x27,'波形中断计数')
    w(0x28,'波形中断状态/使能',[bit('中断使能',0)],'写bit0使能；本板及厂商板读bit3表现为使能反馈，但正式定义及低位含义仍待确认。bit5/4为第二/第一命中，写bit2/1清除。字段编辑与MASK已做读写转换。')
    w(0x29,'第一中断地址',[('地址',0,8,127)]);w(0x2A,'第二中断地址',[('地址',0,8,127)])
    w(0x31,'电流倍率',[('0=X16/1=X8/2=X4/3=X2/4=X1',4,3,4)],'实际电流必须用仪器测量；原始操作不执行标称幅值限制。')
REGISTERS.sort(key=lambda r:(r['bank'],r['address']))
REGISTER_KEYS={(r['bank'],r['address']) for r in REGISTERS}
assert len(REGISTERS) == len(REGISTER_KEYS)

RECIPES={
 '时钟读写（无输出）':'READ 0 0x02\nWRITE 0 0x02 3\nREAD 0 0x02\nEXPECT 0 0x02 3\nWRITE 0 0x02 0',
 'PMU休眠→唤醒（实验）':'MASK 0 0x01 0x06 0x02\nWAIT 100\nMASK 0 0x01 0x06 0x04\nWAIT 100\nMASK 0 0x01 0x06 0\nREAD 0 0x01',
 '波形模块独立复位':'MASK 0 0x01 0x20 0x20\nWAIT 10\nMASK 0 0x01 0x20 0\nREAD 1 0x01\nREAD 1 0x41',
 '脱落模块独立复位':'MASK 0 0x01 0x80 0x80\nWAIT 10\nMASK 0 0x01 0x80 0\nREAD 0 0x3A',
 '波形模块时钟门控':'MASK 0 0x01 0x10 0x10\nREAD 0 0x01\nWAIT 100\nMASK 0 0x01 0x10 0\nREAD 0 0x01',
 '脱落模块时钟门控':'MASK 0 0x01 0x40 0x40\nREAD 0 0x01\nWAIT 100\nMASK 0 0x01 0x40 0\nREAD 0 0x01',
 '清脱落中断':'MASK 0 0x3A 0x02 0\nMASK 0 0x3A 0x02 2\nMASK 0 0x3A 0x02 0\nREAD 0 0x3A',
 '直接比较器中断使能（不使能IDAC）':'MASK 0 0x3A 0x10 0\nMASK 0 0x52 0x06 0x06\nREAD 0 0x53\nWAIT 100\nIRQ 0',
 '低压原始码0/INTB观察[电压未校准]':'MASK 0 0x40 1 1\nWRITE 0 0x44 0\nMASK 0 0x52 1 1\nWAIT 200\nREAD 0 0x53\nIRQ 0\nWRITE 0 0x53 1',
 '低压原始码4/INTB观察[电压未校准]':'MASK 0 0x40 1 1\nWRITE 0 0x44 4\nMASK 0 0x52 1 1\nWAIT 200\nREAD 0 0x53\nIRQ 0',
}

CHECKLIST=[
 ('SPI与寄存器','连接/时钟；配置自检','读回通过不等于波形实测'),
 ('CHIP_EN与硬件RESET','连接/时钟；硬件复位','复位后重新初始化'),
 ('时钟分频与OSC_OUT','连接/时钟','OSC_OUT需示波器；HSI_OUT_EN当前0Ω接地'),
 ('PMU开关/休眠唤醒','专家寄存器G01；脚本模板','休眠后SPI可能不可用，RESET恢复'),
 ('模块独立复位与时钟门控','专家寄存器G01；脚本模板','分别验证波形模块和脱落模块'),
 ('HSI使能与HSE外部时钟','G40及外部硬件','需要断开0Ω配置、外部时钟源；GUI不产生HSE'),
 ('自定义对称1–128点','CH1/CH2波形页','需假负载和示波器'),
 ('非对称64+64点','CH1/CH2波形页','必须128点；需示波器'),
 ('内部预置波形','专家寄存器W01/W41','手册冲突，仅实验'),
 ('非对称控制位勘误','W01/W41 bit6；高层自动设置','bit6实测为64+64，不能按A/3误用bit7'),
 ('正负半周/Source B','CH1/CH2波形页','观察差分输出'),
 ('正负点间隔/死区/静默','CH1/CH2波形页','时间值为ticks'),
 ('缩放/偏移/倍率/电流','CH1/CH2波形页','上位机显示标称值，不是测量'),
 ('独立启停/双路同步/相位','顶部启动按钮及相位设置','需双通道示波器'),
 ('AM交变周期与包络','AM预设及参数','载波解释需波形实测'),
 ('电极放电','正负放电选项','需观察输出残余电压'),
 ('脱落检测与清除','检测/中断页','当前1Ω；低电流范围按手册换33Ω'),
 ('低压检测与清除','检测/中断页；脚本','需改变AVDD或阈值，不能靠写状态模拟'),
 ('波形地址/计数中断','检测/中断页','需运行波形并观察INTB'),
 ('直接比较器中断','G52/G53；脚本','与计数后脱落中断区分；需模拟激励'),
 ('VDAC/IDAC/运放独立使能','专家寄存器G41/G42','IDAC需要输出解锁'),
 ('VDAC码/缓冲/斩波/比较源','专家寄存器G45–G48','选择外部源需要确认实际管脚'),
 ('INTB边沿与有效极性','INTB监视','ISR计数；无外部测量时间精度保证'),
 ('比较器输出管脚映射','专家寄存器G23/G43','A/3已删除管脚，仅保留争议寄存器实验'),
 ('多芯片级联同步','两个独立上位机实例+外部接线','需要第二芯片；当前单片无法验证跨芯片同步'),
 ('短路检测/自动校准','无受支持接口','A/3删除短路检测；资料未给校准协议，不虚构实现'),
]

def parse_script(text):
    requests=[];wait_ms=0
    argc={'READ':2,'WRITE':3,'MASK':4,'WAIT':1,'EXPECT':3,'IRQ':1}
    for line_no,line in enumerate(text.splitlines(),1):
        parts=line.split('#',1)[0].split()
        if not parts:continue
        cmd=parts[0].upper()
        if cmd not in argc or len(parts)-1!=argc[cmd]:raise ValueError(f'第{line_no}行：只支持READ/WRITE/MASK/WAIT/EXPECT/IRQ及对应参数')
        try:args=tuple(int(x,16) if x.lower().startswith('0x') else int(x,10) for x in parts[1:])
        except ValueError:raise ValueError(f'第{line_no}行：无效整数') from None
        if any(x<0 or x>0xFFFFFFFF for x in args):raise ValueError('只接受无符号32位整数')
        if cmd in ('READ','WRITE','MASK','EXPECT'):
            if args[:2] not in REGISTER_KEYS:raise ValueError(f'第{line_no}行：保留或无效寄存器')
            if any(x>255 for x in args[2:]):raise ValueError('寄存器数据/掩码必须0..255')
        if cmd=='WAIT':
            if args[0]>10000:raise ValueError('单次WAIT最多10000ms')
            wait_ms+=args[0]
        if cmd=='IRQ' and args[0]>1:raise ValueError('IRQ参数仅0读取/1清计数')
        requests.append(Request('READ',args[:2],{'value':args[2]}) if cmd=='EXPECT' else Request(cmd,args))
    if not requests or len(requests)>200:raise ValueError('脚本需要1..200条命令')
    if wait_ms>20000:raise ValueError('脚本总等待不得超过20秒；专家会话上限30秒')
    return requests

def field_value(register,values):
    mask=value=0
    for label,shift,width,maximum in register['fields']:
        v=int(values[label])
        if not 0<=v<=maximum:raise ValueError(f'{label}：范围0..{maximum}')
        mask|=((1<<width)-1)<<shift;value|=v<<shift
    return mask,value
