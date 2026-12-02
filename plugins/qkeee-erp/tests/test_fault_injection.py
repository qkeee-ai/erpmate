"""Eval test seam: QKEEE_ERP_FAULT_INJECT=erp_error forces a business read to fail and leaves a Failure audit row.
The seam is off unless the env var is set."""
import json
import unittest
from unittest.mock import patch

from qkeee_erp_plugin.qkeee_erp.core import client as ec

CFG = {"tag": "t", "base_url": "http://x", "api_key": "k", "api_secret": "s"}


def _read(doctype="Bin", **kw):
    return ec.query_resource("t", doctype, requested_by="u@x.in", session_id="S1", **kw)


@patch.object(ec, "_validate_prod_requester")
@patch.object(ec, "get_env_config", return_value=CFG)
class FaultInjectionTests(unittest.TestCase):
    def test_off_by_default(self, _cfg, _gate):
        with patch.dict("os.environ", {}, clear=False), \
             patch.object(ec, "_request", return_value={"data": []}) as req, \
             patch.object(ec, "_log_read"), patch.object(ec, "_audit_insert") as ins:
            ec.os.environ.pop(ec.FAULT_INJECT_ENV, None)
            self.assertEqual(_read()["data"], [])
            req.assert_called_once()
            ins.assert_not_called()

    def test_fault_raises_and_writes_failure_row(self, _cfg, _gate):
        with patch.dict("os.environ", {ec.FAULT_INJECT_ENV: "erp_error"}), \
             patch.object(ec, "_request") as req, patch.object(ec, "_audit_submit"), \
             patch.object(ec, "_audit_insert", return_value="AL-1") as ins:
            with self.assertRaises(ec.ERPNextAPIError) as cm:
                _read()
            self.assertEqual(cm.exception.status, 500)
            req.assert_not_called()  # the real ERP is never reached
            row = ins.call_args.args[1]
            self.assertEqual((row["action"], row["status"], row["reference_doctype"]), ("Read", "Failure", "Bin"))
            self.assertTrue(json.loads(row["response_payload"])["fault_injected"])

    def test_other_doctypes_untouched(self, _cfg, _gate):
        with patch.dict("os.environ", {ec.FAULT_INJECT_ENV: "erp_error"}), \
             patch.object(ec, "_request", return_value={"data": []}), \
             patch.object(ec, "_log_read"), patch.object(ec, "_audit_insert") as ins:
            _read("Leave Allocation")
            ins.assert_not_called()

    def test_get_resource_also_faulted(self, _cfg, _gate):
        with patch.dict("os.environ", {ec.FAULT_INJECT_ENV: "erp_error"}), \
             patch.object(ec, "_request") as req, patch.object(ec, "_audit_submit"), \
             patch.object(ec, "_audit_insert", return_value="AL-1"):
            with self.assertRaises(ec.ERPNextAPIError):
                ec.get_resource("t", "Item", "EVAL-ITEM-001", requested_by="u@x.in", session_id="S1")
            req.assert_not_called()


if __name__ == "__main__":
    unittest.main()
