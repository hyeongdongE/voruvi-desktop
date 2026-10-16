"""Deterministic service evidence semantics; no service management commands."""
import copy
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from deploy.authority import service_preservation as services


def snapshot():
    units = {name: {"Id": name, "LoadState": "loaded", "Type": "simple", "ActiveState": "active",
        "SubState": "running", "Result": "success", "MainPID": "123", "InvocationID": "old",
        "NRestarts": "0", "configuration": {"unit": {"sha256": "a" * 64}}} for name in services.UNITS}
    units[services.HARVEST].update(Type="oneshot", ActiveState="inactive", SubState="dead", MainPID="0",
        ExecMainCode="1", ExecMainStatus="0", TriggeredBy=services.TIMER,
        ExecMainStartTimestampMonotonic="10", ExecMainExitTimestampMonotonic="20")
    return {"schema_version": 1, "host": "TEST", "uid": 1001, "boot_id": "test-boot",
        "captured_us": 1000, "monotonic_us": 100, "monotonic_end_us": 110, "units": units,
        "timer": {"Unit": services.HARVEST, "ActiveState": "active", "LastTriggerUSecMonotonic": "9",
                  "configuration": {"timer": {"sha256": "b" * 64}}},
        "journal_status": "CHECKED", "manager_failures": []}


def cycle():
    before = snapshot(); after = copy.deepcopy(before)
    after.update(captured_us=2000, monotonic_us=200, monotonic_end_us=300)
    after["timer"]["LastTriggerUSecMonotonic"] = "150"
    after["units"][services.HARVEST].update(InvocationID="new", ExecMainStartTimestampMonotonic="160",
                                          ExecMainExitTimestampMonotonic="190")
    return before, after


class ServicePreservationTests(unittest.TestCase):
    def test_legitimate_unit_link_and_target_change_are_both_recorded(self):
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder);target=root/'unit';target.write_text('TEST UNIT')
            link=root/'service';link.symlink_to(target)
            old=services._configuration({'FragmentPath':str(link)})
            self.assertEqual(old[str(link)]['symlink_target'],str(target))
            target.write_text('CHANGED UNIT')
            self.assertNotEqual(old,services._configuration({'FragmentPath':str(link)}))

    def test_actual_timer_property_uses_uint64_not_systemctl_formatted_duration(self):
        raw = "Id="+services.TIMER+"\nLoadState=loaded\nLastTriggerUSecMonotonic=1month 3w\n"
        with patch.object(services, "_run", side_effect=[raw, "t 4972890055358"]), \
             patch.object(services, "_configuration", return_value={"test": {"sha256": "x"}}):
            self.assertEqual(services._unit(services.TIMER)["LastTriggerUSecMonotonic"], "4972890055358")

    def test_exact_unchanged_and_preexisting_dispatcher_failure_are_separate(self):
        before = snapshot(); before["units"][services.UNITS[2]].update(ActiveState="failed", SubState="failed", Result="exit-code")
        after = copy.deepcopy(before)
        result = services.compare(before, after)
        self.assertEqual(result["status"], "PRESERVATION_CHECK_PASS")
        self.assertIn("EXISTING_FAILURE_UNCHANGED", [x["classification"] for x in result["observations"]])
        self.assertEqual(result["old_c_result"], "UNCHANGED")

    def test_timer_success_is_not_long_running_restart_and_never_rewrites_baseline(self):
        before, after = cycle(); original = copy.deepcopy(before)
        result = services.compare(before, after)
        self.assertEqual(result["status"], "PRESERVATION_CHECK_PASS")
        self.assertIn("EXPECTED_TIMER_ONESHOT_CYCLE", [x["classification"] for x in result["observations"]])
        self.assertEqual(before, original)

    def test_long_running_invocation_pid_restart_or_failure_change_denied(self):
        for field, value in (("InvocationID", "new"), ("MainPID", "999"), ("NRestarts", "1"), ("Result", "exit-code")):
            before, after = cycle(); after["units"][services.UNITS[0]][field] = value
            self.assertEqual(services.compare(before, after)["status"], "DENY_OR_INCOMPLETE")

    def test_changed_service_or_timer_configuration_denied(self):
        for kind in ("service", "timer"):
            before, after = cycle()
            target = after["timer"] if kind == "timer" else after["units"][services.HARVEST]
            target["configuration"] = {"unit": {"sha256": "changed"}}
            self.assertEqual(services.compare(before, after)["status"], "DENY_OR_INCOMPLETE")

    def test_failed_running_or_unattributed_oneshot_not_excused(self):
        for field, value in (("Result", "exit-code"), ("ActiveState", "active"), ("ExecMainStatus", "1"),
                             ("TriggeredBy", ""), ("NRestarts", "1")):
            before, after = cycle(); after["units"][services.HARVEST][field] = value
            self.assertEqual(services.compare(before, after)["status"], "DENY_OR_INCOMPLETE")

    def test_old_cycle_cannot_explain_new_invocation(self):
        before, after = cycle(); after["timer"]["LastTriggerUSecMonotonic"] = "9"
        self.assertEqual(services.compare(before, after)["status"], "DENY_OR_INCOMPLETE")

    def test_failure_in_interval_cannot_be_hidden_by_later_success(self):
        before, after = cycle(); after["manager_failures"] = [{"unit": services.HARVEST}]
        self.assertEqual(services.compare(before, after)["status"], "DENY_OR_INCOMPLETE")

    def test_missing_journal_or_legacy_before_json_incomplete(self):
        before, after = cycle(); after["journal_status"] = "NOT_REQUESTED"
        self.assertEqual(services.compare(before, after)["status"], "DENY_OR_INCOMPLETE")
        self.assertEqual(services.compare({"services": "legacy"}, after)["status"], "DENY_OR_INCOMPLETE")

    def test_other_boot_or_host_or_uid_not_same_observation(self):
        for key in ("boot_id", "host", "uid"):
            before, after = cycle(); after[key] = "other"
            self.assertEqual(services.compare(before, after)["status"], "DENY_OR_INCOMPLETE")

    def test_successful_oneshot_exception_does_not_apply_to_other_unit(self):
        before, after = cycle(); after["units"][services.UNITS[0]].update(Type="oneshot", InvocationID="new")
        self.assertEqual(services.compare(before, after)["status"], "DENY_OR_INCOMPLETE")

    def test_readonly_command_environment_and_bounds(self):
        with patch.object(services.subprocess, "run") as run:
            run.return_value.stdout = "OK"
            self.assertEqual(services._run("/usr/bin/systemctl", "--user", "show", services.HARVEST), "OK")
            self.assertNotIn("HOME", run.call_args.kwargs["env"])
            self.assertEqual(run.call_args.kwargs["timeout"], 10)
            run.return_value.stdout = "X" * 65537
            with self.assertRaises(ValueError): services._run("/usr/bin/systemctl")
