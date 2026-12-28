import tempfile
import unittest
from decimal import Decimal
from pathlib import Path
from zipfile import ZipFile

from tools.chain import check

P, C, S = '示例项目', '示例客户', '示例供方'
W = 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"'


class Chain(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.n = 0

    def path(self, part, xml, suffix):
        self.n += 1
        path = self.root/f'{self.n}{suffix}'
        with ZipFile(path, 'w') as z:
            z.writestr(part, xml)
        return path

    def sheet(self, cells):
        body = ''.join(f'<c r="{k}" t="inlineStr"><is><t>{v}</t></is></c>' if isinstance(v, str) and not v.replace('.', '').isdigit()
                       else f'<c r="{k}"><v>{v}</v></c>' for k, v in cells.items())
        return self.path('xl/worksheets/sheet1.xml', f'<worksheet>{body}</worksheet>', '.xlsx')

    def quote(self, quantity='10', total='1025.5', customer=C, project=P, unit='只'):
        return self.sheet({'A2': '客户：'+customer, 'E2': '报价单位：'+S, 'A3': '项目：'+project, 'B7': '甲', 'D7': 'M1', 'E7': unit,
                           'F7': quantity, 'G7': '100.05', 'B12': '安装', 'F12': '1', 'G12': '25', 'H17': total})

    def buy(self, quantity='12', buyer=S, unit='只', **cells):
        amount = str(int(quantity)*80)
        return self.sheet({'B2': P, 'B3': buyer, 'B4': '示例厂商', 'B7': '甲', 'C7': 'M1', 'D7': unit, 'E7': quantity,
                           'F7': '80', 'G7': amount, 'G19': amount, **cells})

    def table(self, rows):
        xml = ''.join('<w:tr>'+''.join(f'<w:tc><w:p><w:r><w:t>{c}</w:t></w:r></w:p></w:tc>' for c in r)+'</w:tr>' for r in rows)
        return self.path('word/document.xml', f'<w:document {W}><w:tbl>{xml}</w:tbl></w:document>', '.docx')

    def hand(self, giver=S, taker=C, quantity='12', note='按变更后数量', model='M1', unit='只', empty=False):
        return self.table([['项目名称', P], ['移交单位', giver, '接收单位', taker], ['序号', '名称', '规格型号', '单位', '数量', '备注'],
                           ['1', *(['']*5 if empty else ['甲', model, unit, quantity, ''])], ['2', '', '', '', '', ''], ['说明', note],
                           ['移交单位（签字盖章）日期', '接收单位（签字盖章）日期']])

    def sign(self, text='增加 200.10 元'):
        return self.table([['工程名称', P], ['工程量和费用变化（增减金额）', text]])

    def run_check(self, **change):
        docs = dict(revised=self.quote('12', '1225.6'), changes=[self.sign()], purchases=[self.buy()],
                    deliveries=[self.hand()], returns=[self.hand(C, S, '1', '金额 100.05 元，待签认')])
        return check(self.quote(), **{**docs, **change})

    def test_consistent_deal(self):
        result = self.run_check()
        self.assertEqual(result['issues'], [])
        self.assertEqual(result['due'], Decimal('1225.60'))
        self.assertTrue(result['returns_unconfirmed'])

    def test_each_mistake_is_named(self):
        for change, words in [
            (dict(returns=[self.hand(S, C, '1', '金额 100.05 元')]), ['退货清单：移交单位', '退货清单：接收单位']),
            (dict(returns=[self.hand(C, S, '1', '金额 99 元')]), ['退货清单：金额']),
            (dict(returns=[self.hand(C, S, '13', '金额 1300.65 元')]), ['退货清单：M1 退 13']),
            (dict(deliveries=[self.hand(C, S)]), ['交付清单：移交单位', '交付清单：接收单位']),
            (dict(deliveries=[self.hand(quantity='11')]), ['交付清单：M1 数量 11']),
            (dict(deliveries=[self.hand(model='M2')]), ['交付清单：M1 数量 0', '交付清单：M2 数量 12', '退货清单：M1 退 1']),
            (dict(purchases=[self.buy('10')]), ['采购单：M1 数量 10']),
            (dict(purchases=[self.buy(buyer=C)]), ['采购单：采购方']),
            (dict(changes=[self.sign('增加 200 元')]), ['变更：报价差额']),
            (dict(changes=[]), ['变更：报价差额']),
            (dict(revised=self.quote('12', '1225.6', customer='另一客户')), ['变更后报价：客户']),
            (dict(deliveries=[self.hand(empty=True)], returns=[]), ['交付清单：没有明细', '交付清单：M1 数量 0']),
            (dict(returns=[self.hand(C, S, empty=True, note='金额 0 元')]), ['退货清单：没有明细']),
            (dict(purchases=[self.sheet({'B2': P, 'B3': S, 'G19': '0'})]), ['采购单：没有明细', '采购单：M1 数量 0']),
            (dict(deliveries=[self.hand(unit='箱')]), ['交付清单：M1 单位应为 只，写的是 箱']),
            (dict(deliveries=[self.hand(unit='')]), ['交付清单：M1 单位应为 只，写的是 空']),
            (dict(returns=[self.hand(C, S, '1', '金额 100.05 元', unit='箱')]), ['退货清单：M1 单位']),
            (dict(purchases=[self.buy(unit='箱')]), ['采购单：M1 单位']),
            (dict(purchases=[self.buy(G19='1960')]), ['采购单：G19 应为 960']),
            (dict(purchases=[self.buy(G7='1200.6', G19='1200.6')]), ['采购单：G7 应为 960', '采购单：G19 应为 960']),
            (dict(purchases=[self.buy(G19='')]), ['采购单：G19 应为 960']),
        ]:
            issues = self.run_check(**change)['issues']
            self.assertEqual(len(issues), len(words), issues)
            for issue, word in zip(issues, words):
                self.assertTrue(issue.startswith(word), (issue, word))

    def test_documents_not_given_are_not_checked(self):
        self.assertEqual(self.run_check(purchases=[], deliveries=[], returns=[])['issues'], [])

    def test_split_deliveries_add_up(self):
        self.assertEqual(self.run_check(deliveries=[self.hand(quantity='5'), self.hand(quantity='7')])['issues'], [])

    def test_unreadable_facts_stop(self):
        for change in (dict(changes=[self.sign('费用另议')]), dict(revised=self.quote('12', '1225.7')),
                       dict(deliveries=[self.hand(model='')])):
            with self.assertRaises(ValueError):
                self.run_check(**change)


if __name__ == '__main__':
    unittest.main()
