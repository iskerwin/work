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

    def test_flat_directories_and_roles(self):
        from tools.bridge import dashboard
        from tools.inventory import unmapped
        with tempfile.TemporaryDirectory() as d:
            base = Path(d).resolve()
            work = base/'Work'
            for name in ['companies','Notes','Work/01_客户项目/城_甲','Work/01_客户项目/城_乙',
                         'Work/00_业务知识','Work/归档/01_客户项目/旧']:
                (base/name).mkdir(parents=True)
            (work/'00_业务知识/a.md').write_text('[缺件](<../03_技术资料/a.pdf>)')
            (base/'companies/demo.toml').write_text((Path(__file__).resolve().parents[1]/'examples/company.toml').read_text())
            (base/'settings.toml').write_text('migration="preview"\nworkbuddy_enabled=false\nwork_root='+
                json.dumps(str(work))+'\nobsidian_root='+json.dumps(str(base/'Notes')))
            path = base/'projects.toml'
            row = ('[[project]]\nid="a"\ncompany="demo"\nfolder="01_客户项目/城_甲"\n'
                   'pm=""\nsite=""\nroles={quote="demo"}\nconfirmed=')
            path.write_text(row+'false')
            self.assertEqual(dashboard(base)['owners'], {})
            self.assertIsNone(inventory(base)[0][0]['company'])
            path.write_text(row+'true')
            self.assertEqual(dashboard(base)['owners'], {'城_甲':'demo'})
            rows, missing = inventory(base)
            self.assertEqual(rows[0]['company'], 'demo')
            self.assertEqual(rows[0]['roles'], {'quote':'demo'})
            self.assertEqual(unmapped(work, rows), ['01_客户项目/城_乙'])
            self.assertEqual(missing, [dict(path='03_技术资料/a.pdf', count=1)])
            path.write_text(row.replace('quote="demo"', 'quote="unknown"')+'true')
            with self.assertRaisesRegex(ValueError, 'roles'):
                dashboard(base)
