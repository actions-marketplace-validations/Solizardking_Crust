import unittest
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import sync_bounty_board

def slot(sid, account, login, status="active"):
    return {"slot_id": sid, "contributor_id": account, "contributor": login, "status": status}

class OneActiveBounty(unittest.TestCase):
    def test_distinct_accounts(self):
        sync_bounty_board.validate_ledger({"slots": [slot("one",1,"alice"),slot("two",2,"bob")]})
    def test_alias_same_id(self):
        with self.assertRaises(SystemExit):
            sync_bounty_board.validate_ledger({"slots": [slot("one",1,"old"),slot("two",1,"new")]})
    def test_case_insensitive_login(self):
        with self.assertRaises(SystemExit):
            sync_bounty_board.validate_ledger({"slots": [slot("one",1,"Alice"),slot("two",2,"alice")]})
    def test_prior_accepted_slot(self):
        sync_bounty_board.validate_ledger({"slots": [slot("one",1,"alice","accepted"),slot("two",1,"alice")]})
    def test_open_unassigned(self):
        sync_bounty_board.validate_ledger({"slots": [slot("one",None,None,"open")]})
    def test_active_without_id(self):
        with self.assertRaises(SystemExit):
            sync_bounty_board.validate_ledger({"slots": [slot("one",None,"alice")]})

if __name__ == "__main__":
    unittest.main()
