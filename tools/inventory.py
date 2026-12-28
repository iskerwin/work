# @internal
"""Private, incremental inventory. Reviewed content remains in a separate store."""
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile
import zipfile
import xml.etree.ElementTree as ET
from datetime import datetime
from collections import Counter
from .core import config, norm, historical
from .content import reviewed

STATE = Path.home()/'.local/state/work'
BASE = Path.home()/'.config/work'
TERMS = '采购单 报价单 报价表 设备清单 工程量清单 合同 协议 使用手册 说明书 规格书 产品介绍 方案 智慧消防 数智消防 接线 反控 验收 培训 巡检 运维 发票 底价 成本 毛利 单价 数量 金额 内部 禁止外传'.split()


def inspect_file(path):
    ext = path.suffix.lower()
    if ext == '.pdf':
        return subprocess.run(['pdftotext','-f','1','-l','6',str(path),'-'],
                              capture_output=True, timeout=20, check=True).stdout.decode()
    if ext == '.md':
        with path.open('rb') as stream:
            return stream.read(200000).decode(errors='ignore')
    if ext not in {'.docx','.pptx','.xlsx'}:
        return ''
    with zipfile.ZipFile(path) as z:
        pieces = []
        budget = 16 << 20
        for info in z.infolist():
            if not re.fullmatch(r'word/document.xml|ppt/slides/slide\d+.xml|xl/(sharedStrings|worksheets/sheet\d+).xml',info.filename):
                continue
            if info.file_size > budget:
                continue
            budget -= info.file_size
            pieces.extend(n.text for n in ET.fromstring(z.read(info)).iter()
                          if n.tag.split('}')[-1]=='t' and n.text)
        return ' '.join(pieces)


def stamp(path):
    st = path.stat(follow_symlinks=False)
    return [st.st_dev,st.st_ino,st.st_size,st.st_mtime_ns,st.st_ctime_ns]


def scan(root, previous):
    rows = {}
    counts = Counter()
    def fail(error):
        raise error
    for parent, dirs, names in os.walk(root,onerror=fail):
        dirs[:] = sorted(d for d in dirs if not d.startswith('.') and not (Path(parent)/d).is_symlink())
        for name in sorted(names):
            p = Path(parent)/name
            if name.startswith(('.','~$')) or p.is_symlink() or not p.is_file():
                continue
            rel = p.relative_to(root)
            key = str(rel)
            before = stamp(p)
            protected = (historical(rel) or
                         any(part.startswith(('07_内部行政','08_报销','08_费用报销')) for part in rel.parts) or
                         re.search('密码|密钥|凭据|证件|身份证|授权码',key) is not None)
            prior = previous.get(key,{})
            if (prior.get('stamp') == before and prior.get('method') != '需复核'
                    and (prior.get('method') == '受保护') == protected
                    and not (protected and prior.get('tags'))):
                rows[key] = previous[key]
                counts['复用'] += 1
                continue
            row = dict(stamp=before, date=datetime.fromtimestamp(p.stat().st_mtime).strftime('%Y%m%d'),
                       tags=[], method='仅指纹')
            with p.open('rb') as stream:
                row['hash'] = hashlib.file_digest(stream,'sha256').hexdigest()
            if protected:
                row['method'] = '受保护'
            else:
                try:
                    data = inspect_file(p)
                    if data.strip():
                        row.update(method='抽取文字', tags=[t for t in TERMS if t in data])
                except (OSError, ValueError, RuntimeError, ET.ParseError,zipfile.BadZipFile,subprocess.SubprocessError):
                    row['method'] = '需复核'
            if before != stamp(p) or p.is_symlink():
                raise ValueError('文件正在变化，请稍后重试')
            rows[key] = row
            counts['变更' if key in previous else '新增'] += 1
    counts['移出'] = len(previous.keys()-rows.keys())
    return rows, dict(counts)


def refresh(base=BASE,state=STATE):
    import fcntl
    settings, projects = config(base)
    root = Path(settings['work_root']).expanduser().resolve()
    state.mkdir(mode=0o700,parents=True,exist_ok=True)
    target = state/'inventory.json'
    if target.is_symlink() or state.is_symlink():
        raise ValueError('invalid state')
    with (state/'inventory.lock').open('a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX)
        old = json.loads(target.read_text()) if target.exists() else {}
        rows, changes = scan(root,old.get('files',{}) if old.get('root')==str(root) and old.get('version')==1 else {})
        current = dict(version=1,root=str(root),files=rows)
        extra = unmapped(root, projects)
        known = {(norm(r['path']),r['hash']) for r in reviewed(state/'materials.json')}
        present = {(norm(k),r['hash']) for k,r in rows.items()}
        paths = {k for k,_ in present}
        hashes = {digest for _,digest in present}
        references = Counter('原路径变更' if k in paths else
                             '同指纹待核' if digest in hashes else '未找到'
                             for k,digest in known-present)
        if old != current:
            tmp = tempfile.NamedTemporaryFile(dir=state,mode='w',delete=False)
            try:
                with tmp:
                    json.dump(current,tmp,ensure_ascii=False)
                os.replace(tmp.name,target)
            finally:
                Path(tmp.name).unlink(missing_ok=True)
        return dict(changes=changes,total=len(rows),unmapped=extra,references=dict(references),
                    reviewed=sum((norm(k),r['hash']) in known for k,r in rows.items()),
                    methods=dict(Counter(r['method'] for r in rows.values())))


def unmapped(root, projects):
    tracked = {norm(i['folder']) for i in projects}
    direct = root/'01_客户项目'
    groups = [direct] if direct.is_dir() else [p for p in root.glob('*/01_客户项目')
                                              if not p.parent.name.startswith(('归档','.'))]
    return sorted(str(p.relative_to(root)) for group in groups for p in group.iterdir()
                  if p.is_dir() and not p.name.startswith('.') and p.resolve() == p
                  and p.name not in {'旧版本','历史版本'}
                  and norm(str(p.relative_to(root))) not in tracked)
