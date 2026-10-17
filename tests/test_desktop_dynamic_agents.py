import tempfile
import unittest
from pathlib import Path
from desktop_engine.service import DesktopEngine

class NativeDynamicAgentsTests(unittest.TestCase):
    def test_real_native_registry_is_source_backed_and_preview_stays_blocked(self):
        with tempfile.TemporaryDirectory() as tmp:
            engine=DesktopEngine(Path(tmp)/'profile')
            catalog=engine.dispatch('agents.list',{})
            self.assertGreaterEqual(len(catalog['agents']),16)
            self.assertTrue(any(a['agent_id']=='repo-analyst' for a in catalog['agents']))
            self.assertTrue(all(a['publisher_signature']=='NOT_IMPLEMENTED' for a in catalog['agents']))
            preview=engine.dispatch('plan.preview',{'instruction':'Read repository','criteria':['Explain actual files']})
            self.assertIn('repo.analyze',preview['agent_plan']['required_capabilities'])
            self.assertEqual(preview['agent_plan']['selected'],[])
            self.assertEqual(preview['agent_plan']['output_location'],'NOT_AVAILABLE');self.assertTrue(preview['agent_plan']['gaps']);self.assertEqual(preview['execution_status'],'BLOCKED')
            self.assertFalse((Path(tmp)/'profile/registry.key').exists())
    def test_native_profiles_cannot_read_other_registry_path_via_ipc(self):
        from desktop_engine.service import EngineError
        with tempfile.TemporaryDirectory() as tmp:
            engine=DesktopEngine(Path(tmp)/'one')
            with self.assertRaises(EngineError):engine.dispatch('agents.list',{'path':str(Path(tmp)/'two')})
