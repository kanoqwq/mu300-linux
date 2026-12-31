"""Regression: uloop timers must be paused with set(-1), never cancel()-then-reuse.

uloop.timer.cancel() frees the callback (ec5cde81, ARM64-reproduced SIGSEGV
in traffic-alert). The same cancel-then-set pattern existed in the bluetooth
events feed. Also pin traffic.js #34 strict-zero semantics + ec5 guards so a
wholesale upstream merge cannot regress them.
"""
import re
import unittest
from pathlib import Path

TOP = Path(__file__).resolve().parents[1]
ALERT = TOP / 'openwrt/luci-app-mu300/root/usr/libexec/unisoc-modem/traffic-alert.uc'
BT = TOP / 'openwrt/overlay/usr/lib/unisoc-bluetooth/events.uc'
TRAFFIC = TOP / 'openwrt/luci-app-mu300/htdocs/luci-static/resources/view/mu300/traffic.js'


class TimerReuse(unittest.TestCase):
    def test_traffic_alert_timers_paused_not_cancelled(self):
        s = ALERT.read_text()
        self.assertIn('notify.set(-1);lease.set(-1);', s)
        self.assertNotRegex(s, r'\b(notify|lease)\.cancel\(\)')

    def test_bluetooth_timers_paused_not_cancelled(self):
        s = BT.read_text()
        self.assertIn('deadline.set(-1);', s)
        self.assertIn('retry.set(-1); lease.set(-1);', s)
        self.assertNotRegex(s, r'\b(deadline|retry|lease)\.cancel\(\)')
        # timers are still re-armed on reconnect / resubscribe
        self.assertIn('deadline.set(27000);', s)
        self.assertIn('lease.set(AUTH_LEASE)', s)

    def test_traffic_strict_zero_preserved(self):
        s = TRAFFIC.read_text()
        # #34: only explicit 0 means unlimited; undefined renders '--'
        self.assertIn('s.monthly_limit === 0 ? unlimited : formatUsage(s.remaining)', s)
        self.assertIn('s.monthly_limit === 0 ? unlimited : formatUsage(s.monthly_limit)', s)
        self.assertIn('s.daily_limit === 0 ? unlimited : formatUsage(s.daily_limit)', s)
        self.assertNotRegex(s, r's\.monthly_limit \? formatUsage')
        self.assertNotRegex(s, r's\.remaining == null \?')

    def test_traffic_ec5_guards(self):
        s = TRAFFIC.read_text()
        self.assertIn("if (!data || data.error || !data.config || !data.status) data = {};", s)
        self.assertIn('this._unavailable = true; this.paint(); return;', s)
        self.assertIn('this._unavailable = false;', s)
        self.assertIn("!d.status || this._unavailable", s)
        # save/clear disabled until valid config+status for the selected slot
        self.assertRegex(s, r"var writable = !!d\.config && !!d\.status && this\._slot === trafficSlot\(\);")
        self.assertRegex(s, r"this\.q\('save'\)\.disabled = this\.q\('clear'\)\.disabled = !writable")
        # operation-entry checks (clear + save)
        self.assertEqual(s.count("if (!self.data.config || !self.data.status || slot !== trafficSlot())"), 2)
        # mutation finally must not unconditionally re-enable save/clear
        self.assertNotIn("self.q('save').disabled = self.q('clear').disabled = false;", s)


if __name__ == '__main__':
    unittest.main()
