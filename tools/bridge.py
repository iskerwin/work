# @internal
"""Read-only material and PM index. Never infer a mapping from names."""
from pathlib import Path
from .core import config,overview,preview,links

def inventory(base):
    settings,projects=config(base)
    root=Path(settings['work_root']).expanduser()
    vault=Path(settings['obsidian_root']).expanduser()
    result=[]
    for p in projects:
        folder=root/p['folder']
        row=dict(id=p['id'],folder=p['folder'],overview=overview(folder),
                 candidates=preview(folder),pm=None,site=None)
        if p['confirmed']:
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
    for kb in root.glob('*/00_*'):
        if kb.is_symlink():continue
        for target,n in links(kb,root).items():
            if not target.exists():
                missing.append(dict(path=str(target.relative_to(root)),count=n))
    return result,missing
