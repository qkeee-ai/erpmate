"""The test-only eval requester (core/eval_session_identity.py). The value is bound through a fake of Hermes'
`bound_client_env()` (the installed reader seam), never through os.environ, except in the one test that proves
os.environ is ignored."""
import os
import tempfile
import unittest
from unittest.mock import patch

from qkeee_erp_plugin.qkeee_erp.core import client as ec
from qkeee_erp_plugin.qkeee_erp.core import eval_session_identity as esi
from qkeee_erp_plugin.qkeee_erp.core import kanban_origin

EMAIL = "eval-hr-manager@qkeee.in"
ON = {"eval_identity": True, "active_env": "demo_erp"}


class EvalRequesterTests(unittest.TestCase):
    def setUp(self):
        self.bound = {esi.REQUESTER_ENV: EMAIL}
        self.settings = dict(ON)
        self.session = {"HERMES_SESSION_PLATFORM": "local"}
        esi._logged.clear()
        esi.set_bound_env_reader(lambda: self.bound)
        esi.set_settings_reader(lambda: self.settings)
        ec.set_session_env_reader(lambda name, default="": self.session.get(name, default))
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = tmp.name
        patcher = patch.dict("os.environ", {"HERMES_HOME": self.home}, clear=False)
        patcher.start()
        self.addCleanup(patcher.stop)
        for k in ("HERMES_KANBAN_TASK", "QKEEE_ERP_EVAL_REQUESTER", "QKEEE_ERP_FAULT_INJECT"):
            os.environ.pop(k, None)
        self.addCleanup(ec.set_session_env_reader, None)
        self.addCleanup(esi.set_bound_env_reader, None)
        self.addCleanup(esi.set_settings_reader, None)

    def test_all_conditions_met_gives_the_requester(self):
        self.assertEqual(ec._session_sender_email(), EMAIL)
        self.assertEqual(ec.resolve_requested_by(""), EMAIL)
        who = ec.session_identity()
        self.assertEqual((who["resolved_sender_email"], who["sender_source"]), (EMAIL, "eval_requester"))

    def test_tool_tag_demo_erp_counts(self):
        self.settings = {"eval_identity": True}
        self.assertEqual(ec._session_sender_email("demo_erp"), EMAIL)

    def test_use_is_logged(self):
        with self.assertLogs(esi.logger, "INFO") as cm:
            ec._session_sender_email()
        self.assertIn(EMAIL, cm.output[0])

    def test_use_is_logged_once_per_session(self):
        with self.assertLogs(esi.logger, "INFO") as cm:
            for _ in range(3):
                ec._session_sender_email()
                ec.resolve_requested_by("")
        self.assertEqual(len(cm.output), 1)

    def test_tag_is_passed_to_the_gate(self):
        """With no active_env, only a passed tag can enable the path; the callers hand it down."""
        self.settings = {"eval_identity": True}
        self.assertEqual(ec.resolve_requested_by("", "demo_erp"), EMAIL)
        self.assertEqual(ec.session_identity("demo_erp")["resolved_sender_email"], EMAIL)
        self.assertEqual(ec.resolve_requested_by(""), "")
        self.assertIsNone(ec.session_identity()["resolved_sender_email"])

    # one negative test per condition
    def test_setting_absent(self):
        self.settings = {"active_env": "demo_erp"}
        self.assertEqual(ec._session_sender_email(), "")

    def test_setting_not_exactly_true(self):
        for v in ("true", 1, "yes", None, False):
            self.settings = {"eval_identity": v, "active_env": "demo_erp"}
            self.assertEqual(ec._session_sender_email(), "", v)

    def test_no_settings_reader(self):
        esi.set_settings_reader(None)
        self.assertEqual(ec._session_sender_email(), "")

    def test_other_active_tag(self):
        self.settings = {"eval_identity": True, "active_env": "prod"}
        self.assertEqual(ec._session_sender_email(), "")

    def test_other_tool_tag_wins_over_active_env(self):
        self.assertEqual(ec._session_sender_email("prod"), "")

    def test_other_platforms(self):
        for p in ("google_chat", "email", "cli", ""):
            self.session = {"HERMES_SESSION_PLATFORM": p}
            self.assertEqual(ec._session_sender_email(), "", p)

    def test_value_only_in_os_environ(self):
        self.bound = {}
        with patch.dict("os.environ", {esi.REQUESTER_ENV: EMAIL}):
            self.assertEqual(ec._session_sender_email(), "")

    def test_non_matching_addresses(self):
        for v in ("nikhil@qkeee.in", EMAIL + " extra", EMAIL + "\n", "eval-HR@qkeee.in", "Eval-hr@qkeee.in",
                  "eval-hr@qkeee.in.evil.com", "eval-@qkeee.in", "eval-" + "a" * 41 + "@qkeee.in", "", None, 5):
            self.bound = {esi.REQUESTER_ENV: v}
            self.assertEqual(ec._session_sender_email(), "", repr(v))

    def test_missing_hermes_import_is_off(self):
        esi.set_bound_env_reader(None)  # real import path; Hermes is not installed here
        self.assertEqual(ec._session_sender_email(), "")

    def test_reader_that_raises_is_off(self):
        def boom():
            raise RuntimeError("x")
        esi.set_bound_env_reader(boom)
        self.assertEqual(ec._session_sender_email(), "")

    # never overrides a real sender
    def test_session_sender_wins(self):
        self.session["HERMES_SESSION_USER_ID"] = "real@org.com"
        self.assertEqual(ec._session_sender_email(), "real@org.com")
        self.assertEqual(ec.session_identity()["sender_source"], "session")

    def test_kanban_origin_wins(self):
        kanban_origin.record_origin(kanban_origin.default_store_path(self.home), "t_k",
                                    {"platform": "google_chat", "user_id": "nikhil@org.com"})
        with patch.dict("os.environ", {"HERMES_KANBAN_TASK": "t_k"}):
            self.assertEqual(ec._session_sender_email(), "nikhil@org.com")
            self.assertEqual(ec.session_identity()["sender_source"], "kanban_origin")

    def test_gate_refuses_other_requester_for_eval_sender(self):
        with self.assertRaises(ec.UnvalidatedProdRequesterError):
            ec._require_bound_requester("demo_erp", "someone@qkeee.in", "x", lambda *a, **k: None)


class FaultInjectTests(unittest.TestCase):
    def setUp(self):
        self.bound = {esi.FAULT_ENV: "erp_error"}
        self.settings = dict(ON)
        self.platform = "local"
        esi.set_bound_env_reader(lambda: self.bound)
        esi.set_settings_reader(lambda: self.settings)
        ec.set_session_env_reader(lambda name, default="": self.platform if name == "HERMES_SESSION_PLATFORM" else default)
        self.addCleanup(ec.set_session_env_reader, None)
        self.addCleanup(esi.set_bound_env_reader, None)
        self.addCleanup(esi.set_settings_reader, None)
        os.environ.pop(ec.FAULT_INJECT_ENV, None)

    def _fault(self, tag="demo_erp"):
        with patch.object(ec, "_audit_insert", return_value="L1") as ins, patch.object(ec, "_audit_submit"):
            try:
                ec._inject_read_fault({"tag": tag}, "Bin", None, "u@x", "s", "d", "c", None, False)
            except ec.ERPNextAPIError:
                return True
            self.assertFalse(ins.called)
            return False

    def test_bound_value_injects(self):
        self.assertTrue(self._fault())

    def test_setting_off(self):
        self.settings = {"active_env": "demo_erp"}
        self.assertFalse(self._fault())

    def test_other_tag(self):
        self.assertFalse(self._fault("prod"))

    def test_other_platform(self):
        self.platform = "google_chat"
        self.assertFalse(self._fault())

    def test_other_value(self):
        self.bound = {esi.FAULT_ENV: "x"}
        self.assertFalse(self._fault())

    def test_os_environ_still_works(self):
        self.bound = {}
        with patch.dict("os.environ", {ec.FAULT_INJECT_ENV: "erp_error"}):
            self.assertTrue(self._fault())


if __name__ == "__main__":
    unittest.main()
