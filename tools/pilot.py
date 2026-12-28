# @internal
"""Exercise a reversible rename on isolated copies only."""
import hashlib
import os
import re
import shutil
import tempfile
from collections import Counter
from pathlib import Path
from zipfile import ZipFile
from urllib.parse import unquote
from .core import preview,links,overview,knowledge_dirs

def digest(root):
    return {p.relative_to(root):hashlib.sha256(p.read_bytes()).hexdigest()
            for p in root.rglob('*') if p.is_file() and not p.is_symlink()}

def simulate(root,selected):
    root=root.resolve()
    if any(p.is_symlink() for p in selected):raise ValueError("linked source")
    selected=[p.resolve() for p in selected]
    with tempfile.TemporaryDirectory() as d:
        temp=Path(d).resolve()
        sources=[]
        for folder in selected:
            if folder.is_symlink() or not folder.is_dir() or not folder.parent.name.startswith('01_'):
                raise ValueError('invalid folder')
            if not folder.resolve().is_relative_to(root):
                raise ValueError('outside work')
            sources.append(folder)
            sources.extend(knowledge_dirs(folder.parent.parent))
        sources=list(dict.fromkeys(sources))
        before={}
        for s in sources:
            if s.is_symlink() or any(p.is_symlink() for p in s.rglob('*')):
                raise ValueError('linked source')
            before[s]=digest(s)
            copy=temp/s.relative_to(root)
            shutil.copytree(s,copy)
            if digest(copy)!=before[s]:raise ValueError('copy differs')
        baseline=digest(temp)
        folders=[temp/s.relative_to(root) for s in selected]
        changes={p/old:p/new for p,original in zip(folders,selected) for old,new in preview(original).items()}
        markdown={p:p.read_bytes() for p in temp.rglob('*.md')}
        count=labels=0
        for file,data in markdown.items():
            if {'历史版本','旧版本'}.intersection(file.relative_to(temp).parts):
                continue
            def replace(match):
                nonlocal count,labels
                val=match[2].strip('<>')
                path=Path(os.path.normpath(file.parent/unquote(val)))
                if path not in changes:return match[0]
                count+=1
                label=match[1]
                if label==path.name:
                    label=changes[path].name
                    labels+=1
                return '['+label+'](<'+os.path.relpath(changes[path],file.parent)+'>)'
            updated=re.sub(r'\[([^\]\n]*)\]\((<[^>\n]+>|[^)\n]+)\)',replace,data.decode())
            if data!=updated.encode():file.write_bytes(updated.encode())
        for old,new in changes.items():
            if new.exists():raise ValueError('collision')
            old.rename(new)
            if hashlib.sha256(new.read_bytes()).hexdigest()!=baseline[old.relative_to(temp)]:
                raise ValueError('content changed')
        if any(preview(p) for p in folders):raise ValueError('not idempotent')
        stale=0
        for kb in knowledge_dirs(temp):
            refs=links(kb,temp)
            src=links(root/kb.relative_to(temp),root)
            expected=Counter()
            for p,n in src.items():
                dest=temp/p.relative_to(root)
                expected[changes.get(dest,dest)]+=n
            if refs!=expected:raise ValueError('reference mismatch')
            stale+=sum(refs[p] for p in changes)
        embedded=0
        for file in temp.rglob('*'):
            if file.suffix.lower() in ('.docx','.xlsx','.pptx') and not file.name.startswith('~$'):
                with ZipFile(file) as z:
                    for name in z.namelist():
                        if name.endswith('.rels'):
                            data=unquote(z.read(name).decode())
                            embedded+=sum(p.name in data for p in changes)
        for old,new in changes.items():new.rename(old)
        for p,data in markdown.items():p.write_bytes(data)
        if digest(temp)!=baseline or any(digest(p)!=sums for p,sums in before.items()):
            raise ValueError('restore failed')
        return dict(structures=[overview(p) for p in folders],renames=len(changes),
                    references=count,labels=labels,stale=stale,office_hits=embedded,restored=len(baseline))
