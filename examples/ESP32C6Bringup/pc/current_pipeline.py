"""One physical-current upload model shared by waveform and DC controls."""
from decimal import Decimal, InvalidOperation
from protocol import Request, upload_requests

RAW='原始码（标称）'
FACTORY='出厂系数'
COMPAT='兼容回退（明确标记）'
MODES=(RAW,FACTORY,COMPAT)
SOURCES={0:'不可用',1:'出厂系数',2:'填补/限幅系数（非完整出厂校准）',3:'默认系数（未校准）'}

def target_ua(value):
    try:v=Decimal(str(value))
    except InvalidOperation:raise ValueError('目标峰值必须为整数µA') from None
    if not v.is_finite() or v!=v.to_integral_value() or not 1000<=v<=100000:
        raise ValueError('校准/兼容目标范围1000–100000µA；微安原始码测试请选择“原始码（标称）”')
    return int(v)

def requests_for_current(channel,config,data,mode=FACTORY,peak=2500,clip=False):
    if mode not in MODES:raise ValueError('未知电流换算方式')
    if mode==RAW:return upload_requests(channel,config,data)
    peak=target_ua(peak)
    if peak>config['maxCurrentMicroamps']:raise ValueError('目标峰值超过配置电流上限')
    if any(config[k] for k in ('positiveShift','negativeShift','positiveOffset','negativeOffset')):
        raise ValueError('按电流配置要求正负右移和偏移为0')
    if not max(data):raise ValueError('形状至少需要一个非零样点')
    jobs=upload_requests(channel,config,data,coefficient_na=None)
    args=(channel,len(data),peak)
    if mode==COMPAT or clip:args+=(int(mode==COMPAT),int(clip))
    jobs[-1]=Request('CALAPPLY',args)
    return [Request('CALINFO')]+jobs

def fingerprint(config,data):return tuple(sorted(config.items())),tuple(data)

def response_description(r):
    source=r.get('source',1 if r.get('calibrated') else 0)
    model=r.get('modeled_peak_na',max(r['samples'])*r['gain']*r['coefficient_na'])/1000
    return f"{SOURCES[source]}；目标{r['peak_ua']:g}µA → 模型峰值{model:g}µA；"+('已截顶，未达到目标；' if r.get('clipped') else '')+'非实测、未启动'
