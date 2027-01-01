import unittest,tempfile
from pathlib import Path
from tools import core as c,review as r
class Work(unittest.TestCase):
    def test_types(self):
        self.assertEqual(c.candidate('甲_报价表_增项.xlsx','甲'),'报价单_甲_增项.xlsx')
        self.assertEqual(c.candidate('甲_底价单.xlsx','甲'),'报价单_甲_内部.xlsx')
        for name in ('甲_底价表_增项.xlsx','底价单_甲_增项_内部.xlsx','报价单_甲_增项_内部.xlsx'):
            self.assertEqual(c.candidate(name,'甲','20261225'),'报价单_甲_增项_20261225_内部.xlsx')
        self.assertEqual(c.candidate('甲_报价单_含采购价.xlsx','甲'),'报价单_甲_含采购价_内部.xlsx')
        self.assertEqual(c.candidate('合同_试点.docx','甲'),'合同_甲_试点.docx')
        for name in ['~$甲_报价表.xlsx','甲_验收表.xlsx','乙_合同.docx','甲_合同.md','甲_合同.dwg']:
            self.assertIsNone(c.candidate(name,'甲'))
    def test_project_aliases(self):
        for subject,name,want in [
            ('甲项目','示例市甲数智消防履职管理_报价单','报价单_甲项目_智慧消防履职管理'),
            ('乙','乙数智消防履职管理_报价单','报价单_乙_智慧消防履职管理'),
            ('丙','丙弱电项目_验收单_安装','验收单_丙_弱电_安装'),
            ('丙','丙弱电项目_验收清单','验收清单_丙_弱电'),
            ('丁','项目设备清单','设备清单_丁'),
            ('戊','戊安消一体化解决方案','方案书_戊_安消一体化'),
            ('己','示例市航空港区己试点项目_设备报价单_20010101_v1.0','报价单_己_设备_试点_20010101_v1.0'),
            ('己','示例市航空港区己安防项目_设备报价单','报价单_己_设备_安防'),
            ('己','示例市航空港区己试点项目设备采购安装合同_HT-DEMO-001','合同_己_设备采购安装_试点_HT-DEMO-001')]:
            with self.subTest(name=name):
                result=c.candidate(name+'.xlsx',subject,city='示例市')
                self.assertEqual(result,want+'.xlsx')
                self.assertEqual(c.candidate(result,subject,city='示例市'),result)
        self.assertIsNone(c.candidate('远方乙数智消防履职管理_报价单.xlsx','乙',city='示例市'))

    def test_period_and_status(self):
        for old,new in [('甲_报价单_202610.xlsx','报价单_甲_202610.xlsx'),
                        ('甲_合同_采购_草稿.docx','合同_甲_采购_20261224_草稿.docx'),
                        ('方案书_甲_v1.2.docx','方案书_甲_v1.2.docx'),
                        ('甲_设备报价单.xlsx','报价单_甲_设备_20261224.xlsx')]:
            self.assertEqual(c.candidate(old,'甲','20261224'),new)
            self.assertEqual(c.candidate(new,'甲','20261225'),new)
    def test_birth_fallback(self):
        from types import SimpleNamespace
        self.assertEqual(c.file_day(SimpleNamespace(st_mtime=0,st_birthtime=86400)),('19700102','创建日'))
        self.assertEqual(c.file_day(SimpleNamespace(st_mtime=86400,st_birthtime=172800)),('19700102','修改日'))
        self.assertEqual(c.file_day(SimpleNamespace()),(None,'待核对'))
    def test_collision(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'城_甲';p.mkdir()
            (p/'甲_报价单.xlsx').touch()
            (p/'报价单.xlsx').touch()
            with self.assertRaises(ValueError):c.preview(p)
    def test_links(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)
            (p/'x.md').write_text('[a](<a(1).pdf>) [b](../outside.pdf) [c](#ok)')
            self.assertEqual(c.links(p,p),{p/'a(1).pdf':1})
    def test_review(self):
        row=r.event(dict(task='合同',event='交付',checks=dict.fromkeys(r.CHECKS,'通过'),template_basis='工具比对'))
        self.assertEqual(r.report([{},row])['待确认'],1)
        done=dict(row,event='认可')
        self.assertEqual(r.report([row,done])['首次通过'],'1/1')
        self.assertEqual(r.report([row,dict(row,event='纠错'),done])['首次通过'],'0/1')
        with self.assertRaises(ValueError):r.event(dict(task='合同',event='交付',name='私有'))
    def test_catalog(self):
        self.assertTrue(all(len(x)==7 for x in [*c.CAT['folders'],*c.CAT['templates']]))
        self.assertEqual(len(c.CAT['folders']),9)
