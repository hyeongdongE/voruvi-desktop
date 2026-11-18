"""Isolated desktop preference compatibility; no Provider or external service."""
import json
import tempfile
import unittest
from pathlib import Path
from desktop_engine.service import DesktopEngine, EngineError


class DesktopPreferenceTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.profile=Path(self.tmp.name)/'profile';self.engine=DesktopEngine(self.profile)

    def test_legacy_preferences_gain_safe_background_default_without_rewriting_original(self):
        old={'sidebar_collapsed':True,'notifications':False}
        file=self.profile/'preferences.json';file.write_text(json.dumps(old),encoding='utf-8');before=file.read_bytes()
        value=self.engine.preferences({});self.assertFalse(value['background_on_close']);self.assertTrue(value['sidebar_collapsed']);self.assertEqual(file.read_bytes(),before)

    def test_background_opt_in_persists_and_does_not_change_other_preferences(self):
        self.engine.save_preferences({'notifications':True})
        self.engine.save_preferences({'background_on_close':True})
        restored=DesktopEngine(self.profile).preferences({})
        self.assertTrue(restored['background_on_close']);self.assertTrue(restored['notifications']);self.assertFalse(restored['sidebar_collapsed'])

    def test_invalid_preference_input_is_rejected_without_mutating_saved_state(self):
        self.engine.save_preferences({'background_on_close':False});file=self.profile/'preferences.json';before=file.read_bytes()
        for bad in [{'background_on_close':'true'},{'background_on_close':1},{'allow_network':True},{'provider_budget':True}]:
            with self.assertRaises(EngineError):self.engine.save_preferences(bad)
            self.assertEqual(file.read_bytes(),before)

    def test_compact_layout_persists_and_layout_reset_leaves_background_and_notifications_unchanged(self):
        self.engine.save_preferences({'background_on_close':True,'notifications':True,'compact_layout':True,'sidebar_collapsed':True})
        value=DesktopEngine(self.profile).preferences({});self.assertTrue(value['compact_layout'])
        self.engine.save_preferences({'compact_layout':False,'sidebar_collapsed':False})
        value=DesktopEngine(self.profile).preferences({});self.assertFalse(value['compact_layout']);self.assertFalse(value['sidebar_collapsed']);self.assertTrue(value['background_on_close']);self.assertTrue(value['notifications'])


if __name__=='__main__':unittest.main()
