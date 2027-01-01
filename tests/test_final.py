import unittest
from tools.check_public import allowed
from tools.review import CHECKS, event, report
from tools.core import candidate


class Delivery(unittest.TestCase):
    def test_metrics_and_outcomes(self):
        first = event(dict(task="归档", event="交付", confirmations=2, questions=1, lookup_ms=40,
                           selected_wrong=False, checks=dict.fromkeys(CHECKS,"通过"), template_basis="工具比对"))
        second = event(dict(task="报价", event="交付", lookup_ms=80, selected_wrong=True, checks=dict.fromkeys(CHECKS,"漏检")))
        result = report([first, second, dict(first, event="纠错", correction="归档", questions=0,
                                             confirmations=0), dict(first, event="认可", questions=0,
                                                                   confirmations=0)])
        self.assertEqual(result["定位中位毫秒"], 60)
        self.assertEqual(result["选错"], 1)
        self.assertEqual(result["返工轮次/交付"], "1/2")
        self.assertEqual(result["必要确认"], 2)
        self.assertEqual(result["归档通过率"], "1/2")
        self.assertEqual(result["首次通过"], "0/1")
        self.assertEqual(result["待确认"], 1)
        with self.assertRaises(ValueError):
            event(dict(task="合同", event="交付", selected_wrong="客户"))

    def test_failed_check_is_not_first_pass(self):
        for status, want in [("失败", "0/1"), ("通过", "1/1")]:
            row = event(dict(task="文档", event="交付", checks=dict(dict.fromkeys(CHECKS,"通过"), 模板=status),
                              **({"template_basis":"逐页核对"} if status == "通过" else {})))
            self.assertEqual(report([row, dict(row, event="认可")])["首次通过"], want)

    def test_reject_private_examples(self):
        self.assertFalse(allowed("examples/projects.toml", 'project=[{id="demo"}]'))
        self.assertFalse(allowed("examples/company.toml", '[invoice]\naccount="sample"'))
        self.assertFalse(allowed("tests/fixture.py", "/" + "Users" + "/demo/file"))
        self.assertFalse(allowed("README.md", "1" * 13))

    def test_internal_date(self):
        self.assertEqual(candidate("甲_报价表_内部.xlsx", "甲", "20010101"), "报价单_甲_20010101_内部.xlsx")

    def test_source_evidence(self):
        from pathlib import Path
        from tempfile import TemporaryDirectory
        from tools.content import evidence, fingerprint
        import json
        with TemporaryDirectory() as d:
            root = Path(d).resolve()
            company = root/"甲"
            company.mkdir()
            src = company/"A1.pdf"
            src.write_bytes(b"sample")
            index = root/"index"
            row = dict(path="甲/A1.pdf", name=src.name, aliases=["数智消防_样品.pdf"],
                       flags=["内部"], hash=fingerprint(src), keys={"Wi-Fi": 4})
            index.write_text(json.dumps([row, dict(row, path="乙/A1.pdf")]))
            result = evidence(company, "智慧消防 wifi", index)
            self.assertEqual(len(result), 1)
            self.assertFalse(result[0]["external_approval"])
            self.assertEqual(result[0]["locations"], {"Wi-Fi": 4})
            self.assertEqual(result[0]["restrictions"], ["内部"])
            src.write_bytes(b"revision")
            with self.assertRaises(ValueError):
                evidence(company, "wifi", index)
