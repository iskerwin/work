# @internal
"""Anonymous delivery events. Input is a single JSON object on stdin."""
import json,sys,uuid,datetime
from pathlib import Path
from collections import Counter
from statistics import median
TEMPLATE_REASONS = ('模板选错', '版本错误', '样式偏差', '结构破坏', '字段遗漏', '分页异常', '打印异常')
def event(data):
    if set(data)-{'id','task','event','minutes','checks','correction','questions','confirmations','lookup_ms','selected_wrong','template_reason'}:raise ValueError
    if 'template_reason' in data and (data.get('event') not in ('纠错','事故') or
            data.get('correction') != '模板' or data['template_reason'] not in TEMPLATE_REASONS):
        raise ValueError
    if data.get('task') not in '合同 报价 文档 归档 项目 现场 方案 报销 设备 其他'.split():raise ValueError
    if data.get('event') not in ['交付','纠错','变更','认可','撤回','事故']:raise ValueError
    if data['event']=='交付':
        if 'id' in data:raise ValueError
        data['id']=uuid.uuid4().hex
    elif uuid.UUID(hex=data['id']).hex!=data['id']:raise ValueError
    if 'selected_wrong' in data and type(data['selected_wrong']) != bool:raise ValueError
    for k in ['minutes','questions','confirmations','lookup_ms']:
        if k in data and (type(data[k])!=int or data[k]<0):raise ValueError
    if data.get('correction','其他') not in '数据 归档 模板 原件 重复票 项目 外发 状态 其他'.split():raise ValueError
    checks=data.get('checks',{})
    if not isinstance(checks,dict):raise ValueError
    if data['event']=='交付':
        data['checks']=checks
        for name in ['模板','归档','数据','原件','引用']:
            checks.setdefault(name,'漏检')
    for k,v in checks.items():
        if k not in ['模板','归档','数据','原件','引用'] or v not in ['通过','失败','漏检','不适用']:raise ValueError
    return dict(data,v=2,date=str(datetime.date.today()))
def report(rows):
    state={};stats=Counter();seen=Counter();times=[]
    passed_templates=set()
    corrected_templates=set()
    for r in rows:
        if r.get('v')!=2:
            stats['旧记录']+=1
            continue
        i=r['id'];kind=r['event']
        if kind=='交付':
            if i in state:raise ValueError
            state[i]=[r['task'],'待确认',0,False,'失败' in r.get('checks',{}).values()]
            if r.get('checks',{}).get('模板')=='通过':
                passed_templates.add(i)
            if 'lookup_ms' in r:
                times.append(r['lookup_ms'])
            if 'selected_wrong' in r:
                stats['选择样本']+=1
                stats['选错']+=int(r['selected_wrong'])
            for k,v in r.get('checks',{}).items():
                if v!='不适用':
                    seen[k]+=1
                    stats[k+v]+=1
        if i not in state or state[i][0]!=r['task']:raise ValueError
        s=state[i]
        if kind=='纠错':s[2]+=1;s[1]='待确认'
        if kind=='变更':s[3]=True;s[1]='待确认'
        if kind in ['认可','撤回']:s[1]=kind
        stats[kind]+=1
        stats['必要确认']+=r.get('confirmations',0)
        stats['额外追问']+=r.get('questions',0)
        if kind in ['事故','纠错']:stats[kind+'·'+r.get('correction','其他')]+=1
        if kind=='纠错' and r.get('correction')=='模板':
            if i in passed_templates:
                corrected_templates.add(i)
            if not r.get('template_reason'):
                stats['模板纠错未细分']+=1
        if kind in ('事故','纠错') and r.get('template_reason') in TEMPLATE_REASONS:
            stats['模板细分·'+kind+'·'+r['template_reason']]+=1
    stats['待确认']=sum(s[1]=='待确认' for s in state.values())
    settled=[s for s in state.values() if s[1]=='认可' and not s[3]]
    stats['首次通过']=f"{sum(s[2]==0 and not s[4] for s in settled)}/{len(settled)}" if settled else '暂无可判断样本'
    for k,n in seen.items():
        stats[k+'适用']=n
        stats[k+'通过率']=f"{stats[k+'通过']}/{n}"
    stats['模板通过后纠错笔数']=len(corrected_templates)
    stats['定位样本']=len(times)
    if times:stats['定位中位毫秒']=median(times)
    stats['返工轮次/交付']=f"{stats['纠错']}/{len(state)}" if state else '暂无可判断样本'
    stats['改进候选']=[key for key,n in stats.items() if key.startswith('事故·') and n]
    stats['改进候选']+=[key for key,n in stats.items() if key.startswith('纠错·') and n>=2]
    stats['改进候选']=stats['改进候选'][:3]
    return dict(stats)
if __name__=='__main__':
    path=Path.cwd()/'log.jsonl'
    if path.is_symlink() and Path.cwd()==Path.home()/'Outputs/work':
        expected=Path.home()/'Library/Mobile Documents/com~apple~CloudDocs/Outputs/work/log.jsonl'
        if path.resolve()==expected and not expected.is_symlink():path=expected
    if not path.exists() or path.is_symlink():raise SystemExit('请在已有日志的工作区运行')
    import fcntl
    with path.open('a+') as f:
        fcntl.flock(f,fcntl.LOCK_EX)
        f.seek(0)
        rows=[json.loads(l) for l in f if l.strip()]
        if sys.argv[1:]==['record']:
            r=event(json.load(sys.stdin))
            report(rows+[r])
            f.write(json.dumps(r,ensure_ascii=False)+'\n')
            print(r['id'])
        elif not sys.argv[1:]:print(json.dumps(report(rows),ensure_ascii=False))
        else:raise SystemExit(2)
