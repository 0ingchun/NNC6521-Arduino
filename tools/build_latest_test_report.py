"""Offline-only consolidation of the 2026-12-09/10 NNC6521 bench evidence.

Never opens a serial port, instrument, or test runner. Source files stay intact.
Run from the repository: python -X utf8 tools/build_latest_test_report.py
"""
from pathlib import Path
import csv,hashlib,html,json,shutil,zipfile
import numpy as np
import pandas as pd
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from scipy.ndimage import uniform_filter1d
import markdown

ROOT=next((p for p in Path(__file__).resolve().parents if (p/'library.properties').is_file()),Path.cwd())
if not (ROOT/'library.properties').is_file():
    raise SystemExit('请在完整NNC6521工程内运行；便携报告包不包含全部原始实验目录。')
B=ROOT/'hardware/bringup'
OUT=B/'reports/2026-12-10-current-waveform-v2'
for p in [OUT,OUT/'figures',OUT/'data',OUT/'data/sources']:p.mkdir(parents=True,exist_ok=True)
plt.rcParams.update({'font.family':'Microsoft YaHei','axes.unicode_minus':False,
 'font.size':10,'axes.titlesize':12,'figure.facecolor':'white','axes.spines.top':False,
 'axes.spines.right':False,'axes.grid':True,'grid.alpha':.22,'svg.fonttype':'path'})
COLORS=['#146c94','#e57c23','#1b9e77','#8c5bab','#cf4446']
GAINS=[1,2,4,8,16];manifest=[];seen={};figures=[];wave_rows=[]
def readj(path):return json.loads(path.read_text(encoding='utf-8'))
def stage(rel,alias):
    src=B/rel
    if str(src) not in seen:
        dst=OUT/'data/sources'/alias;dst.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(src,dst)
        entry=dict(original_path=src.relative_to(ROOT).as_posix(),package_path=dst.relative_to(OUT).as_posix(),
                   bytes=src.stat().st_size,sha256=hashlib.sha256(src.read_bytes()).hexdigest())
        manifest.append(entry);seen[str(src)]=entry
    return src
def frame(rel,alias):return pd.read_csv(stage(rel,alias),encoding='utf-8-sig')
def savefig(fig,key,title,caption):
    fig.suptitle(title,fontsize=16,fontweight='bold');fig.tight_layout(rect=(0,0,1,.97))
    for ext in ['png','svg']:fig.savefig(OUT/'figures'/f'{key}.{ext}',dpi=160,bbox_inches='tight')
    plt.close(fig);figures.append(dict(key=key,title=title,caption=caption));print('FIGURE',key,flush=True)
def table(df,cols,fmt=None):
    headers=list(cols.values());out=['| '+' | '.join(headers)+' |','|'+'|'.join(['---']*len(headers))+'|']
    for _,r in df.iterrows():
        vals=[]
        for k in cols:
            v=r[k];v=(fmt or {}).get(k,lambda x:x)(v)
            vals.append(str(v).replace('|','/'))
        out.append('| '+' | '.join(vals)+' |')
    return '\n'.join(out)
raw974=frame('2026-12-09-hv10-en10/dmm-scan-20261209-153147/summary.csv','dc-10v-974ohm-summary.csv')
raw100=frame('2026-12-09-hv10-100ohm/calibrated-fix-20261209-222135/all-code-coverage.csv','dc-10v-100ohm-all-code.csv')
micro=frame('2026-12-09-hv10-100ohm/micro-repeat-20261209-193102/points.csv','micro-points.csv')
microsteps=frame('2026-12-09-hv10-100ohm/micro-repeat-20261209-193102/steps.csv','micro-steps.csv')
micrometa=readj(stage('2026-12-09-hv10-100ohm/micro-repeat-20261209-193102/analysis.json','micro-analysis.json'))
sat=frame('2026-12-09-hv15-100ohm/raw-saturation-20261209-225741/same-code-comparison.csv','dc-saturation-comparison.csv')
satstep=frame('2026-12-09-hv15-100ohm/raw-saturation-20261209-225741/one-code-steps.csv','dc-saturation-steps.csv')
satmeta=readj(stage('2026-12-09-hv15-100ohm/raw-saturation-20261209-225741/analysis.json','dc-saturation-analysis.json'))
cal10=frame('2026-12-09-hv10-100ohm/calibrated-fix-20261209-222135/calibrated-targets.csv','calibrated-dc-10v.csv')
cal15=frame('2026-12-09-hv15-100ohm/high-current-steps-20261209-224517/points.csv','calibrated-dc-15v.csv')
inc15=frame('2026-12-09-hv15-100ohm/high-current-steps-20261209-224517/increments.csv','calibrated-dc-15v-increments.csv')
rep100=frame('2026-12-09-hv15-100ohm/target100-repeat-20261209-224125/summary.csv','dc-100ma-repeat-summary.csv')
stage('2026-12-09-hv15-100ohm/target100-repeat-20261209-224125/platforms.csv','dc-100ma-repeat-platforms.csv')
stage('2026-12-09-hv10-100ohm/dmm-scan-20261209-170951/summary.csv','dc-100ohm-original-summary.csv')
stage('2026-12-09-hv10-100ohm/calibrated-fix-20261209-222135/supplement-codes.csv','dc-100ohm-supplement.csv')
stage('2026-12-09-hv10-100ohm/dmm-scan-20261209-170951/range-recheck/session-20261209-190448.json','dc-range-recheck.json')
stage('2026-12-09-hv10-100ohm/calibrated-fix-20261209-222135/raw-regression.csv','dc-fix-raw-regression.csv')
for rel,alias in [
 ('2026-12-09-hv10-en10/dmm-scan-20261209-153147/README.md','source-dc-974ohm.md'),
 ('2026-12-09-hv10-100ohm/dmm-scan-20261209-170951/README.md','source-dc-all-code.md'),
 ('2026-12-09-hv10-100ohm/calibrated-fix-20261209-222135/README.md','source-calibrated-fix.md'),
 ('2026-12-09-hv15-100ohm/raw-saturation-20261209-225741/README.md','source-saturation.md'),
 ('2026-12-10-waveform-accuracy/REPORT.md','source-wave-report.md'),
 ('2026-12-10-high-current-waveforms/REPORT.md','source-high-wave-report.md')]:stage(rel,alias)

# Coverage is checked before producing a merged plot, with no interpolation of missing codes.
assert len(raw100)==2560 and not raw100.duplicated(['gain','direction','code']).any()
assert raw100.groupby(['gain','direction']).size().eq(256).all()
assert len(sat)==272 and len(micro)==134 and micrometa['recorded']==402
assert raw974.query("kind=='full_code' and result=='measured'").shape[0]==1270
assert raw100.query("gain==8 and direction=='正向' and code==118").iloc[0]['source'].endswith('range-recheck')

fig,axs=plt.subplots(2,3,figsize=(13,8))
for ax,g in zip(axs.ravel(),GAINS):
    a=raw974.query("kind=='full_code' and result=='measured' and gain==@g").sort_values('code')
    b=raw100.query("direction=='正向' and gain==@g").sort_values('code')
    ax.plot(a.code,a.mean_ma,label='10V /974Ω');ax.plot(b.code,b.mean_ma,label='10V /100Ω')
    ax.set(title=f'倍率 ×{g}',xlabel='原始码',ylabel='正向电流 mA');ax.legend(fontsize=8)
axs[1,2].axis('off');axs[1,2].text(0,.9,'同电压、不同负载\n\n974Ω 高码受负载压降限制\n100Ω ×16 高码仍约72mA\n\n974Ω ×16 末10码未测\n未补值、未连接跨缺测点',va='top',fontsize=13)
savefig(fig,'01-load-comparison','01 · 原始码输出：10V下的负载差别','两负载分会话测量；974Ω图仅含实测正向码，原始码名义电流不等于校准目标。')

fig,axs=plt.subplots(5,2,figsize=(13,16))
for i,g in enumerate(GAINS):
    for direction,style in [('正向','-'),('反向','--')]:
        d=raw100.query('gain==@g and direction==@direction').sort_values('code');m=d.mean_ma.abs()
        axs[i,0].plot(d.code,m,style,label=direction+'幅值');axs[i,1].plot(d.code,m-d.code*g*.0255,style,label=direction)
    axs[i,0].set(title=f'×{g}：实测电流',ylabel='mA');axs[i,1].set(title=f'×{g}：相对25.5µA/码名义值的差',ylabel='mA')
    for ax in axs[i]:ax.set_xlabel('原始码');ax.legend(fontsize=8)
savefig(fig,'02-all-code','02 · 10V /100Ω：五倍率、双向全码','2560组合来自原2540点与20点补测；×8正向码118采用两轮复测均值25.5355mA，原瞬态均值20.3964mA保留在源表。')

fig,axs=plt.subplots(2,2,figsize=(13,8))
for direction,style in [('正向','-'),('反向','--')]:
    d=raw100.query('gain==1 and direction==@direction').sort_values('code');m=d.mean_ma.abs().to_numpy()
    axs[0,0].plot(d.code,m,style,label=direction)
    axs[0,1].plot(d.code.to_numpy()[1:],np.diff(m)*1000,style,label=direction)
    for ax,lo,hi in [(axs[1,0],10,22),(axs[1,1],120,135)]:
        q=d[d.code.between(lo,hi)];ax.plot(q.code,q.mean_ma.abs()*1000,style+'o',ms=4,label=direction)
for ax,title,y in zip(axs.ravel(),['×1全码','相邻码增量','15→16边界','127→128边界'],['mA','µA/码','µA','µA']):
    ax.set(title=title,xlabel='原始码',ylabel=y);ax.legend(fontsize=8)
axs[0,1].axhline(0,color='black',lw=.7)
savefig(fig,'03-code-boundaries','03 · 码边界回落：保留实测而不平滑','存在负增量，不把量程瞬态与复现的边界回落混为一谈；原始码扫描不能据此宣称全码线性。')

fig,axs=plt.subplots(2,2,figsize=(13,8))
for col,g in enumerate([8,16]):
    for direction,style in [('正向','-'),('反向','--')]:
        d=sat.query('gain==@g and direction==@direction').sort_values('code')
        q=satstep.query('gain==@g and direction==@direction').sort_values('to_code')
        for v,color in [(10,COLORS[0]),(15,COLORS[1])]:
            axs[0,col].plot(d.code,d[f'hv{v}_amplitude_ma'],style,color=color,label=f'{v}V {direction}')
            axs[1,col].plot(q.to_code,q[f'hv{v}_increment_ma'],style,color=color,label=f'{v}V {direction}')
    axs[0,col].set(title=f'×{g} 高码输出',ylabel='电流幅值 mA');axs[1,col].set(title=f'×{g} 每码增量',ylabel='mA/码')
for ax in axs.ravel():ax.set_xlabel('原始码');ax.legend(fontsize=8)
savefig(fig,'04-voltage-saturation','04 · 10V饱和区在15V下的逐码续测','仅×8码240–255和×16码136–255，双向272档。15V顶端仍压缩；不能把15V部分续测称作全倍率全码15V扫描。')

fig,axs=plt.subplots(2,2,figsize=(13,8))
for col,(v,d) in enumerate([(10,cal10),(15,cal15)]):
    for direction,style in [('正向','o-'),('反向','s--')]:
        q=d[d.direction==direction].sort_values('target_ma')
        m=q.mean_ma.abs() if v==10 else q.mean_amplitude_ma
        axs[0,col].plot(q.target_ma,m,style,ms=4,label=direction)
        axs[1,col].plot(q.target_ma,(m/q.target_ma-1)*100,style,ms=4,label=direction)
    axs[0,col].plot(d.target_ma,d.target_ma,'k:',lw=.8);axs[0,col].set(title=f'{v}V /100Ω 校准恒流',ylabel='实测幅值 mA')
    axs[1,col].axhline(0,color='black',lw=.7);axs[1,col].set_ylabel('相对请求误差 %')
for ax in axs.ravel():ax.set_xlabel('请求电流 mA');ax.legend(fontsize=8)
savefig(fig,'05-calibrated-dc','05 · OTP目标恒流：请求值与实测值','10V采用100mA配置修复后批次；15V采用60–100mA逐级测试。不同电压曲线不混合拟合。')

fig,axs=plt.subplots(2,3,figsize=(14,8))
for ax,g in zip(axs.ravel(),GAINS):
    for direction in ['正向','反向']:
        d=micro.query('gain==@g and direction==@direction').sort_values('code')
        ax.errorbar(d.code,d.mean_ua,yerr=[d.mean_ua-d.minimum_pass_ua,d.maximum_pass_ua-d.mean_ua],fmt='o-',ms=3,capsize=2,label=direction)
    ax.set(title=f'×{g}',xlabel='码',ylabel='电流幅值 µA');ax.legend(fontsize=8)
axs[1,2].axis('off');axs[1,2].text(0,.9,'703S直流mA挡\n并非独立µA挡\n\n升／降／升三轮\n402个平台，4020次新读数\n\n误差棒：三轮均值范围\n不能代替绝对准确度',va='top',fontsize=12)
savefig(fig,'06-small-current','06 · 小电流三轮重复性','只连接同组相邻已测码。图中µA是单位换算，仪器实际使用mA挡。')

fig,axs=plt.subplots(1,3,figsize=(15,5));mg=pd.DataFrame(micrometa['groups'])
for direction,shift,color in [('正向',-.16,COLORS[0]),('反向',.16,COLORS[1])]:
    d=mg[mg.direction==direction].sort_values('gain');x=np.arange(5)
    axs[0].bar(x+shift,d.code0_ua,.3,label=direction,color=color)
    axs[1].bar(x+shift,d.first_step_ua,.3,label=direction,color=color)
    d=microsteps.query('gain==1 and direction==@direction').sort_values('to_code')
    axs[2].plot(d.to_code,d.mean_increment_ua,'o-',ms=3,label=direction,color=color)
for ax in axs[:2]:ax.set_xticks(range(5),[f'×{g}' for g in GAINS]);ax.set_ylabel('µA');ax.legend(fontsize=8)
axs[0].set_title('零码输出');axs[1].set_title('码0→1的实测增量')
axs[2].set(title='×1相邻码步长',xlabel='后一码',ylabel='µA/码');axs[2].axhline(0,color='black',lw=.7);axs[2].legend(fontsize=8)
savefig(fig,'07-minimum-step','07 · 零码、首步与边界回落','码1总电流、零码偏置、0→1增量是不同量；零码不是STOP关闭状态。首步不等于所有位置的固定步长。')

fig,axs=plt.subplots(3,1,figsize=(12,10),sharex=True)
for direction,style in [('正向','o-'),('反向','s--')]:
    d=cal15.query('direction==@direction and target_ma>=90').sort_values('target_ma')
    q=inc15.query('direction==@direction and target_increment_ma==1').sort_values('to_target_ma')
    axs[0].plot(d.target_ma,d.error_percent,style,label=direction)
    axs[1].plot(q.to_target_ma,q.measured_increment_ma,style,label=direction)
    axs[2].plot(d.target_ma,d.coefficient_na/1000,style,label=direction)
axs[0].set(ylabel='目标误差 %',title='90–100mA 目标逐级变化');axs[1].set_ylabel('实际增量 mA');axs[1].axhline(1,color='black',ls=':')
axs[2].set(ylabel='OTP系数 µA/码',xlabel='请求电流 mA')
for ax in axs:ax.legend(fontsize=8)
savefig(fig,'08-target-step','08 · 请求每增加1mA，实际并非固定增加1mA','同一次台架测试，实际码值取整及OTP分段切换均保留。该增量不能与固定倍率的原始一码步长混用。')

wave_specs=[(5,'2026-12-09-hv10-en10/waves-20261209-151942','current-accuracy/analysis.json'),
 (60,'2026-12-10-waveform-accuracy/waves-20261210-001301','analysis/summary.json'),
 (80,'2026-12-10-high-current-waveforms/waves-80mA-20261210-002051','analysis/summary.json'),
 (100,'2026-12-10-high-current-waveforms/waves-100mA-20261210-002157','analysis/summary.json')]
waves={};shape_names={'biphasic':'双相窄脉冲','square':'方波','sine':'正弦','triangle':'三角','asymmetric':'非对称','am':'AM包络','staircase':'自定义阶梯','custom128':'128点混合形状'}
for idx,(peak,rel,analysisfile) in enumerate(wave_specs,9):
    run=readj(stage(rel+'/run.json',f'wave-{peak}ma/run.json'))
    stats=readj(stage(rel+'/'+analysisfile,f'wave-{peak}ma/analysis.json'))
    rows=frame(rel+'/'+('current-accuracy/per-code.csv' if peak==5 else 'analysis/per-code.csv'),f'wave-{peak}ma/per-code.csv')
    assert run['all_cases_captured'] and not run.get('error') and len(run['cases'])==8
    groups={}
    fig,axs=plt.subplots(4,2,figsize=(14,12))
    for ax,case,s in zip(axs.ravel(),run['cases'],stats):
        key=case['plan']['key'];assert s['key']==key
        raw=np.loadtxt(stage(rel+'/'+key+'.csv',f'wave-{peak}ma/{key}.csv'),delimiter=',',skiprows=1)
        t=raw[:,0];y=raw[:,3]*1000/run['load_ohms_user'];groups[key]=(t,y,case,s)
        nominal=case['plan']['timing']['frequency_hz']
        freq=s['fitted_frequency_hz'] if peak==5 else s['measured_frequency_hz']
        rms=s['sample_error_rms_ma'] if peak==5 else s['code_reference_error_rms_ma']
        orig=case['plan']['samples'];neg_req=peak*(max(orig[64:])/max(orig) if case['plan']['config']['asymmetric'] else 1)
        entry=dict(peak_setting_ma=peak,hv_v=run['hv_v_user_confirmed'],load_ohms=run['load_ohms_user'],waveform=key,
            name=shape_names[key],nominal_hz=nominal,measured_hz=freq,frequency_error_pct=(freq/nominal-1)*100,
            code_error_rms_ma=rms,code_error_rms_percent_of_peak=rms/peak*100,
            source_path=rel,firmware=run['hello']['firmware'])
        for pol,target in [('positive',peak),('negative',neg_req)]:
            a=s[pol+'_peak'];meas=a['mean_ma'] if peak==5 else a['measured_ma']
            entry.update({pol+'_request_ma':target,pol+'_measured_ma':meas,pol+'_error_pct':(meas/target-1)*100})
        wave_rows.append(entry)
        ax.plot(t*1000,y,lw=.6,color=COLORS[0]);ax.set(title=f'{shape_names[key]} · {freq:.3f}Hz',xlabel='时间 ms',ylabel='电流 mA')
    waves[peak]=dict(run=run,stats=stats,rows=rows,groups=groups)
    savefig(fig,f'{idx:02d}-waves-{peak}ma',f'{idx:02d} · {peak}mA峰值：8种波形实测（{run["hv_v_user_confirmed"]}V /{run["load_ohms_user"]}Ω）','曲线为同帧CH1−CH2差分换算，含静默段与瞬态。自定义128点负向峰值低于正向是数组设计；未做幅值拟合或归一化。')
wave_df=pd.DataFrame(wave_rows);wave_df.to_csv(OUT/'data/waveform-summary.csv',index=False,encoding='utf-8-sig')
fig,axs=plt.subplots(2,2,figsize=(13,9))
for key in shape_names:
    d=wave_df.query('waveform==@key and peak_setting_ma>=60').sort_values('peak_setting_ma')
    for col,pol in enumerate(['positive','negative']):
        axs[0,col].plot(d[pol+'_request_ma'],d[pol+'_measured_ma'],'o-',ms=3,label=shape_names[key])
        axs[1,col].plot(d[pol+'_request_ma'],d[pol+'_error_pct'],'o-',ms=3,label=shape_names[key])
for col,pol in enumerate(['正向','反向幅值']):
    axs[0,col].plot([55,100],[55,100],'k:',lw=.8);axs[0,col].set(title=pol,ylabel='实测 mA')
    axs[1,col].axhline(0,color='black',lw=.6);axs[1,col].set_ylabel('相对请求偏差 %')
for ax in axs.ravel():ax.set_xlabel('请求幅值 mA');ax.legend(fontsize=7,ncol=2)
savefig(fig,'13-wave-peaks','13 · 大电流波形的峰值与请求偏差','仅比较同为15V /100Ω的60、80、100mA批次。短脉冲与连续方波的测量差别仍可见，不把不同占空比混成一个平均数。')

fig,axs=plt.subplots(2,1,figsize=(14,9));x=np.arange(8)
for j,peak in enumerate([5,60,80,100]):
    d=wave_df[wave_df.peak_setting_ma==peak].set_index('waveform').loc[list(shape_names)]
    label=f'{peak}mA /'+('10V 974Ω' if peak==5 else '15V 100Ω')
    axs[0].bar(x+(j-1.5)*.19,d.code_error_rms_percent_of_peak,.18,label=label,color=COLORS[j])
    axs[1].plot(x,d.frequency_error_pct,'o-',label=label,color=COLORS[j])
axs[0].set_ylabel('稳定样点误差RMS /设置峰值 %');axs[1].set_ylabel('实测频率相对设置偏差 %')
for ax in axs:ax.set_xticks(x,list(shape_names.values()));ax.legend(fontsize=8,ncol=2)
savefig(fig,'14-wave-errors-timing','14 · 整段电流误差与时序误差','不同负载的5mA作为独立条件列示，不合并为一条电流校准曲线。RMS只统计原分析保留的稳定样点，不代表全部瞬态；AM频率为包络频率。')

fig,axs=plt.subplots(1,2,figsize=(14,5))
for peak in [60,80,100]:
    d=waves[peak]['rows'];d=d[d.waveform=='staircase'].sort_values('requested_ma')
    axs[0].plot(d.requested_ma,d.measured_mean_ma,'o-',ms=4,label=f'{peak}mA峰值')
    axs[1].plot(d.requested_ma,(d.measured_mean_ma/d.requested_ma-1)*100,'o-',ms=4,label=f'{peak}mA峰值')
repeatrel='2026-12-10-high-current-waveforms/waves-100mA-20261210-002549'
repeat=frame(repeatrel+'/analysis/per-code.csv','wave-100ma-repeat/per-code.csv')
stage(repeatrel+'/run.json','wave-100ma-repeat/run.json');stage(repeatrel+'/staircase.csv','wave-100ma-repeat/staircase.csv')
repeat=repeat.sort_values('requested_ma')
axs[0].plot(repeat.requested_ma,repeat.measured_mean_ma,'x--',label='100mA独立复测')
axs[1].plot(repeat.requested_ma,(repeat.measured_mean_ma/repeat.requested_ma-1)*100,'x--',label='100mA独立复测')
axs[0].plot([-100,100],[-100,100],'k:',lw=.8);axs[0].set_ylabel('实测电流 mA');axs[1].set_ylabel('相对请求误差 %');axs[1].axhline(0,color='black',lw=.6)
for ax in axs:ax.set_xlabel('波形内请求电流 mA');ax.legend(fontsize=8)
savefig(fig,'15-custom-staircase','15 · 自定义阶梯：中间档位与峰值分开比较','100mA峰值接近目标，但中间约50/75mA档位偏高；独立复测仍复现。不同峰值配置使用不同OTP系数，不能将其当作同一原始码曲线。')

fig,axs=plt.subplots(3,2,figsize=(14,11))
for i,peak in enumerate([60,80,100]):
    t,y,case,s=waves[peak]['groups']['custom128'];mask=t<.04
    axs[i,0].plot(t[mask]*1000,y[mask],lw=.8,drawstyle='steps-post');axs[i,0].set(title=f'{peak}mA：128点混合形状',ylabel='电流 mA',xlabel='时间 ms')
    d=waves[peak]['rows'];d=d[d.waveform=='custom128'];axs[i,1].scatter(d.otp_reference_ma,d.error_ma,s=18,c=COLORS[i]);axs[i,1].axhline(0,color='black',lw=.6)
    axs[i,1].set(title='各码保持段的平均误差',xlabel='OTP码值参考 mA',ylabel='实测−参考 mA')
savefig(fig,'16-custom128','16 · 自定义128点：四档阶梯 + 两段三角','每半周64点；正负点间隔不同。负向最高原码247而不是255；按各自目标计算偏差，不误报为负向输出不足。')

fig,axs=plt.subplots(2,1,figsize=(13,7));t,y,case,s=waves[100]['groups']['am']
axs[0].plot(t*1000,y,lw=.6);axs[0].set_title('100mA AM：完整采集窗口')
env=uniform_filter1d(abs(y),size=330);center=t[np.argmax(env)];mask=(t>=center-.002)&(t<=center+.002)
axs[1].plot(t[mask]*1000,y[mask],lw=.8,drawstyle='steps-post',marker='.',markersize=2);axs[1].set_title(f'展开载波 · 实测约{s["carrier_hz"]:.1f}Hz')
for ax in axs:ax.set(xlabel='时间 ms',ylabel='电流 mA')
savefig(fig,'17-am-carrier','17 · AM包络内部载波与离散样点','实测展开，不是上位机名义预览。载波与包络均受实际时钟偏差影响；波形内幅值误差见逐码CSV。')

fig,axs=plt.subplots(1,2,figsize=(14,5))
for peak,col in [(80,COLORS[0]),(100,COLORS[1])]:
    d=waves[peak]['rows'];d=d[d.waveform=='sine'].sort_values('otp_reference_ma')
    axs[0].plot(d.otp_reference_ma,d.measured_mean_ma,'o-',ms=2,lw=.7,label=f'{peak}mA峰值',color=col)
    axs[1].plot(d.otp_reference_ma,d.error_pct,'o-',ms=2,lw=.7,label=f'{peak}mA峰值',color=col)
axs[0].plot([-100,100],[-100,100],'k:',lw=.8);axs[0].set_ylabel('实测均值 mA');axs[1].set_ylabel('相对OTP码值参考误差 %')
axs[1].axvspan(-50,50,color='grey',alpha=.12,label='低于约50mA，不满足本次厂商压差条件')
for ax in axs:ax.set_xlabel('OTP码值参考 mA');ax.legend(fontsize=8)
savefig(fig,'18-sine-code-errors','18 · 正弦逐码精度：80mA与100mA','接近零时百分比会被放大，图中低电流段仍保留。100mA整波共用峰值系数，中间段误差比峰值更明显；不能仅以峰值判断整波精度。')

# Auxiliary new-session waveform plateaus, retained separately from the 32 primary cases.
aux=frame('2026-12-10-waveform-accuracy/staircase-platforms.csv','wave-20-40-60ma-platforms.csv')
stage('2026-12-10-high-current-waveforms/all-per-code.csv','wave-80-100ma-all-per-code.csv')
for rel,alias in [
 ('2026-12-09-hv10-en10/build-hashes.json','firmware-dc-build.json'),
 ('2026-12-09-hv10-100ohm/calibrated-fix-20261209-222135/firmware-artifacts.json','firmware-current-fix.json'),
 ('2026-12-10-high-current-waveforms/final-source-hashes.json','wave-source-hashes.json'),
 ('2026-12-10-high-current-waveforms/final-readback.json','last-hardware-readback.json')]:stage(rel,alias)

coverage=pd.DataFrame([
 dict(test='10V /974Ω 原始码',method='703S DC mA',coverage='正向五倍率1270码；含其他项目总实测1431项',status='×16末10个正向码和1个反向代表码未输出',source='dc-10v-974ohm-summary.csv'),
 dict(test='10V /100Ω 原始码',method='703S DC mA',coverage='五倍率×双向×256码=2560组合',status='原2540点+20点补测；非修复版单次全扫',source='dc-10v-100ohm-all-code.csv'),
 dict(test='10V /100Ω 小电流',method='703S DC mA（不是µA挡）',coverage='134个组合×3轮=402平台、4020读数',status='重复性与步长观察；非微安绝对精度认证',source='micro-points.csv'),
 dict(test='15V /100Ω 原始高码',method='703S DC mA',coverage='×8码240–255；×16码136–255；双向272档',status='部分范围续测，不是15V全码',source='dc-saturation-comparison.csv'),
 dict(test='15V /100Ω 校准恒流',method='703S DC mA',coverage='60–100mA共34平台；100mA另6平台复测',status='目标步长与输出步长分别报告',source='calibrated-dc-15v.csv'),
 dict(test='5mA波形',method='示波器差分 /974Ω，HV10V',coverage='8种主波形',status='独立负载条件；不与100Ω合并拟合',source='wave-5ma/run.json'),
 dict(test='60/80/100mA波形',method='示波器差分 /100Ω，HV15V',coverage='3档×8种=24项；另3档阶梯与1次100mA复测',status='CH1；稳定样点精度与全帧波形分开',source='wave-100ma/run.json')])
coverage.to_csv(OUT/'data/coverage.csv',index=False,encoding='utf-8-sig')
claims={
 'dc10_full_code_combinations':len(raw100),'dc15_continuation_combinations':len(sat),
 'small_current_platforms':micrometa['recorded'],'small_current_new_readings':micrometa['new_readings'],
 'primary_waveform_cases':len(wave_df),'figures':len(figures),
 'dc100_repeat':rep100.to_dict(orient='records'),
 'wave100_staircase':waves[100]['rows'].query("waveform=='staircase'").to_dict(orient='records')}
(OUT/'data/summary.json').write_text(json.dumps(claims,ensure_ascii=False,indent=2),encoding='utf-8')
doc=['# NNC6521 新版电流与波形测试报告','',
'**整理日期：2026-12-10｜数据范围：2026-12-09—12-10｜离线汇总，不重新启动硬件**','',
'本报告将新版驱动下的原始码扫描、OTP校准恒流、波形内电流分别整理。32项主波形包含5、60、80、100mA四组，每组8种，均有实际采集；自定义阶梯、128点混合波形和AM载波均包含在内。','',
'## 结论与需要处理的问题','',
'1. **驱动已能输出各类波形，但电流线性和时序精度仍有问题。**不能把成功配置、看到形状或峰值接近目标等同于整条波形通过精度验收。',
'2. **10V /100Ω高码受供电余量限制。**×16码255约72.32/72.64mA；15V续测升到102.49/103.05mA。15V顶端仍压缩，平均每码增量约0.13mA，不能称为全段等步长。',
'3. **100mA恒流三轮均值为正向102.693mA、反向幅值103.282mA。**这是703S直流mA实测；示波器差分的波形峰值来自另一轮及另一种测量方法，不平均到一起。',
'4. **100mA波形的中间档位偏高，峰值准确不能代替整波准确。**主批次自定义阶梯请求50.196/75.294/100.000mA，正向实测53.576/81.440/100.306mA；后续独立复测仍见中段偏高。',
'5. **实际频率比界面按2MHz计算的值快约8.5%～9.0%。**50Hz通常测得约54.3Hz；250µs脉冲约229.5µs。电流分析中只对齐周期和相位，未把此时序误差“校正通过”。',
'6. **小电流重复性不等于微安准确度。**703S使用mA挡；×1码1三轮均值正向50.27µA、反向55.60µA，减去零码后首步分别26.23/27.63µA。低码存在回落，不能用一个固定最小步长概括全部码位。','',
'## 数据范围与版本边界','',table(coverage,{'test':'测试组','method':'测量方式','coverage':'实测覆盖','status':'边界'}),'',
'12月9日台架主要为固件1.5；100mA配置检查修复后的补测单独留有固件来源。12月10日波形批次为固件1.6、CHIP_EN=GPIO10、BOOST=255（无引脚）。相同版本字符串不保证相同二进制，数据包保留构建/源码哈希。库版本0.3.0是代码标识，不能据此把早期测试自动认定为最终固件全量验证。','',
'全码图使用明确的合并来源：10V /100Ω原测2540组合，补测20个×16高码组合后达到2560。×8正向码118原批次均值20.3964mA包含一次0A瞬态；图采用两轮复测均值25.5355mA。原值、复测会话和替换注记均保留。没有按线性趋势补值。','',
'本汇总未纳入11月早期驱动/摄像头读表结果、36V超出厂商压差条件的历史试验、断线诊断以及电源未开启的无效实验。它们仍在工程历史目录中，不能与本次条件混合拟合。','',
'## 电流、误差与测量口径','',
'- 原始码名义值 = 码 × 倍率 ×25.5µA；这只是名义比较基准。',
'- OTP码值参考 = 实际下发码 × 倍率 ×本条波形所选OTP系数；用户请求值还包含码值取整差异。',
'- 恒流精度：按万用表稳定平台均值与请求值比较，正负幅值分开。',
'- 波形电流：同帧同时间的(CH1−CH2)/负载电阻；不是两路Vpp相减。没有拟合或缩放实测幅值，也没有从主结果扣掉零点。',
'- 波形RMS来自稳定样点：保留区间边缘至少12µs或20%点宽以外的点；AM另避开载波换向点。旧5mA分析阈值>0.2mA，新批次>0.5mA，故它们不具有完全一致的近零覆盖。原始CSV保留全帧，RMS不代表上升时间、过冲或全部瞬态。',
'- 波形平均误差、单次最大噪声、RMS、各码平均偏差、正反向峰值是不同指标，分别展示。','',
'## 厂商条件与本台架限制','',
'厂商回复要求HVDD与负载电压之差不超过10V，并说明1mA以下不承诺精度。在15V /100Ω下，只有实测幅值至少约50mA才满足该压差条件；正弦/三角的低幅值段和20/40mA阶梯仍照实记录，但不据此宣称规格合格。最小供电余量未给出，本报告不自行补成标准。','',
'示波器探头均为×1，两个地夹接板GND，CH1尖端接S0、CH2接S1；测示波器时万用表线移除。974Ω是用户曾实测的阻值，100Ω为用户给定值，本次整理未复测电阻或HV。703S增益、探头和电阻公差没有可追溯校准；平均采样不能消除这些系统误差。','',
'大电流波形2V/div下，单通道ADC一码约折算0.75mA；低幅阶梯1V/div约0.375mA。空闲差分约+0.26～+0.35mA，不能直接认定为芯片漏电。不同量程、负载及DMM/示波器的偏差不得归为纯芯片漂移。','',
'100mA相关脚本的110mA监督门槛不是芯片额定值或实时硬件限流；限时测试与事后检查不能替代硬件保护。所有本轮结果只覆盖当前板CH1，未验证CH2带载、温升、长时间漂移或所有波形参数组合。','',
'## 小电流：各倍率零码与第一步','',
table(mg,{'gain':'倍率','direction':'方向','code0_ua':'零码 µA','code1_ua':'码1总电流 µA','first_step_ua':'0→1增量 µA','maximum_repeat_span_ua':'三轮最大跨度 µA'},
      {k:lambda v:f'{v:.2f}' for k in ['code0_ua','code1_ua','first_step_ua','maximum_repeat_span_ua']}),'',
'## 主波形结果总表','',
'反向列为幅值；128点混合波形的负向最高原码247/255，故负向请求低于设定峰值。表中自定义负向误差按各自请求值算。5mA旧批次按原始形状计算请求值；原始OTP码值目标和原报告保留在来源文件中。','',
table(wave_df,{'peak_setting_ma':'峰值设置 mA','name':'波形','positive_measured_ma':'正峰 mA','negative_measured_ma':'负峰幅值 mA','positive_error_pct':'正向请求误差 %','negative_error_pct':'负向请求误差 %','code_error_rms_ma':'样点RMS mA','measured_hz':'实测 Hz'},
      {k:lambda v:f'{v:.3f}' for k in ['positive_measured_ma','negative_measured_ma','positive_error_pct','negative_error_pct','code_error_rms_ma','measured_hz']}),'',
'## 图集（PNG用于阅读，SVG用于放大与排版）','']
for f in figures:doc += [f'### {f["title"]}','',f['caption'],'',f'![{f["title"]}](figures/{f["key"]}.png)','',f'[矢量SVG](figures/{f["key"]}.svg)','']
doc += ['## 校准算法与未解决项','',
'现有 `makeCalibratedSamples()` 按整条波形峰值选择一个OTP系数，再缩放全部样点。80mA批次回读27407nA/码，100mA回读24485nA/码。单个峰值系数无法自动消除电流曲线的非线性；100mA中间段偏高与此限制一致，但还不能把芯片本体、供电余量和测量链的贡献完全分离。本整理未修改驱动校准算法。','',
'后续优先项是：独立核验实际时钟；校准探头/通道增益和负载阻值；在满足压差条件下验证逐点幅值；再开展CH2带载和温度/长期漂移测试。当前结果不支持“所有码、所有电流、所有波形均满足某个精度百分比”的结论。','',
'## 文件、复现与状态','',
'- [可打印HTML报告](report.html)：浏览器打开，支持打印导出PDF。',
'- [图集索引](figures/index.html)：全部18张图，可点开PNG/SVG。',
'- [波形汇总CSV](data/waveform-summary.csv) · [覆盖范围CSV](data/coverage.csv) · [结构化摘要](data/summary.json)。',
'- [来源清单与SHA-256](data/source-manifest.csv)：每个副本对应工程原始路径；`data/sources/`含用于绘图的汇总表、32项波形原始CSV及回执。源文件完整性通过内容哈希核对。',
'- 原始逐次DMM读数、全部串口日志、示波器原始帧及仪器截图继续保留在工程原实验目录；本便携包不是全工程原始档案的替代。',
'- 此报告只做离线整理，没有连接串口或改变输出。上次硬件会话结束记录为running1=running2=0、BOOST=255且关闭、initialized=1；这是保存记录，并非本次实时读取。无BOOST是运行时配置，板子重启需重新应用。',
'- 工程复现脚本：`python -X utf8 tools/build_latest_test_report.py`，只读取现有文件、出图和打包，不调用硬件测试程序。','']
(OUT/'REPORT.md').write_text('\n'.join(doc),encoding='utf-8')
body=markdown.markdown('\n'.join(doc),extensions=['tables','fenced_code','toc'])
css='''body{margin:0;background:#edf2f6;color:#20334a;font:16px/1.75 "Microsoft YaHei",sans-serif}main{max-width:1140px;margin:32px auto;padding:42px;background:white;border-radius:12px}h1{font-size:30px;border-bottom:4px solid #146c94;padding-bottom:18px}h2{color:#146c94;margin-top:42px;border-bottom:1px solid #ccd8e1}h3{margin-top:34px}img{max-width:100%;height:auto}a{color:#146c94}table{border-collapse:collapse;width:100%;font-size:13px;line-height:1.55;margin:20px 0}th{background:#e5eef4;text-align:left}td,th{border:1px solid #cbd5df;padding:8px}tr:nth-child(even){background:#f7f9fb}code{background:#edf2f6;padding:2px 5px}nav{background:#e8f2f8;padding:14px;border-radius:7px}header{color:#60748a;font-size:13px}@media print{body{background:white;font-size:10pt}main{padding:0;margin:0;max-width:none}h2,h3{break-after:avoid}img{max-height:240mm;object-fit:contain}tr{break-inside:avoid}nav{display:none}a{color:inherit}table{font-size:8pt}@page{size:A4;margin:14mm}}'''
page='<!doctype html><html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>NNC6521新版电流与波形测试报告</title><style>'+css+'</style><main><header>NNC6521 · TEST REPORT · 2026-12-10</header><nav><a href="figures/index.html">打开全部图集</a>　·　<a href="REPORT.md">Markdown</a>　·　<a href="data/source-manifest.csv">数据来源</a></nav>'+body+'</main></html>'
(OUT/'report.html').write_text(page,encoding='utf-8')
cards=''.join(f'<section><h2>{html.escape(f["title"])}</h2><p>{html.escape(f["caption"])}</p><a href="{f["key"]}.png"><img loading="lazy" src="{f["key"]}.png"></a><p><a href="{f["key"]}.svg">SVG矢量图</a></p></section>' for f in figures)
(OUT/'figures/index.html').write_text('<!doctype html><html lang="zh-CN"><meta charset="utf-8"><title>NNC6521图集</title><style>'+css+'</style><main><a href="../report.html">返回报告</a><h1>18张电流与波形曲线</h1>'+cards+'</main></html>',encoding='utf-8')
pd.DataFrame(manifest).to_csv(OUT/'data/source-manifest.csv',index=False,encoding='utf-8-sig')
(OUT/'data/figure-index.json').write_text(json.dumps(figures,ensure_ascii=False,indent=2),encoding='utf-8')
shutil.copy2(Path(__file__),OUT/'build_report.py')
# Portable evidence checks: all report links resolve, all snapshots match originals.
import re
for link in re.findall(r'\]\(([^)]+)\)',(OUT/'REPORT.md').read_text(encoding='utf-8')):
    assert (OUT/link).exists(),link
for e in manifest:
    assert hashlib.sha256((OUT/e['package_path']).read_bytes()).hexdigest()==e['sha256']
    assert hashlib.sha256((ROOT/e['original_path']).read_bytes()).hexdigest()==e['sha256']
audit=dict(source_files=len(manifest),figure_pairs=len(figures),raw_code_combinations=2560,
           primary_waveform_cases=32,missing_raw_code_combinations=0,source_snapshots_match=True,
           no_hardware_io=True,report_links_exist=True)
(OUT/'data/audit.json').write_text(json.dumps(audit,indent=2),encoding='utf-8')
archive=OUT.parent/(OUT.name+'.zip')
with zipfile.ZipFile(archive,'w',zipfile.ZIP_DEFLATED,compresslevel=6) as z:
    for p in sorted(OUT.rglob('*')):
        if p.is_file():z.write(p,p.relative_to(OUT.parent))
with zipfile.ZipFile(archive) as z:assert z.testzip() is None
print(json.dumps(audit));print('REPORT',OUT/'REPORT.md');print('ZIP',archive,archive.stat().st_size)
