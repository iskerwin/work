import json
import tempfile
import unittest
from decimal import Decimal
from pathlib import Path
from zipfile import ZipFile

from tools.checks import invoices, select, templates
from tools.quote import _amount, compare, uppercase, uppercase_value


class Templates(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        base = Path(temp.name).resolve()
        self.lib = base/'library'
        self.cfg = base/'settings'
        self.company = base/'owners'
        self.args = dict(library=self.lib, private=self.company, config=self.cfg)
        folder = self.lib/'01_合同协议'
        folder.mkdir(parents=True)
        (self.cfg/'companies').mkdir(parents=True)
        (self.cfg/'companies/demo.toml').write_text('[company]\nid="demo"\ndisplay_name="示例"')
        target = self.company/'示例｜DEMO/项目合同/v1.docx'
        target.parent.mkdir(parents=True)
        target.write_bytes(b'one')
        self.index = target.with_name('模板.json')
        self.index.write_text('{"当前":1,"版本":[{"文件":"v1.docx"}]}')
        self.private = folder/'项目合同_示例_v1.docx'
        self.private.symlink_to(target)
        self.common = folder/'项目合同_通用.dotx'
        self.common.write_bytes(b'common')
        (folder/'购销合同_通用生成版.docx').touch()
        self.lock = self.cfg/'templates.toml'
        self.items = templates(**self.args)
        self.save(self.items)

    def save(self, items):
        self.lock.write_text('\n'.join('[[template]]\n'+'\n'.join(
            k+'='+json.dumps(v,ensure_ascii=False) for k,v in item.items()) for item in items))

    def test_quote_scope(self):
        folder = self.lib/'02_报价采购'
        folder.mkdir()
        public = folder/'报价单_通用.xlsx'
        internal = folder/'报价单_通用_内部.xlsx'
        internal.write_bytes(b'internal')
        self.save(templates(**self.args))
        with self.assertRaises(ValueError):
            select('报价单','demo',**self.args)
        public.write_bytes(b'public')
        self.save(templates(**self.args))
        self.assertEqual(select('报价单','demo',**self.args), public)
        self.assertEqual(select('报价单','demo',internal=True,**self.args), internal)
        self.assertEqual(select('底价单','demo',**self.args), internal)
        internal.unlink()
        self.save(templates(**self.args))
        with self.assertRaises(ValueError):
            select('报价单','demo',internal=True,**self.args)

    def test_scope(self):
        self.assertEqual(select('项目合同','demo',**self.args), self.private)
        self.assertEqual(select('项目合同','',**self.args), self.common)
        with self.assertRaises(ValueError):
            select('项目合同',**self.args)
        with self.assertRaises(ValueError):
            select('购销合同','demo',**self.args)

    def test_stable_company_link(self):
        link = self.private.rename(self.private.with_name('项目合同_示例.docx'))
        self.save(templates(**self.args))
        self.assertEqual(select('项目合同','demo',**self.args), link)
        self.index.write_text('{"当前":2,"版本":[{"文件":"v1.docx"},{"文件":"v2.docx"}]}')
        with self.assertRaises(ValueError):
            select('项目合同','demo',**self.args)
        target = self.index.with_name('v2.docx')
        target.write_bytes(b'two')
        link.unlink()
        link.symlink_to(target)
        with self.assertRaises(ValueError):
            select('项目合同','demo',**self.args)
        self.save(templates(**self.args))
        self.assertEqual(select('项目合同','demo',**self.args), link)

    def test_stale_registration(self):
        self.index.write_text('{"当前":2,"版本":[{"文件":"v1.docx"},{"文件":"v2.docx"}]}')
        with self.assertRaises(ValueError):
            select('项目合同','demo',**self.args)

    def test_drift_and_duplicate(self):
        self.save(self.items+[dict(next(i for i in self.items if i['company']),sha256='other')])
        with self.assertRaises(ValueError):
            select('项目合同','demo',**self.args)
        self.save(self.items)
        self.common.write_bytes(b'changed')
        with self.assertRaises(ValueError):
            select('项目合同','',**self.args)


class Amounts(unittest.TestCase):
    def test_excel_doubles(self):
        for stored, shown in [('128.55'+'0'*11+'1','128.55'),('10197.03'+'9'*10,'10197.04'),
                              ('3.334'+'9'*13,'3.335'),('12','12'),('0.123456','0.123456')]:
            self.assertEqual(_amount(stored), Decimal(shown))
        self.assertEqual(_amount('50000000.100000001'), Decimal('50000000.1'))
        # a real 7th decimal, and numbers so large that a tail and a decimal look the same
        for value in ('1.2345678','128.5500001','128.55000010'+'000001','10197.0400001','123456789.1234567',
                      '123456'+'789012.1234567','9'*12+'.99999999','123456'+'789012.11999','120000000.09999999','-1','1e3','','1,000'):
            with self.assertRaises(ValueError, msg=value):
                _amount(value)


class WrittenAmounts(unittest.TestCase):
    def test_value(self):
        for text, value in [('零元整','0'),('壹万零壹佰玖拾柒元零肆分','10197.04'),('壹万零肆佰伍拾肆元壹角肆分','10454.14'),
                            ('壹拾万元整','100000'),('壹佰万零贰仟元整','1002000'),('壹佰万贰仟元整','1002000'),
                            ('壹仟零壹万零伍拾元伍角','10010050.5'),('叁亿零贰万元零壹分','300020000.01')]:
            self.assertEqual(uppercase_value(text), Decimal(value), text)
        for text in ('','10197.04','壹万零壹佰','壹佰壹仟元整','万元整','待填写'):
            self.assertIsNone(uppercase_value(text), text)
        for number in range(1, 10000):
            self.assertEqual(uppercase_value(uppercase(Decimal(number)+Decimal(number%100)/100)),
                             Decimal(number)+Decimal(number%100)/100)


class Invoices(unittest.TestCase):
    ticket = dict(kind='旧票',code='001',number='0005',buyer='示例',date='2020-01-01',
                  amount='12.50', history=False)

    def test_multi_format_and_same_amount(self):
        t = self.ticket
        result = invoices([t,dict(t,amount='12.5'),dict(t,number='0006'),dict(t,code='002')])
        self.assertEqual(result['groups'],[[0,1],[2],[3]])
        self.assertEqual(result['subtotal'],Decimal('37.50'))

    def test_history_and_conflict(self):
        t = dict(self.ticket,kind='数电',code='')
        self.assertEqual(invoices([t,dict(t,history=True)])['history'],[[0,1]])
        for field in [dict(amount='14'),dict(buyer='另一方'),dict(date='错'),dict(status='红冲')]:
            self.assertEqual(invoices([t,dict(t,**field)])['review'],[0,1])

    def test_unreliable_numbers(self):
        t = self.ticket
        result = invoices([t,dict(t,code=''),dict(t,number=5),dict(t,number=None)])
        self.assertEqual(result['review'],list(range(4)))
        self.assertEqual(result['subtotal'],0)


class Quote(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.master = Path(temp.name)/'master.xlsx'
        self.file = self.master.with_name('result.xlsx')
        self.write(self.master)

    def write(self, path, formula='SUBTOTAL(9,H6:H16)', hidden=False, extra='', cache='3.68',
              customer='示例客户', name='示例', words='叁元陆角捌分'):
        def cell(ref,value,expr=''):
            f = '<f>'+expr+'</f>' if expr else ''
            return f'<c r="{ref}">{f}<v>{value}</v></c>'
        cells = cell('A2','客户：'+customer)+cell('A3','项目：示例')+cell('E2','报价单位：示例')
        cells += cell('B7',name)+cell('F7','3')+cell('G7','1.225')
        cells += cell('H7','3.68','ROUND(F7*G7,2)')+cell('H10','3.68','SUBTOTAL(9,H7:H9)')
        cells += ''.join(cell(f'H{i}','0',f'ROUND(F{i}*G{i},2)') for i in [8,9,12,15])
        cells += cell('H13','0','SUBTOTAL(9,H12:H12)')+cell('H16','0','SUBTOTAL(9,H15:H15)')
        cells += cell('H17',cache,formula)+cell('D18',words,'TEXT(H17,"[DBNum2]")')
        second = '<sheet state="hidden"/>' if hidden else ''
        with ZipFile(path,'w') as z:
            z.writestr('xl/workbook.xml',f'<workbook><sheets><sheet/>{second}</sheets></workbook>')
            z.writestr('xl/worksheets/sheet1.xml',f'<worksheet>{cells}{extra}</worksheet>')
            if hidden:
                z.writestr('xl/worksheets/sheet2.xml','<worksheet><t>成本</t></worksheet>')
                z.writestr('xl/comments1.xml','<comments/>')

    def test_rounding(self):
        self.write(self.file)
        result = compare(self.file,self.master)
        self.assertEqual(result['total'],Decimal('3.68'))
        self.assertEqual(result['issues'],[])
        self.assertEqual(uppercase(Decimal('1001.05')),'壹仟零壹元零伍分')

    def test_obvious_mistakes(self):
        for change, issue in [(dict(words='零元整'),'大写金额待核对'),(dict(customer='待填写'),'A2 占位符未清理'),
                              (dict(customer=''),'A2 必填项未填'),(dict(name='{{名称}}'),'B7 占位符未清理')]:
            self.write(self.file,**change)
            self.assertEqual(compare(self.file,self.master)['issues'],[issue])

    def test_stale_total_and_private_content(self):
        self.write(self.file,formula='SUBTOTAL(9,H10,H13,H16)',hidden=True)
        flags = compare(self.file,self.master)['issues']
        for flag in ['H17 公式或范围变更','内部价格字样','批注','额外或隐藏工作表']:
            self.assertIn(flag,flags)

    def test_filters_and_new_line(self):
        self.write(self.file,extra='<filterColumn/><row hidden="1"/><c r="F20"><v>5</v></c>',cache='1')
        flags = compare(self.file,self.master)['issues']
        for flag in ['筛选条件','隐藏行列','F20 范围外数据','H17 重算不符']:
            self.assertIn(flag,flags)

    def test_damaged_baseline(self):
        for path in (self.master,self.file):
            self.write(path,formula='SUBTOTAL(9,H10,H13,H16)')
        self.assertIn('H17 公式或范围变更',compare(self.file,self.master)['issues'])

    def test_location_and_link(self):
        self.write(self.file,extra='<absPath/><c r="X1"><f>[1]Data!A1</f></c>')
        flags = compare(self.file,self.master)['issues']
        self.assertIn('本机路径',flags)
        self.assertIn('外部引用',flags)

    def test_split_internal_label(self):
        self.write(self.file,extra='<is><r><t>采购</t></r><r><t>&#x4ef7;</t></r></is>')
        self.assertIn('内部价格字样', compare(self.file,self.master)['issues'])

    def test_separate_cells(self):
        self.write(self.file,extra='<c r="X1"><is><t>采购</t></is></c><c r="X2"><is><t>价格</t></is></c>')
        self.assertNotIn('内部价格字样',compare(self.file,self.master)['issues'])

    def test_private_header(self):
        self.write(self.file,extra='<headerFooter><oddHeader>内 部 价 格</oddHeader></headerFooter>')
        self.assertIn('内部价格字样',compare(self.file,self.master)['issues'])
