"""Paper alert copy must describe actual targets and enabled stop rules."""
import unittest
from unittest.mock import patch
class AlertExitFormat(unittest.TestCase):
    def test_single_and_eod(self):
        from server import signal_exit_lines
        for mode in ("single","eod"):
            with patch("signal_tracking.be80_on",return_value=False):
                lines=signal_exit_lines({"tp1":4010,"tp2":4010,"paper_v2":{"exit":mode}})
            self.assertIn("TP (full)",lines[0])
            self.assertNotIn("TP1"," ".join(lines))
            self.assertEqual("21:00" in " ".join(lines),mode=="eod")
    def test_dual_and_be_flag(self):
        from server import signal_exit_lines
        for enabled in (False,True):
            with patch("signal_tracking.be80_on",return_value=enabled):
                lines=signal_exit_lines({"tp1":4010,"tp2":4020,"paper_v2":{"exit":"part"}})
            s=" ".join(lines)
            self.assertIn("TP1",s);self.assertIn("TP2",s)
            self.assertIn("After TP1",s)
            self.assertEqual("80 pips" in s,enabled)
