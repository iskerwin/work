# @internal
"""Read-only checks for template selection and invoice evidence. No writes or approvals."""
import json
import re
import tomllib
from collections import defaultdict
from datetime import date
from decimal import Decimal
from pathlib import Path

from .content import fingerprint
from .core import CAT

CONFIG = Path.home()/'.config/work'
LIBRARY = Path.home()/'.local/share/work/模板库'
COMPANY = Path.home()/'.local/share/doc/templates/公司'


def templates(library=LIBRARY, private=COMPANY, config=CONFIG):
    result = []
    owners = {}
    for path in (config/'companies').glob('*.toml'):
        company = tomllib.loads(path.read_text())['company']
        name = company['display_name']
        if name in owners or path.stem != company['id']:
            raise ValueError('公司配置冲突')
        owners[name] = path.stem
    if library.is_symlink():
        raise ValueError('模板库根目录不可为链接')
    for path in sorted(library.glob('*/*')):
        if path.name.startswith(('.', '~$')):
            continue
        if path.parent.is_symlink() or not path.is_file():
            raise ValueError('模板目录或链接异常')
        kind, _, label = path.stem.partition('_')
        if kind not in CAT['templates'].get(path.parent.name, []):
            raise ValueError('模板分类未登记')
        owner, version = '', '通用'
        if path.is_symlink():
            parent, name, filename = path.resolve().relative_to(private.resolve()).parts
            display = parent.split('｜')[0]
            owner = owners[display]
            index = path.resolve().with_name('模板.json')
            if index.is_symlink():
                raise ValueError('版本登记异常')
            info = json.loads(index.read_text())
            n = info['当前']
            if type(n) is not int or not 1 <= n <= len(info['版本']):
                raise ValueError('版本登记异常')
            version = 'v'+str(n)
            if (kind != name or label not in (display, display+'_'+version) or filename != version+path.suffix
                    or info['版本'][n-1]['文件'] != filename):
                raise ValueError('模板版本或公司不符')
        elif label not in {'通用','通用生成版'} and not (kind=='报价单' and label=='通用_内部'):
            raise ValueError('模板来源不明')
        result.append(dict(kind=kind, company=owner, version=version,
                           preview=label=='通用生成版', path=str(path.relative_to(library)),
                           sha256=fingerprint(path)))
    return result


def select(kind, company=None, *, internal=False, library=LIBRARY, private=COMPANY, config=CONFIG):
    """None = unknown scope, empty string = explicitly generic."""
    if kind in ('底价单','底价表','采购价表','报价单_内部'):
        kind,internal='报价单',True
    if internal and kind!='报价单':
        raise ValueError('仅报价单支持内部用途')
    lock = config/'templates.toml'
    if lock.is_symlink():
        raise ValueError('模板登记异常')
    expected = tomllib.loads(lock.read_text())['template']
    actual = templates(library, private, config)
    def scoped(rows):
        return sorted([r for r in rows if r['kind']==kind],key=lambda r:r['path'])
    rows = scoped(actual)
    if not rows or rows != scoped(expected):
        raise ValueError('模板登记或指纹不一致')
    if company and company not in {p.stem for p in (config/'companies').glob('*.toml')}:
        raise ValueError('公司未登记')
    if company is None and any(r['company'] for r in rows):
        raise ValueError('需明确公司或指定通用版')
    if kind=='报价单':
        rows = [r for r in rows if Path(r['path']).stem.endswith('_内部') == internal]
    options = [r for r in rows if r['company']==company and not r['preview']]
    if not options:
        options = [r for r in rows if not r['company'] and not r['preview']]
    if len(options)!=1:
        raise ValueError('无唯一适用母版')
    return library/options[0]['path']


def invoices(records):
    """One row per source, including historical rows. Return zero-based references only."""
    groups = defaultdict(list)
    blocked = set()
    uncertain = set()
    for i,r in enumerate(records):
        number = r.get('number')
        if not isinstance(number,str) or not re.fullmatch('[0-9]+',number):
            blocked.add(i)
            continue
        code = r.get('code','')
        kind = r.get('kind')
        if (kind not in ('数电','旧票') or not isinstance(code,str)
                or (kind=='旧票' and not re.fullmatch('[0-9]+',code))
                or (kind=='数电' and code)):
            blocked.add(i)
            uncertain.add(number)
            continue
        groups[kind,code,number].append(i)
    accepted, history = [], []
    total = Decimal(0)
    for (_,_,number), ids in groups.items():
        data = [records[i] for i in ids]
        def identity(row):
            buyer, day, amount = (row.get(k) for k in ('buyer','date','amount'))
            if (row.get('status','正常') != '正常'
                    or not all(isinstance(x,str) and x.strip() for x in (buyer,day,amount))
                    or date.fromisoformat(day).isoformat()!=day
                    or not re.fullmatch(r'[0-9]{1,14}(?:\.[0-9]{1,2})?',amount)
                    or Decimal(amount)<=0 or type(row.get('history')) is not bool):
                raise ValueError
            return buyer, day, Decimal(amount)
        try:
            unique = {identity(r) for r in data}
        except ValueError:
            unique = set()
        if number in uncertain or len(unique)!=1:
            blocked.update(ids)
        elif any(r['history'] for r in data):
            history.append(ids)
        else:
            accepted.append(ids)
            total += Decimal(data[0]['amount'])
    return dict(groups=accepted, history=history, review=sorted(blocked), subtotal=total)
