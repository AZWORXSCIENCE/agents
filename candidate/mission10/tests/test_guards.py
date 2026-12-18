import unittest
from agent import strict_load,Reject,run

class GuardTests(unittest.TestCase):
    def test_strict_reader(self):
        for b in [b'{"a":1,"a":2}',b'{"a":NaN}',b'{"a":1e999}',b'{']:
            with self.assertRaises(Reject):strict_load(b)
    def test_invalid_plan_has_record_without_fake_digest(self):
        z=run(None)
        self.assertEqual(z["status"],"REJECTED_SCHEMA")
        self.assertIsNone(z["plan_digest"])
        self.assertEqual(z["resource_usage"]["steps_executed"],0)
