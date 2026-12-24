from pathlib import Path
from tools.bridge import inventory
import tempfile,unittest,json
class Bridge(unittest.TestCase):
    def test_unconfirmed_and_confirmed(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)
            for sub in ['companies','Work/c/01_客户项目/城_甲','Notes/Projects','Notes/PM/城_甲/任务']:
                (root/sub).mkdir(parents=True)
            (root/'Notes/PM/城_甲/项目概况.md').touch()
            (root/'Notes/PM/城_甲/任务/a.md').touch()
            (root/'Notes/Projects/城_甲.md').touch()
            (root/'companies/demo.toml').write_text((Path(__file__).resolve().parents[1]/'examples/company.toml').read_text())
            (root/'settings.toml').write_text('migration="preview"\nworkbuddy_enabled=false\nwork_root='+json.dumps(str(root/'Work'))+'\nobsidian_root='+json.dumps(str(root/'Notes')))
            row='[[project]]\nid="p1"\ncompany="demo"\nfolder="c/01_客户项目/城_甲"\npm="PM/城_甲"\nsite="Projects/城_甲.md"\nconfirmed='
            p=root/'projects.toml'
            p.write_text(row+'false')
            self.assertIsNone(inventory(root)[0][0]['pm'])
            p.write_text(row+'true')
            self.assertEqual(inventory(root)[0][0]['pm']['tasks'],1)
            (root/'Notes/Projects/乙.md').touch()
            p.write_text(row.replace('Projects/城_甲.md','Projects/乙.md')+'true')
            with self.assertRaisesRegex(ValueError,'site project name mismatch'):
                inventory(root)
            p.write_text(row.replace('PM/城_甲','../Work')+'true')
            with self.assertRaises(ValueError):inventory(root)
