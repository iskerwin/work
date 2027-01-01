from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch
from zipfile import ZipFile

from tools.content import fingerprint
from tools.proof import Preview, changed_pages, compare, render, verdict
from tools.review import CHECKS, event, report, TEMPLATE_REASONS


class Proof(TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.master = self.root / "master.docx"
        self.final = self.root / "final.docx"
        self.key = "word/document.xml/p1"
        self.manual = dict.fromkeys(["选版", "内容", "样式", "结构", "版式", "分页", "打印"], True)

    def word(self, path, text, size=22):
        with ZipFile(path, "w") as archive:
            archive.writestr("word/document.xml",
                f'<document><p><r><rPr><sz val="{size}"/></rPr><t>{text}</t></r></p></document>')

    def sheet(self, path, cell):
        with ZipFile(path, "w") as archive:
            archive.writestr("xl/workbook.xml", "<workbook/>")
            archive.writestr("xl/worksheets/sheet1.xml",
                '<worksheet><sheetData><row><c r="A1" t="inlineStr"/><c r="B1">' +
                cell + '</c></row></sheetData></worksheet>')

    def test_fields_and_style(self):
        self.word(self.master, "{{name}}")
        self.word(self.final, "示例", 24)
        check = compare(self.master, self.final, expected={self.key:"示例"})
        self.assertEqual(check.changes, (self.key + "/格式",))
        self.assertEqual(verdict(check, self.master, self.final), "失败")
        self.assertTrue(compare(self.master, self.final, expected={self.key:"其他"}).issues)
        self.word(self.final, "{{name}}")
        self.assertTrue(compare(self.master, self.final).issues)
        with self.assertRaises(ValueError):
            compare(self.master, self.final, expected={self.key + "/格式":"skip"})

    def test_style_and_structure_require_separate_checks(self):
        self.word(self.master, "示例")
        self.word(self.final, "示例", 24)
        check = compare(self.master, self.final)
        args = dict(previews=(Preview(check.master,"base",("a",)), Preview(check.final,"final",("b",))),
                    reviewed=(("a",),("b",)), accepted=(self.key + "/格式",))
        for item in ("样式", "结构"):
            manual = self.manual.copy()
            manual.pop(item)
            self.assertEqual(verdict(check,self.master,self.final,manual=manual,**args), "漏检")
            manual[item] = False
            self.assertEqual(verdict(check,self.master,self.final,manual=manual,**args), "失败")

    def test_template_feedback_counts_deliveries_and_rounds(self):
        rows = []
        for status in ("通过", "失败"):
            first = event(dict(task="报价",event="交付",checks=dict(dict.fromkeys(CHECKS,"通过"), 模板=status),
                               **({"template_basis":"工具比对"} if status == "通过" else {})))
            fix = dict(id=first["id"],task="报价",event="纠错",correction="模板")
            rows.extend([first,dict(fix, v=2),event(dict(fix,template_reason="样式偏差"))])
        result = report(rows)
        self.assertEqual(result["模板通过后纠错笔数"],1)
        self.assertEqual(result["模板纠错未细分"],2)
        self.assertEqual(result["纠错·模板"],4)

    def test_review_binds_all_pages_and_final_file(self):
        self.word(self.master, "{{name}}")
        self.word(self.final, "示例")
        check = compare(self.master, self.final, expected={self.key:"示例"})
        self.assertFalse(check.changes)
        previews = (Preview(check.master,"base",("a",)), Preview(check.final,"final",("b","c")))
        self.assertEqual(changed_pages(*previews), (1,2))
        args = dict(previews=previews, manual=self.manual, reviewed=(("a",),("b",)))
        self.assertEqual(verdict(check,self.master,self.final,**args), "漏检")
        args["reviewed"] = (("a",),("b","c"))
        self.assertEqual(verdict(check,self.master,self.final,**args), "通过")
        self.word(self.final, "改稿")
        self.assertEqual(verdict(check,self.master,self.final,**args), "待复核")
        pdf = self.final.with_suffix(".pdf")
        pdf.touch()
        with self.assertRaisesRegex(ValueError, "文件已变更"):
            render(self.final, pdf, self.root/"pages", exported_from=check.final)

    @patch("tools.proof.subprocess.run")
    def test_incomplete_rasterization(self, run):
        self.word(self.final, "示例")
        pdf = self.final.with_suffix(".pdf")
        pdf.touch()
        run.return_value.stdout = b"Pages: 2\n"
        with self.assertRaisesRegex(ValueError, "预览缺失"):
            render(self.final, pdf, self.root/"pages", exported_from=fingerprint(self.final))

    def test_formula_and_cache(self):
        a,b = self.root/"a.xlsx", self.root/"b.xlsx"
        self.sheet(a, "<f>1+1</f><v>2</v>")
        self.sheet(b, "<v>2</v>")
        self.assertIn("xl/worksheets/sheet1.xml/B1/公式", compare(a,b).changes)
        self.sheet(b, "<f>1+1</f>")
        self.assertTrue(compare(a,b).issues)
        self.sheet(b, "<f>1+1</f><v>2</v>")
        check = compare(a,b)
        self.assertFalse(check.issues)
        self.assertEqual(verdict(check,a,b,manual=dict(self.manual,重算=False)), "失败")

    def test_anonymous_reasons_do_not_duplicate_corrections(self):
        first = event(dict(task="合同",event="交付",checks=dict.fromkeys(CHECKS,"漏检")))
        def correction(reason):
            return event(dict(id=first["id"],task="合同",event="纠错",
                              correction="模板",template_reason=reason))
        fixes = [correction(reason) for reason in TEMPLATE_REASONS]
        result = report([first,*fixes])
        self.assertEqual(result["纠错·模板"],len(fixes))
        self.assertEqual(result["模板细分·纠错·字段遗漏"],1)
        self.assertEqual(result["改进候选"],["纠错·模板"])
        with self.assertRaises(ValueError):
            correction("任意文本")
