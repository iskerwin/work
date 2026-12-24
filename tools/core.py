# @internal
"""Read-only work inventory and migration previews."""
from pathlib import Path
import tomllib, re, unicodedata, os
from collections import Counter
from urllib.parse import unquote, urlsplit
ROOT=Path(__file__).resolve().parents[1]
def read(p):
    return tomllib.loads(p.read_text())
CAT=read(ROOT/'templates/catalog.toml')
def config(base):
    settings=read(base/'settings.toml')
    if settings.keys()!=read(ROOT/'examples/settings.toml').keys() or settings['migration']!='preview' or settings['workbuddy_enabled'] is not False:
        raise ValueError('settings')
    for field in ['work_root','obsidian_root']:
        path=Path(settings[field]).expanduser()
        if not path.is_absolute() or not path.is_dir() or path.resolve()==Path('/'):
            raise ValueError(field)
    template=read(ROOT/'examples/company.toml')
    ids=set()
    for f in (base/'companies').glob('*.toml'):
        obj=read(f)
        if obj.keys()!=template.keys() or any(obj[k].keys()!=v.keys() or any(type(x)!=str for x in obj[k].values()) for k,v in template.items()):
            raise ValueError('company fields')
        cid=obj['company']['id']
        if cid!=f.stem or cid in ids or not re.fullmatch('[a-z0-9-]+',cid):
            raise ValueError('company.id')
        ids.add(cid)
    projects=read(base/'projects.toml').get('project',[])
    seen=set()
    for row in projects:
        if set(row)!={'id','company','folder','pm','site','confirmed'} or row['company'] not in ids or type(row['confirmed'])!=bool:
            raise ValueError('project fields')
        if not re.fullmatch('[a-z0-9-]+',row['id']) or not row['folder']:
            raise ValueError('project.id')
        for k in ['id','folder','pm','site']:
            if not row[k]:continue
            key=(k,norm(row[k]))
            if key in seen:raise ValueError('duplicate '+k)
            seen.add(key)
            if k=='id':continue
            root=Path(settings['work_root' if k=='folder' else 'obsidian_root']).expanduser().resolve()
            target=(root/row[k]).resolve()
            if Path(row[k]).is_absolute() or not target.is_relative_to(root) or target==root or not target.exists():
                raise ValueError(k)
    return settings,projects
def norm(s):
    return unicodedata.normalize('NFD',s).casefold()
STATUS={'内部','盖章','已签','已审核','待确认','草稿'}
PERIOD=re.compile(r'(?:\d{6}|\d{8}|v\d+(?:\.\d+)*)',re.I)

def file_day(stat):
    """Return the original local calendar day, never a date from a temporary copy."""
    from datetime import datetime
    from zoneinfo import ZoneInfo
    tz=ZoneInfo('Asia/Taipei')
    today=datetime.now(tz).date()
    for field,label in [('st_mtime','修改日'),('st_birthtime','创建日')]:
        value=getattr(stat,field,None)
        if not value or value<=0:continue
        try:day=datetime.fromtimestamp(value,tz).date()
        except (ValueError,OSError,OverflowError):continue
        if day<=today:return day.strftime('%Y%m%d'),label
    return None,'待核对'

def standard(text):
    for old,new in CAT['terms'].items():
        text=text.replace(old,new)
    return text

def legacy(stem,subject,city):
    """Read scoped legacy names without using unrelated project names as aliases."""
    if stem=='项目设备清单':
        return '设备清单'
    if stem.startswith(subject+'_'):
        return stem[len(subject)+1:]
    # Only accept known qualifiers immediately after this folder's project.
    prefix,sep,rest=stem.partition(subject)
    if not sep or prefix not in {'',city,city+'航空港区'}:
        return stem
    if rest=='智慧消防履职管理_报价单':
        return '报价单_智慧消防履职管理'
    if rest.startswith('弱电项目_'):
        kind,_,tail=rest.removeprefix('弱电项目_').partition('_')
        if kind in {'验收单','验收清单'}:
            return '_'.join(x for x in [kind,'弱电',tail] if x)
    if rest=='安消一体化解决方案':
        return '方案书_安消一体化'
    m=re.fullmatch(r'(试点|安防)项目_设备报价单(_.*)?',rest)
    if m:
        return '报价单_设备_'+m[1]+(m[2] or '')
    m=re.fullmatch(r'(试点|安防)项目设备采购安装合同_(HT-[A-Za-z0-9-]+)',rest)
    if m:
        return '合同_设备采购安装_'+m[1]+'_'+m[2]
    return stem

def candidate(name,subject,day=None,city=''):
    p=Path(name)
    if not subject or p.name!=name or name.startswith(('~$','.')) or p.suffix.lower() not in {'.pdf','.xlsx','.xls','.docx','.doc','.pptx'}:
        return None
    subject=standard(subject)
    stem=standard(p.stem)
    if city and subject.endswith('项目') and stem==city+subject[:-2]+'智慧消防履职管理_报价单':
        stem='报价单_智慧消防履职管理'
    else:
        stem=legacy(stem,subject,city)
    kind,_,tail=stem.partition('_')
    mapped=CAT['aliases'].get(kind,kind).split('_')
    if mapped[0] not in CAT['types']:return None
    if tail==subject:tail=''
    else:tail=tail.removeprefix(subject+'_')
    parts=mapped[1:]+(tail.split('_') if tail else [])
    if day and not any(PERIOD.fullmatch(x) for x in parts):
        parts.insert(len(parts)-int(bool(parts and parts[-1] in STATUS)),day)
    return '_'.join([mapped[0],subject,*parts])+p.suffix

def proposals(folder):
    if __package__:
        from .content import project_names
    else:
        from content import project_names
    checked = project_names(folder)
    city,_,subject=folder.name.partition('_')
    groups={}
    for p in sorted(folder.iterdir()):
        if p.is_symlink() or not p.is_file():continue
        if candidate(p.name,subject,city=city):
            groups.setdefault(p.stem,[]).append(p)
    for files in groups.values():
        date_sources=[file_day(p.stat()) for p in files]
        day,source=date_sources[0]
        if len({d for d,_ in date_sources})>1:
            day,source=None,'成对日期冲突'
        for p in files:
            raw=candidate(p.name,subject,city=city)
            new=candidate(p.name,subject,day,city)
            if p.name in checked:
                if subject not in checked[p.name].split('_')[1:2]:
                    raise ValueError('reviewed project mismatch')
                new=checked[p.name]
            has_date=any(PERIOD.fullmatch(x) for x in Path(raw).stem.split('_')[2:])
            yield p.name,new,'原日期或版本' if has_date else source

def preview(folder):
    changes={}
    existing={norm(p.name) for p in folder.iterdir()}
    destinations=set()
    for old,new,source in proposals(folder):
        if source in {'成对日期冲突','待核对'}:continue
        if new!=old:
            if norm(new) in existing or norm(new) in destinations:
                raise ValueError('destination collision')
            changes[old]=new
            destinations.add(norm(new))
    return changes

def links(kb,root):
    refs=Counter()
    for p in kb.glob('*.md'):
        if p.name=='AGENTS.md' or p.is_symlink():continue
        for t in re.findall(r'\]\((<[^>\n]+>|[^)\n]+)\)',p.read_text()):
            t=t.strip('<>')
            if not t or t.startswith(('#','/')) or urlsplit(t).scheme:continue
            path=Path(os.path.normpath(kb/unquote(t.split('#')[0])))
            if path.resolve().is_relative_to(root.resolve()):refs[path]+=1
    return refs
def overview(folder):
    f=folder/'项目概览.md'
    if not f.exists() or f.is_symlink():return '未登记'
    lines=f.read_text().splitlines()
    if '## 时间线' in lines:return '时间线'
    if '## 资料清单' in lines:return '资料清单'
    return '待核对'
if __name__=='__main__':
    try:
        settings,projects=config(Path.home()/'.config/work')
        root=Path(settings['work_root']).expanduser()
        print('项目',len(projects),'已确认映射',sum(p['confirmed'] for p in projects))
        print('概览',dict(Counter(overview(root/p['folder']) for p in projects)))
        print('可按规则试排',sum(len(preview(root/p['folder'])) for p in projects))
        for kb in root.glob('*/00_*'):
            if kb.is_symlink():continue
            refs=links(kb,root)
            print('知识库引用',sum(refs.values()),'未定位',sum(n for p,n in refs.items() if not p.exists()))
    except (ValueError,KeyError,OSError,TypeError,AttributeError):
        raise SystemExit('请核对本机设置、路径、重复映射和候选名。未写入业务文件。')
