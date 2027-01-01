import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile
from tools.inventory import scan, unmapped
from tools.review import CHECKS, event, report


class Inventory(unittest.TestCase):
    def test_changes_and_privacy(self):
        with TemporaryDirectory() as d:
            root = Path(d).resolve()
            file = root/'a.md'
            file.write_text('报价单')
            (root/'link').symlink_to(file)
            (root/'~$temp').touch()
            (root/'08_报销').mkdir()
            (root/'08_报销/x.md').write_text('报价单')
            first, counts = scan(root,{})
            self.assertEqual(counts['新增'],2)
            self.assertEqual(first['08_报销/x.md']['tags'],[])
            self.assertEqual(first['a.md']['tags'],['报价单'])
            self.assertEqual(scan(root,first)[1]['复用'],2)
            file.write_text('合同')
            second, counts = scan(root,first)
            self.assertEqual(counts['变更'],1)
            self.assertNotEqual(first['a.md']['hash'],second['a.md']['hash'])
            file.rename(root/'b.md')
            third, counts = scan(root,second)
            self.assertEqual(counts,{'新增':1,'移出':1,'复用':1})
            self.assertEqual(third['b.md']['hash'],second['a.md']['hash'])
            (root/'b.md').unlink()
            self.assertEqual(scan(root,third)[1]['移出'],1)

    def test_office_and_project(self):
        with TemporaryDirectory() as d:
            root = Path(d).resolve()
            group = root/'甲/01_客户项目'
            for name in ('旧版本','历史版本','项目甲','项目乙'):
                (group/name).mkdir(parents=True)
            self.assertEqual(unmapped(root,[{'folder':'甲/01_客户项目/项目甲'}]),['甲/01_客户项目/项目乙'])
            with ZipFile(root/'x.xlsx','w') as z:
                z.writestr('xl/sharedStrings.xml','<s><t>采购单</t></s>')
            (root/'y.xlsx').write_bytes(b'bad')
            rows,_ = scan(root,{})
            self.assertEqual(rows['x.xlsx']['tags'],['采购单'])
            self.assertEqual(rows['y.xlsx']['method'],'需复核')

    def test_feedback_threshold(self):
        first = event(dict(task='项目',event='交付',checks=dict.fromkeys(CHECKS,'通过'),template_basis='工具比对',selected_wrong=True))
        fix = dict(first,event='纠错',correction='项目')
        result = report([first,fix])
        self.assertEqual(result['纠错·项目'],1)
        self.assertEqual(result['改进候选'],[])
        self.assertEqual(result['选择样本'],1)
        self.assertEqual(result['选错'],1)
        self.assertEqual(report([first,fix,fix])['改进候选'],['纠错·项目'])
        self.assertEqual(report([first,dict(fix,event='事故')])['改进候选'],['事故·项目'])
