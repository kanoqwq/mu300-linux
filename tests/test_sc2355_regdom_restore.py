"""The U30 Air's PCIe WCN firmware gets the regulatory domain again after each power-on.

R0.1/R0.2 on a U30 Air: OpenWrt's mac80211.sh runs `iw reg set CN` while no
interface is up, so the WCN chip is powered off, sc2355_reg_notify's firmware
command fails, and the identical country hostapd sets later is not notified
again: the firmware ran the whole boot without CN. The domain cfg80211 applied
is now kept and sent after the next firmware open on PCIe. The module build
compiles this; the on-device check is the "regulatory domain CN restored" line.
"""
import re
import unittest
from pathlib import Path

DRIVER = Path(__file__).resolve().parents[1] / 'upstream/modules/sprd_wlan_combo'


def function(source, name):
    start = source.index(name + '(')
    start = source.rindex('\n', 0, start)
    body = source.index('\n{', start)
    depth, i = 0, body + 1
    while True:
        if source[i] == '{':
            depth += 1
        elif source[i] == '}':
            depth -= 1
            if depth == 0:
                return source[start:i + 1]
        i += 1


class RegdomRestore(unittest.TestCase):
    def test_reg_notify_keeps_the_domain_it_built(self):
        notify = function((DRIVER / 'sc2355/init.c').read_text(encoding='utf-8'), 'static void sc2355_reg_notify')
        self.assertIn('priv->last_regdom = (u8 *)rd;', notify)
        self.assertIn('priv->last_regdom_len = rd_size;', notify)
        self.assertIn('kfree(priv->last_regdom);', notify)
        self.assertNotRegex(notify, r'kfree\(rd\);\s*}\s*$')

    def test_open_fw_sends_it_again_only_after_a_pcie_power_on(self):
        source = (DRIVER / 'sc2355/cmdevt.c').read_text(encoding='utf-8')
        open_fw = function(source, 'int sc2355_open_fw')
        resend = open_fw.index('sc2355_set_regdom(priv, priv->last_regdom, priv->last_regdom_len)')
        self.assertLess(open_fw.index('ret = send_cmd_recv_rsp(priv, msg, &vif->ctx_id, &rlen);'), resend)
        self.assertLess(open_fw.index('if (ret)\n\t\treturn ret;'), resend)
        self.assertIn('priv->hif.hw_type == SPRD_HW_SC2355_PCIE && priv->last_regdom', open_fw)
        self.assertRegex(open_fw, r'regulatory domain %c%c restored')

    def test_the_kept_domain_is_freed_with_the_driver(self):
        free = function((DRIVER / 'common/cfg80211.c').read_text(encoding='utf-8'), 'void sprd_core_free')
        self.assertIn('kfree(priv->last_regdom);', free)
        common = (DRIVER / 'common/common.h').read_text(encoding='utf-8')
        self.assertRegex(common, r'struct sprd_priv \{[^}]*u8 \*last_regdom;\s*u32 last_regdom_len;')


if __name__ == '__main__':
    unittest.main()
