import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from tools import bridge, inventory
from tools.core import config


class Boundary(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.base = Path(temp.name).resolve()
        self.root = self.base/'Work Space'
        self.group = self.root/'01_客户项目'
        self.state = self.base/'state'
        self.projects = self.base/'projects.toml'
        for path in [self.group/'甲', self.group/'乙', self.base/'companies', self.base/'Notes']:
            path.mkdir(parents=True)
        (self.base/'companies/demo.toml').write_text(
            (Path(__file__).resolve().parents[1]/'examples/company.toml').read_text())
        (self.base/'settings.toml').write_text('migration="preview"\nworkbuddy_enabled=false\n'
            f'work_root="{self.root}"\nobsidian_root="{self.base}/Notes"')
        self.projects.write_text(self.row())

    def row(self, uid='a', name='甲', confirmed='true', site=''):
        return (f'[[project]]\nid="{uid}"\nfolder="01_客户项目/{name}"\ncompany="demo"\n'
                f'pm=""\nsite="{site}"\nconfirmed={confirmed}\nroles={{quote="demo"}}\n')

    def test_collision(self):
        self.projects.write_text(self.row()+self.row('b','./甲')+self.row('c','乙'))
        with self.assertRaises(ValueError):
            config(self.base)
        data = bridge.dashboard(self.base)
        self.assertEqual(data['owners'], {'乙':'demo'})
        self.assertIn('甲', data['issues'])

    def test_link_collision(self):
        (self.group/'丙').symlink_to(self.group/'甲')
        self.projects.write_text(self.row()+self.row('b','丙'))
        with self.assertRaises(ValueError):
            config(self.base)
        self.assertFalse(bridge.dashboard(self.base)['owners'])

    def test_pending(self):
        self.projects.write_text(self.row(confirmed='false'))
        row = bridge.inventory(self.base)[0][0]
        self.assertEqual(row['roles'], {})
        self.assertIsNone(row['company'])

    def test_missing_site(self):
        self.projects.write_text(self.row(site='Projects/甲.md')+self.row('b','乙'))
        self.assertEqual(bridge.dashboard(self.base)['owners'], {'乙':'demo'})
        with self.assertRaises(ValueError):
            bridge.inventory(self.base)

    def test_history(self):
        (self.group/'旧版本').mkdir()
        self.projects.write_text(self.row('b','旧版本'))
        self.assertFalse(bridge.dashboard(self.base)['owners'])
        self.assertFalse(bridge.inventory(self.base)[0][0]['roles'])

    def test_home(self):
        s = self.base/'settings.toml'
        s.write_text(s.read_text().replace(str(self.base),'~'))
        with patch.dict('os.environ', HOME=str(self.base)):
            self.assertEqual(bridge.dashboard(self.base)['owners'],{'甲':'demo'})
            inventory.refresh(self.base,self.state)

    def test_retry(self):
        (self.root/'a.md').touch()
        with patch.object(inventory,'inspect_file',side_effect=[OSError(),'合同']) as extract:
            old,_ = inventory.scan(self.root,{})
            new,_ = inventory.scan(self.root,old)
            self.assertEqual(new['a.md']['tags'],['合同'])
            self.assertEqual(extract.call_count,2)

    def test_protected(self):
        for name in ['甲/历史版本','乙/旧版本','甲/凭据','乙/归档','07_内部行政','08_费用报销']:
            path = self.root/name/'a.md'
            path.parent.mkdir(parents=True)
            path.write_text('合同')
        with patch.object(inventory,'inspect_file',return_value='合同') as extract:
            rows,_ = inventory.scan(self.root,{})
            extract.assert_not_called()
            for row in rows.values():
                row.update(method='抽取文字', tags=['合同'])
            rows,_ = inventory.scan(self.root,rows)
            self.assertTrue(all(r['method']=='受保护' and not r['tags'] for r in rows.values()))

    def test_restore(self):
        inventory.refresh(self.base,self.state)
        target = self.state/'inventory.json'
        first = target.read_bytes()
        (self.root/'a.md').write_text('合同')
        with patch('tools.inventory.os.replace',side_effect=OSError()):
            with self.assertRaises(OSError):
                inventory.refresh(self.base,self.state)
        self.assertEqual(target.read_bytes(),first)
        inventory.refresh(self.base,self.state)
        self.assertNotEqual(target.read_bytes(),first)
        target.write_bytes(first)
        self.assertEqual(inventory.refresh(self.base,self.state)['total'],1)

    def test_old_paths(self):
        (self.root/'new.md').write_text('合同')
        rows,_ = inventory.scan(self.root,{})
        digest = rows['new.md']['hash']
        self.state.mkdir()
        p = self.state/'materials.json'
        raw = json.dumps([dict(path=f'old{i}',hash=digest if i<4 else '0'*64,
                               text='PRIVATE') for i in range(28)])
        p.write_text(raw)
        report = inventory.refresh(self.base,self.state)
        self.assertEqual(report['reviewed'],0)
        self.assertEqual(report['references'],{'同指纹待核':4,'未找到':24})
        self.assertNotIn('PRIVATE',str(report))
        self.assertEqual(p.read_text(),raw)

    def test_repeated_id(self):
        self.projects.write_text(self.row()+self.row('a','乙')+self.row('c','丙'))
        (self.group/'丙').mkdir()
        with self.assertRaises(ValueError):
            config(self.base)
        self.assertEqual(bridge.dashboard(self.base)['owners'],{'丙':'demo'})

    def test_evidence_home(self):
        from tools.content import evidence, fingerprint
        file = self.group/'甲/方案.md'
        file.write_text('demo')
        idx = self.base/'idx.json'
        idx.write_text(json.dumps([dict(path=str(file.relative_to(self.root)),
                                      name=file.name,hash=fingerprint(file))]))
        with patch.dict('os.environ', HOME=str(self.base)):
            result = evidence(file.parent,'方案',idx,work_root='~/Work Space')
            self.assertFalse(result[0]['external_approval'])

    def test_permanent_failure(self):
        file = self.root/'a.md'
        file.write_text('test')
        with patch.object(inventory,'inspect_file',side_effect=OSError()) as extract:
            rows = {}
            for _ in range(2):
                rows,_ = inventory.scan(self.root,rows)
                self.assertEqual(rows['a.md']['method'],'需复核')
            self.assertEqual(extract.call_count,2)

    def test_pending_batch(self):
        self.projects.write_text(''.join(self.row(f'p{i}',str(i),'false') for i in range(11)))
        for i in range(11):
            (self.group/str(i)).mkdir()
        rows,_ = bridge.inventory(self.base)
        self.assertEqual(len(rows),11)
        self.assertTrue(all(not r['roles'] and not r['company'] for r in rows))
        self.assertFalse(bridge.dashboard(self.base)['owners'])
