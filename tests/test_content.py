import json
import tempfile
import unittest
from pathlib import Path

from tools.content import fingerprint, matches, project_names


class Evidence(unittest.TestCase):
    def test_identity_and_scope(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            folder = root/'A'/'甲'
            folder.mkdir(parents=True)
            file = folder/'旧名.xlsx'
            file.write_bytes(b'example')
            incoming = root/'different.xlsx'
            incoming.write_bytes(file.read_bytes())
            idx = root/'index.json'
            row = dict(area='项目资料', path='A/甲/旧名.xlsx', hash=fingerprint(file), name='报价单_甲_内部.xlsx')
            idx.write_text(json.dumps([row]))
            config = root/'settings.toml'
            config.write_text('work_root='+json.dumps(str(root)))
            self.assertEqual(matches(incoming,root/'A',idx),[row])
            self.assertEqual(matches(incoming,root/'B',idx),[])
            self.assertEqual(project_names(folder,idx,config)[file.name],row['name'])
            file.write_bytes(b'changed')
            self.assertEqual(matches(incoming,root/'A',idx),[])
            with self.assertRaises(ValueError):
                project_names(folder,idx,config)

    def test_flat_evidence_is_scoped(self):
        from tools.content import evidence
        with tempfile.TemporaryDirectory() as d:
            root = Path(d).resolve()
            rows = []
            for name in ['甲','乙']:
                path = root/'01_客户项目'/name/'方案.md'
                path.parent.mkdir(parents=True)
                path.write_text('sample')
                rows.append(dict(path=str(path.relative_to(root)),name=path.name,hash=fingerprint(path)))
            index = root/'index.json'
            index.write_text(json.dumps(rows))
            found = evidence(root/'01_客户项目/甲', '方案', index, work_root=root)
            self.assertEqual([item['source'] for item in found], [rows[0]['path']])
