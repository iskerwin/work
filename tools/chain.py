# @internal
"""Cross-check one deal's documents in the fixed common layouts: who hands to whom, quantities and amounts. Read-only.

Empty issues never prove a deal: parties, signatures and prices still need their own evidence.
"""
import re
from collections import Counter
from decimal import Decimal, ROUND_HALF_UP
from xml.etree import ElementTree as ET
from zipfile import ZipFile

from .quote import _amount, _cells, _value

W = '{http://schemas.openxmlformats.org/wordprocessingml/2006/main}'
CENT = Decimal('.01')


def _sheet(path):
    with ZipFile(path) as z:
        strings = []
        if 'xl/sharedStrings.xml' in z.namelist():
            strings = [''.join(t.text or '' for t in item.findall('.//{*}t'))
                       for item in ET.fromstring(z.read('xl/sharedStrings.xml'))]
        cells = _cells(ET.fromstring(z.read('xl/worksheets/sheet1.xml')))
    return lambda ref: _value(cells.get(ref), strings).strip()


def _table(path):
    with ZipFile(path) as z:
        root = ET.fromstring(z.read('word/document.xml'))
    return [[''.join(t.text or '' for t in cell.iter(W+'t')).strip() for cell in row.findall(W+'tc')]
            for row in root.iter(W+'tr')]


def _field(rows, label):
    found = [row[i+1] for row in rows for i, text in enumerate(row[:-1])
             if re.sub(r'（.*', '', text) == label and '签字' not in text]
    if len(found) != 1:
        raise ValueError(label+' 不唯一或缺失')
    return found[0]


def _add(lines, key, quantity, unit, price=None):
    if not key:
        raise ValueError('明细缺少规格型号')
    if quantity <= 0:
        raise ValueError(key+' 数量无效')
    if key in lines:
        raise ValueError(key+' 重复，需人工核对')
    lines[key] = (quantity, unit, price)


def quotation(path):
    val = _sheet(path)
    after = lambda ref: re.sub(r'^[^：:]*[：:]', '', val(ref)).strip()
    goods, total = {}, Decimal(0)
    for n in (7, 8, 9, 12, 15):
        if not any(val(c+str(n)) for c in 'BFG'):
            continue
        quantity, price = _amount(val(f'F{n}')), _amount(val(f'G{n}'))
        total += (quantity*price).quantize(CENT, rounding=ROUND_HALF_UP)
        if n < 10:
            _add(goods, val(f'D{n}'), quantity, val(f'E{n}'), price)
    if _amount(val('H17')) != total:
        raise ValueError('报价合计与明细不符')
    return dict(project=after('A3'), buyer=after('A2'), seller=after('E2'), goods=goods, total=total)


def purchase(path):
    val, goods, wrong, total = _sheet(path), {}, [], Decimal(0)

    def cached(ref, number):
        try:
            if _amount(val(ref)) == number:
                return
        except ValueError:
            pass
        wrong.append(f'{ref} 应为 {number} 元，写的是 {val(ref) or "空"}')

    for n in range(7, 19):
        if any(val(c+str(n)) for c in 'BCDEF'):
            quantity, price = _amount(val(f'E{n}')), _amount(val(f'F{n}'))
            _add(goods, val(f'C{n}'), quantity, val(f'D{n}'), price)
            line = (quantity*price).quantize(CENT, rounding=ROUND_HALF_UP)
            cached(f'G{n}', line)
            total += line
    cached('G19', total)  # from the purchase's own prices, never the selling ones
    return dict(project=val('B2'), buyer=val('B3'), seller=val('B4'), goods=goods, wrong=wrong)


def handover(path):
    rows, goods = _table(path), {}
    for row in rows:
        if len(row) == 6 and row[0].isdigit() and any(row[1:5]):
            _add(goods, row[2], _amount(row[4]), row[3])
    return dict(project=_field(rows, '项目名称'), giver=_field(rows, '移交单位'), taker=_field(rows, '接收单位'),
                goods=goods, note=_field(rows, '说明'))


def change(path):
    rows = _table(path)
    match = re.search(r'(增加|减少)\s*([0-9]+(?:\.[0-9]+)?)\s*元', _field(rows, '工程量和费用变化'))
    if not match:
        raise ValueError('签证未写明增减金额')
    return dict(project=_field(rows, '工程名称'), amount=_amount(match[2])*(1 if match[1] == '增加' else -1))


def check(quoted, *, revised=None, changes=(), purchases=(), deliveries=(), returns=()):
    """Issues found between the documents. A return counts as unconfirmed: it never lowers what is due."""
    issues = []
    base = quotation(quoted)
    now = quotation(revised) if revised else base
    buyer, seller = base['buyer'], base['seller']
    if not buyer or not seller or buyer == seller:
        issues.append('报价：客户或报价单位缺失或相同')

    def same(name, doc, **expected):
        if doc['project'] != base['project']:
            issues.append(name+'：项目不一致')
        for key, (label, value) in expected.items():
            if doc[key] != value:
                issues.append(f'{name}：{label}应为 {value}，写的是 {doc[key] or "空"}')

    def lines(name, doc):
        """A document that was given has to list something, in the units agreed."""
        if not doc['goods']:
            issues.append(name+'：没有明细')
        for key, (_, unit, _) in doc['goods'].items():
            agreed_unit = now['goods'][key][1] if key in now['goods'] else unit
            if not unit or unit != agreed_unit:
                issues.append(f'{name}：{key} 单位应为 {agreed_unit or "（报价未写）"}，写的是 {unit or "空"}')
        issues.extend(f'{name}：{text}' for text in doc.get('wrong', ()))

    lines('报价', base)
    if revised:
        lines('变更后报价', now)
        same('变更后报价', now, buyer=('客户', buyer), seller=('报价单位', seller))
    signed = Decimal(0)
    for path in changes:
        doc = change(path)
        same('变更签证', doc)
        signed += doc['amount']
    if now['total']-base['total'] != signed:
        issues.append(f'变更：报价差额 {now["total"]-base["total"]} 元，签证合计 {signed} 元')

    def quantities(paths, read, name, **expected):
        total = Counter()
        for path in paths:
            doc = read(path)
            same(name, doc, **expected)
            lines(name, doc)
            for key, (quantity, _, _) in doc['goods'].items():
                total[key] += quantity
        return total

    bought = quantities(purchases, purchase, '采购单', buyer=('采购方', seller))
    given = quantities(deliveries, handover, '交付清单', giver=('移交单位', seller), taker=('接收单位', buyer))
    back = Counter()
    for path in returns:
        doc = handover(path)
        same('退货清单', doc, giver=('移交单位', buyer), taker=('接收单位', seller))
        lines('退货清单', doc)
        amount = Decimal(0)
        for key, (quantity, _, _) in doc['goods'].items():
            back[key] += quantity
            amount += (quantity*now['goods'].get(key, (0, '', Decimal(0)))[2]).quantize(CENT, rounding=ROUND_HALF_UP)
        written = re.search(r'金额\s*([0-9]+(?:\.[0-9]+)?)\s*元', doc['note'])
        if not written or _amount(written[1]) != amount:
            issues.append(f'退货清单：金额应为 {amount} 元，写的是 {written[1] if written else "空"}')
    agreed = {key: quantity for key, (quantity, _, _) in now['goods'].items()}
    for name, paths, counted in (('采购单', purchases, bought), ('交付清单', deliveries, given)):
        if paths:  # not given is not checked; given but empty is
            for key in sorted(agreed.keys() | counted.keys()):
                if counted[key] != agreed.get(key, 0):
                    issues.append(f'{name}：{key} 数量 {counted[key]}，报价 {agreed.get(key, 0)}')
    for key in sorted(back):
        if back[key] > given[key]:
            issues.append(f'退货清单：{key} 退 {back[key]}，只交付 {given[key]}')
    return dict(issues=issues, due=now['total'], returns_unconfirmed=bool(returns),
                manual=['主体与合同、授权原件一致', '签字盖章和日期', '退货是否已由双方签认', '发票与回款对照原始凭据'])
