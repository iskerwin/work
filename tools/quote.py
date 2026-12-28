# @internal
"""Compare a local copy with the fixed, registered quotation layout. Never run Excel formulas."""
import math
import re
import zipfile
from decimal import Decimal, ROUND_HALF_UP
from xml.etree import ElementTree as ET

from .checks import select


def _cells(sheet):
    result = {}
    for c in sheet.findall('.//{*}c'):
        ref = c.attrib['r']
        if ref in result:
            raise ValueError('重复单元格')
        result[ref] = c
    return result


def _value(cell, strings):
    if cell is None:
        return ''
    value = cell.findtext('{*}v') or ''
    if cell.get('t')=='s':
        return strings[int(value)]
    if cell.get('t')=='inlineStr':
        return ''.join(t.text or '' for t in cell.findall('.//{*}t'))
    return value


def _amount(value):
    # Excel keeps 15 digits of what is typed but saves doubles with up to 17 (128.55 as
    # 128.55, eleven zeros, 1). Drop such a tail only when it is a few float steps from a value with at
    # most 6 decimals, and the steps are too small to hide a real 7th decimal. Refuse the rest.
    digits = lambda text: len(text.replace('.','').lstrip('0'))
    if re.fullmatch(r'[0-9]{1,12}\.[0-9]{7,}',value) and digits(value)>15:
        near = round(Decimal(value),6).normalize()
        slack = 4*Decimal(math.ulp(float(value)))
        if slack < Decimal('0.00000005') and abs(Decimal(value)-near) <= slack:
            value = format(near,'f')
    if not re.fullmatch(r'[0-9]{1,12}(?:\.[0-9]{1,6})?',value) or digits(value)>15:
        raise ValueError('数字精度或格式需核对')
    return Decimal(value)


def quote(path):
    return compare(path,select('报价单',''))


def _internal_label(xml):
    # Join formatting runs within a string, never across unrelated cells.
    words = ('底价','采购价','进价','成本','毛利','禁止外发','内部价')
    if any(word.encode() in xml for word in words):
        return True
    for node in ET.fromstring(xml).iter():
        if node.tag.split('}')[-1] in {'si','is','p'}:
            value = ''.join(node.itertext())
        else:
            value = node.text or ''
        text = ''.join(value.split())
        if any(word in text for word in words):
            return True
    return False


def compare(path, master):
    issues = set()
    sheet = 'xl/worksheets/sheet1.xml'
    with zipfile.ZipFile(master) as baseline, zipfile.ZipFile(path) as z:
        if len(set(z.namelist()))!=len(z.namelist()) or sum(i.file_size for i in z.infolist())>32*1024*1024:
            raise ValueError('包结构异常或超出核对范围')
        names = z.namelist()
        def read(name):
            return ET.fromstring(z.read(name))
        book = read('xl/workbook.xml')
        sheets = book.findall('.//{*}sheet')
        if len(sheets)!=1 or any(s.get('state','visible')!='visible' for s in sheets):
            issues.add('额外或隐藏工作表')
        if book.findall('.//{*}definedName[@hidden="1"]'):
            issues.add('隐藏名称')
        if any('[' in (e.text or '') for e in book.findall('.//{*}definedName')):
            issues.add('外部引用')
        if book.findall('.//{*}externalReference'):
            issues.add('外部引用')
        for n in names:
            key = n.lower()
            if 'comment' in key or 'persons/' in key:
                issues.add('批注')
            if 'externallinks/' in key or 'connections.xml' in key:
                issues.add('外部引用')
            if key.endswith('.rels'):
                for rel in read(n):
                    if rel.get('TargetMode')=='External':
                        issues.add('外部引用')
                    if rel.get('Type','').endswith('/worksheet') and rel.get('Target') not in ('/'+sheet,sheet[3:]):
                        issues.add('非标准工作表')
            if n.startswith('xl/worksheets/') and n.endswith('.xml'):
                tree = read(n)
                if n!=sheet:
                    issues.add('非标准工作表')
                if any(e.get('hidden') in ('true','1') or e.get('zeroHeight') in ('true','1')
                       or e.get('width')=='0' or e.get('ht')=='0' for e in tree.iter()):
                    issues.add('隐藏行列')
                if tree.findall('.//{*}filterColumn') or tree.findall('.//{*}sheetPr[@filterMode="1"]'):
                    issues.add('筛选条件')
                if any('[' in (f.text or '').replace('[DBNum2]', '') for f in tree.findall('.//{*}f')):
                    issues.add('外部引用')
            if key.endswith('.bin') or key.startswith(('xl/embeddings/','xl/tables/','customxml/','docprops/custom')):
                issues.add('额外对象或自定义属性')
            if key in ('docprops/core.xml','docprops/app.xml'):
                if any(e.tag.split('}')[-1] in ('creator','lastModifiedBy','Company','Manager')
                       and (e.text or '').strip() for e in read(n).iter()):
                    issues.add('作者或公司元数据')
            if key.endswith('.xml'):
                xml = z.read(n)
                if _internal_label(xml):
                    issues.add('内部价格字样')
                if b'absPath' in xml or b'file:///' in xml:
                    issues.add('本机路径')
        strings = []
        if 'xl/sharedStrings.xml' in names:
            strings = [''.join(t.text or '' for t in item.findall('.//{*}t')) for item in read('xl/sharedStrings.xml')]
        cells = _cells(read(sheet))
        original = _cells(ET.fromstring(baseline.read(sheet)))
    def val(ref):
        return _value(cells.get(ref), strings).strip()
    def formulas(mapping):
        return {ref:c.findtext('{*}f') for ref,c in mapping.items() if c.find('{*}f') is not None}
    actual, expected = formulas(cells), formulas(original)
    for ref in actual.keys() | expected.keys():
        if actual.get(ref)!=expected.get(ref):
            issues.add(ref+' 公式或范围变更')
    if any(e.get('t')=='e' for e in cells.values()):
        issues.add('公式错误值')
    blocks = {10:(7,8,9),13:(12,),16:(15,)}
    required = {'H17':'SUBTOTAL(9,H6:H16)'}
    for subtotal, group in blocks.items():
        required[f'H{subtotal}'] = f'SUBTOTAL(9,H{group[0]}:H{group[-1]})'
        for i in group:
            required[f'H{i}'] = f'ROUND(F{i}*G{i},2)'
    for ref, formula in required.items():
        if actual.get(ref)!=formula:
            issues.add(ref+' 公式或范围变更')
    if not actual.get('D18'):
        issues.add('缺少大写公式')
    amounts = {}
    used = 0
    for subtotal, group in blocks.items():
        result = Decimal('0.00')
        for i in group:
            qty, unit, name = val('F'+str(i)),val('G'+str(i)),val('B'+str(i))
            line = Decimal('0.00')
            if qty or unit or name:
                try:
                    if not name or any(cells[col+str(i)].get('t','n')!='n' for col in 'FG' if col+str(i) in cells):
                        raise ValueError
                    q, price = _amount(qty),_amount(unit)
                    if q<=0:
                        raise ValueError
                    line = (q*price).quantize(Decimal('.01'), rounding=ROUND_HALF_UP)
                    used += 1
                except ValueError:
                    issues.add(str(i)+' 行品名、数量或单价异常')
            amounts[i] = line
            result += line
        amounts[subtotal] = result
    amounts[17] = sum(amounts[k] for k in blocks)
    for ref in cells:
        if ref.startswith('B') and ref[1:].isdigit() and int(ref[1:])>17 and val(ref):
            issues.add(ref+' 范围外数据')
        match = re.fullmatch(r'([FGH])(\d+)',ref)
        if match and int(match[2])>5 and val(ref):
            n = int(match[2])
            if n not in amounts or (n in (*blocks,17) and match[1]!='H'):
                issues.add(ref+' 范围外数据')
    if not used:
        issues.add('无有效明细')
    for n,number in amounts.items():
        ref = 'H'+str(n)
        try:
            if _amount(val(ref))!=number or cells[ref].get('t','n')!='n':
                issues.add(ref+' 重算不符')
        except ValueError:
            issues.add(ref+' 缺少有效缓存')
    if not val('D18'):
        issues.add('大写金额待重算')
    elif amounts[17] < 10000:
        if val('D18') != uppercase(amounts[17]):
            issues.add('大写金额待核对')
    elif uppercase_value(val('D18')) != amounts[17]:
        issues.add('大写金额不符')
    for ref, cell in cells.items():
        text = _value(cell, strings).strip()
        if re.search(r'待填写|待补全|\{\{[^{}]*\}\}|\$\{[^{}]*\}', text):
            issues.add(ref+' 占位符未清理')
    for ref in ('A2','A3','E2'):  # customer, project, quoting company
        if not re.sub(r'^[^：:]*[：:]', '', val(ref)).strip():
            issues.add(ref+' 必填项未填')
    return dict(issues=sorted(issues), lines=used, total=amounts[17],
                manual=['对照已确认来源、税费口径与大写金额','检查客户信息及打印版式','核对外发授权'])


def uppercase_value(text):
    # The value a written amount stands for, or None. Where 零 belongs is not judged: from 10000 up
    # the wording still needs checking by hand.
    match = re.fullmatch(r'(?:(.+)元)?(?:([壹贰叁肆伍陆柒捌玖])角)?零?(?:([壹贰叁肆伍陆柒捌玖])分)?整?', text)
    if not match or not any(match.groups()):
        return None
    digits = '零壹贰叁肆伍陆柒捌玖'
    total = 0
    rest = match[1] or ''
    for unit, size in (('亿',10**8),('万',10**4),('',1)):
        if unit and unit not in rest:
            continue
        group, rest = rest.split(unit,1) if unit else (rest,'')
        parts = re.fullmatch(r'零?(?:([壹贰叁肆伍陆柒捌玖])仟)?零?(?:([壹贰叁肆伍陆柒捌玖])佰)?零?'
                             r'(?:([壹贰叁肆伍陆柒捌玖])拾)?零?([壹贰叁肆伍陆柒捌玖])?零?', group)
        if not parts or (unit and not any(parts.groups())):
            return None
        total += size*sum(digits.index(d or '零')*n for d,n in zip(parts.groups(),(1000,100,10,1)))
    return Decimal(total)+Decimal(digits.index(match[2] or '零'))/10+Decimal(digits.index(match[3] or '零'))/100


def uppercase(amount):
    # Exact standard wording, below 10000 only.
    integer, fraction = divmod(int(amount*100), 100)
    digits = '零壹贰叁肆伍陆柒捌玖'
    result = ''
    gap = False
    for n, place in zip(str(integer).zfill(4), ('仟','佰','拾','')):
        if int(n):
            result += ('零' if gap else '') + digits[int(n)] + place
            gap = False
        elif result:
            gap = True
    if result:
        result += '元'
    jiao, fen = divmod(fraction,10)
    if jiao:
        result += digits[jiao]+'角'
    elif integer and fen:
        result += '零'
    if fen:
        return result+digits[fen]+'分'
    return (result or '零元')+'整'
