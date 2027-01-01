from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from zipfile import ZipFile

from tools.proof import compare
from tools.review import CHECKS, event, report


class Acceptance(TestCase):
    def test_evidence_and_feedback(self):
        data = dict(task="文档", event="交付", checks=dict.fromkeys(CHECKS, "通过"))
        for bad in (data, dict(data, template_basis="任意"), dict(data, checks={})):
            with self.assertRaises(ValueError):
                event(bad)
        row = event(dict(data, template_basis="工具比对"))
        fix = dict(task="文档", id=row["id"], event="纠错")
        for category in ("模板", "其他"):
            with self.assertRaises(ValueError):
                event(dict(fix, correction=category))
        style = event(dict(fix, correction="模板", template_reason="样式偏差"))
        other = event(dict(fix, correction="其他", other_reason="条款"))
        stats = report([row, style, style, other])
        self.assertEqual(stats["模板通过后纠错·工具比对"], 1)
        self.assertEqual(stats["其他细分·纠错·条款"], 1)
        self.assertEqual((stats["返工笔数"], stats["纠错"]), (1, 3))

    def test_omission_is_not_first_pass(self):
        checks = dict(dict.fromkeys(CHECKS, "通过"), 模板="漏检")
        row = event(dict(task="合同", event="交付", checks=checks))
        with self.assertRaises(ValueError):
            event(dict(task="合同", event="交付", checks=checks, template_basis="逐页核对"))
        self.assertEqual(report([row, dict(row, event="认可")])["首次通过"], "0/1")

    def test_sheet_changes_are_individually_visible(self):
        with TemporaryDirectory() as tmp:
            paths = [Path(tmp) / f"{n}.xlsx" for n in (2, 3)]
            for n, path in enumerate(paths, 2):
                with ZipFile(path, "w") as book:
                    book.writestr("xl/workbook.xml", '<workbook><definedNames>'
                                  f'<definedName name="_xlnm.Print_Area">A1:B{n}</definedName>'
                                  '</definedNames></workbook>')
                    book.writestr("xl/worksheets/sheet1.xml",
                                  f'<worksheet><cols><col width="{n}"/></cols>'
                                  f'<sheetData><row r="1" ht="{n}"/></sheetData>'
                                  f'<mergeCells><mergeCell ref="A1:B{n}"/></mergeCells>'
                                  f'<pageSetup scale="{n}0"/></worksheet>')
            changes = compare(*paths).changes
            for key in ("打印范围与标题", "列宽", "行尺寸/1", "合并区域", "打印设置"):
                self.assertTrue(any(key in change for change in changes), key)
