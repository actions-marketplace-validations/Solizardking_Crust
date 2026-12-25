import unittest
from unittest.mock import Mock
from studio.axiom_stream import snapshot, send, log_event, benchmark

class AxiomTests(unittest.TestCase):
    def test_default_off(self):
        opener = Mock()
        self.assertEqual(send([log_event("startup")], environ={}, opener=opener), {"enabled": False, "sent": 0})
        opener.open.assert_not_called()
    def test_canonical_snapshot(self):
        c = {"slots": [{"slot_id":"CQ-01", "status":"open", "reward_sol":0.25,
                        "contributor":"Example", "wallet":"PRIVATE-SAMPLE"}],
             "research": [{"track":"Bitcoin / Clarity", "revision":"a"*40, "pr":342, "title":"not sent"}]}
        events = snapshot(c)
        self.assertEqual(events, snapshot(c))
        self.assertEqual(events[0]["contributor"], "example")
        self.assertNotIn("wallet", events[0])
        self.assertNotIn("title", events[1])
        self.assertEqual(events[1]["track"],"bitcoin-clarity")
    def test_no_free_text(self):
        env={"CRUST_AXIOM_ENABLED":"1","AXIOM_TOKEN":"fake","AXIOM_DATASET":"crust"}
        opener=Mock()
        with self.assertRaises(ValueError):
            send([dict(log_event("startup"), body="secret")], environ=env, opener=opener)
        opener.open.assert_not_called()
    def test_mock_send(self):
        from unittest.mock import MagicMock
        import json
        opener = MagicMock()
        opener.open.return_value.__enter__.return_value.status=200
        env={"CRUST_AXIOM_ENABLED":"1","AXIOM_TOKEN":"fake","AXIOM_DATASET":"crust"}
        event=benchmark("cq-add","a"*40,100000,1.38,428000,checked_cases=6105)
        self.assertEqual(send([event],environ=env,opener=opener)["sent"],1)
        req=opener.open.call_args.args[0]
        self.assertEqual(req.full_url,"https://api.axiom.co/v1/datasets/crust/ingest")
        self.assertEqual(json.loads(req.data),[event])
    def test_invalid_metrics(self):
        with self.assertRaises(ValueError):
            benchmark("cq","a"*40,1,float("nan"),0)
    def test_invalid_dataset(self):
        with self.assertRaises(ValueError):
            send([log_event("startup")], environ={"CRUST_AXIOM_ENABLED":"1","AXIOM_TOKEN":"fake","AXIOM_DATASET":"../other"}, opener=Mock())

if __name__ == "__main__":
    unittest.main()
