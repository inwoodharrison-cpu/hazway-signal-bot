import unittest
from desk_accountability import roster, ROLES

class DeskRoleRoster(unittest.TestCase):
    def test_dappa_real_role_shares_existing_scan_worker(self):
        now=1000
        statuses={"dappa":{"status":"ok","last":995,"note":"Dappzway read"},"listener":{"status":"ok","last":994}}
        r=roster(statuses,{},{"run":"running"},{},{},True,now)
        self.assertEqual(r["total"],len(ROLES))
        self.assertEqual(r["roles"]["dappa"]["worker"],"run")
        self.assertEqual(r["roles"]["dappa"]["worker_state"],"running")
        self.assertEqual(r["roles"]["dappa"]["heartbeat"],"reported")
        self.assertLess(r["registered_worker_loops"],r["total"])
        self.assertIsNone(r["roles"]["dappa"]["evidence"]) # no separate timestamp proof
        r=roster(statuses,{},{"run":"running"},{},{},False,now)
        self.assertEqual(r["roles"]["dappa"]["heartbeat"],"off-session")
        r=roster(statuses,{},{"run":"stopped"},{},{},True,now)
        self.assertEqual(r["roles"]["dappa"]["heartbeat"],"worker stopped")
