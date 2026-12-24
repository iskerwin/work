import json
import tempfile
import unittest
from decimal import Decimal
from pathlib import Path
from zipfile import ZipFile

from tools.checks import invoices, select, templates
from tools.quote import compare, uppercase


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

    def test_scope(self):
        self.assertEqual(select('项目合同','demo',**self.args), self.private)
        self.assertEqual(select('项目合同','',**self.args), self.common)
        with self.assertRaises(ValueError):
            select('项目合同',**self.args)
        with self.assertRaises(ValueError):
            select('购销合同','demo',**self.args)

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

    def write(self, path, formula='SUBTOTAL(9,H6:H16)', hidden=False, extra='', cache='3.68'):
        def cell(ref,value,expr=''):
            f = '<f>'+expr+'</f>' if expr else ''
            return f'<c r="{ref}">{f}<v>{value}</v></c>'
        cells = cell('B7','示例')+cell('F7','3')+cell('G7','1.225')
        cells += cell('H7','3.68','ROUND(F7*G7,2)')+cell('H10','3.68','SUBTOTAL(9,H7:H9)')
        cells += ''.join(cell(f'H{i}','0',f'ROUND(F{i}*G{i},2)') for i in [8,9,12,15])
        cells += cell('H13','0','SUBTOTAL(9,H12:H12)')+cell('H16','0','SUBTOTAL(9,H15:H15)')
        cells += cell('H17',cache,formula)+cell('D18','叁元陆角捌分','TEXT(H17,"[DBNum2]")')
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
