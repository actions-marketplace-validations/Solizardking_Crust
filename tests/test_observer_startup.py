"""Offline ordinary startup health checks; no external RPC."""
import unittest
from unittest import mock
from types import SimpleNamespace
from research.observer import observer as o

class StartupStatusTest(unittest.TestCase):
    def test_waits_then_initializes(self):
        rpc=SimpleNamespace(name="fictional test RPC")
        startup=o.StartupStatus(rpc)
        self.assertFalse(startup.health()["healthy"])
        self.assertEqual(startup.health()["cluster"],"unconfirmed")
        ready=SimpleNamespace(stop=None,health=lambda:{"healthy":False,"cluster":"a local test chain"})
        with mock.patch.object(o,"Observer",side_effect=[o.StartupUnavailable("temporary unavailability"),ready]) as construct, mock.patch.object(startup.stop,"wait",return_value=False) as wait:
            self.assertIs(startup.initialize("unused"),ready)
            self.assertEqual(construct.call_count,2)
            wait.assert_called_once_with(15)
        self.assertIs(ready.stop,startup.stop)
        self.assertEqual(startup.health()["cluster"],"a local test chain")
        self.assertFalse(startup.health()["healthy"])

    def test_stop_while_waiting(self):
        startup=o.StartupStatus(SimpleNamespace(name="fictional test RPC"))
        def stop_wait(_):
            startup.stop.set()
            return True
        with mock.patch.object(o,"Observer",side_effect=o.StartupUnavailable("unavailable")), mock.patch.object(startup.stop,"wait",side_effect=stop_wait):
            self.assertIsNone(startup.initialize("unused"))
        self.assertFalse(startup.health()["healthy"])
        self.assertIsNone(startup.health()["slot"])

if __name__=="__main__":
    unittest.main()
