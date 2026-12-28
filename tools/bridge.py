# @internal
"""Read-only material and PM index. Never infer a mapping from names."""
from pathlib import Path
from .core import config,overview,preview,links,knowledge_dirs,read,historical

def inventory(base):
    settings,projects=config(base)
    root=Path(settings['work_root']).expanduser()
    vault=Path(settings['obsidian_root']).expanduser()
    result=[]
    for p in projects:
        folder=root/p['folder']
        active = p["confirmed"] and not historical(p["folder"])
        row=dict(id=p['id'],folder=p['folder'],overview=overview(folder),
                 company=p['company'] if active else None, roles=dict(p.get('roles', {})) if active else {},
                 candidates=preview(folder),pm=None,site=None)
        if active:
            if p['pm']:
                pm=vault/p['pm']
                if pm.name!=folder.name:raise ValueError('PM project name mismatch')
                if not pm.resolve().is_relative_to((vault/'PM').resolve()) or not (pm/'项目概况.md').is_file():
                    raise ValueError('pm')
                row['pm']=dict(path=p['pm'],tasks=len(list((pm/'任务').glob('*.md'))),
                               registers=len(list((pm/'登记').glob('*.md'))))
            if p['site']:
                site=vault/p['site']
                if site.stem!=folder.name or site.suffix!='.md':
                    raise ValueError('site project name mismatch')
                if not site.resolve().is_relative_to((vault/'Projects').resolve()) or not site.is_file():
                    raise ValueError('site')
                row['site']=p['site']
        result.append(row)
    missing=[]
    for kb in knowledge_dirs(root):
        if kb.is_symlink():continue
        for target,n in links(kb,root).items():
            if not target.exists():
                missing.append(dict(path=str(target.relative_to(root)),count=n))
    return result,missing


def dashboard(base=Path.home()/'.config/work'):
    """Expose only company labels and confirmed, active folder assignments."""
    problems = {}
    settings, projects = config(base,issues=problems)
    root = Path(settings['work_root']).expanduser().resolve()
    companies = {p.stem: read(p)['company']['display_name']
                 for p in sorted((base/'companies').glob('*.toml'))}
    if not all(companies.values()) or len(set(companies.values())) != len(companies):
        raise ValueError('company labels')
    owners, issues = {}, {}
    for project in projects:
        folder = root / project['folder']
        if historical(project['folder']):
            continue
        if project['id'] in problems:
            if folder.parent == root/'01_客户项目':
                issues[folder.name] = '登记冲突' if problems[project['id']].startswith('duplicate') else '路径待核'
            continue
        if (project['confirmed'] and folder.parent == root/'01_客户项目'
                and folder.resolve() == folder and folder.is_dir()):
            owners[folder.name] = project['company']
    return dict(companies=companies, owners=owners, issues=issues)
