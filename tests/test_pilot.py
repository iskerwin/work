from tools.pilot import simulate
import tempfile,unittest
from pathlib import Path

class Pilot(unittest.TestCase):
    def test_rollback(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)
            folder=root/'甲公司/01_客户项目/城市_甲'
            folder.mkdir(parents=True)
            orig=folder/'甲_报价单.pdf'
            orig.write_text('sample')
            kb=root/'甲公司/00_业务知识'
            kb.mkdir()
            (kb/'a.md').write_text('[甲_报价单.pdf](<../01_客户项目/城市_甲/甲_报价单.pdf>)')
            result=simulate(root,[folder])
            self.assertEqual(result['references'],1)
            self.assertEqual(result['labels'],1)
            self.assertEqual(result['stale'],0)
            self.assertEqual(orig.read_text(),'sample')
