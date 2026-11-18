"""Cross-project learning must observe the same real rule failure on each OS."""
from pathlib import Path
import tempfile
import unittest

from engineering_quality.conventions import check_conventions


class ConventionPathTests(unittest.TestCase):
    def test_feature_fetch_is_rejected_and_reported_with_portable_path(self):
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory);source=root/'src/features/TaskList.tsx'
            source.parent.mkdir(parents=True)
            source.write_text("export function Tasks(){ fetch('/api/tasks'); return <div/> }\n",encoding='utf-8')
            result=check_conventions(root,profile='react-ts')
            self.assertEqual(result['status'],'FAIL')
            self.assertIn('API_CLIENT_BOUNDARY',[f['rule'] for f in result['findings']])
            self.assertEqual(result['checked_files'],['src/features/TaskList.tsx'])

    def test_api_client_itself_is_not_treated_as_a_feature_component(self):
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory);source=root/'src/api/Client.tsx'
            source.parent.mkdir(parents=True)
            source.write_text("export const load=()=>fetch('/api/tasks');\n",encoding='utf-8')
            self.assertEqual(check_conventions(root,profile='react-ts')['status'],'PASS')
