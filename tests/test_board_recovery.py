"""Generated board metadata recovery with OpenWrt's real ucode parser.

MU300_WRT_IMAGE=mu300-openwrt-base:25.12.5 python -m unittest discover -s tests -p test_board_recovery.py
"""
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

TOP=Path(__file__).resolve().parents[1]
SCRIPT=TOP/'rootfs/overlay/opt/mu300/bin/openwrt-board-check'
IMAGE=os.environ.get('MU300_WRT_IMAGE')

@unittest.skipUnless(IMAGE and shutil.which('docker'),'OpenWrt Docker fixture is opt-in')
class BoardRecovery(unittest.TestCase):
    def run_case(self,original,generated,run='sh /check',parser='ucode'):
        with tempfile.TemporaryDirectory(prefix='mu300-board-') as tmp:
            root=Path(tmp);cfg=root/'root/etc/board.json';cfg.parent.mkdir(parents=True)
            cfg.write_bytes(original)
            wireless=cfg.parent/'config/wireless';wireless.parent.mkdir();wireless.write_bytes(b'USER SETTINGS\n')
            (root/'generated').write_bytes(generated)
            detector=root/'detector'
            detector.write_text('#!/bin/sh\necho invoked >> /fixture/detector-called\ncp /fixture/generated "$1"\n',newline='\n')
            # chmod inside the fixture also works on Windows bind mounts.
            result=subprocess.run(['docker','run','--rm','--platform','linux/arm64',
                '-v',str(SCRIPT)+':/check:ro','-v',str(root)+':/fixture',
                '-e','MU300_SYSROOT=/fixture/root','-e','MU300_BOARD_DETECTOR=/fixture/detector',
                '-e','MU300_BOARD_UCODE='+parser,
                IMAGE,'sh','-c','chmod +x /fixture/detector; '+run],capture_output=True,text=True,timeout=30)
            self.assertEqual(wireless.read_bytes(),b'USER SETTINGS\n')
            self.assertFalse(list(cfg.parent.glob('board.json.rebuild.*')))
            return result,cfg.read_bytes() if cfg.exists() else None,[p.read_bytes() for p in cfg.parent.glob('board.json.corrupt.*')],(root/'detector-called').exists()

    def test_valid_custom_metadata_is_preserved_without_regeneration(self):
        original=b'{"model":{"name":"custom"},"wlan":{"phy0":{"custom":true}}}\n'
        r,data,backups,called=self.run_case(original,b'{}')
        self.assertEqual(r.returncode,0,r.stderr);self.assertEqual(data,original)
        self.assertEqual(backups,[]);self.assertFalse(called)

    def test_corrupt_metadata_is_backed_up_and_atomically_replaced(self):
        original=b'bad\0JSON\xff';generated=b'{"model":{"name":"V50"}}\n'
        r,data,backups,called=self.run_case(original,generated)
        self.assertEqual(r.returncode,0,r.stderr);self.assertEqual(data,generated)
        self.assertEqual(backups,[original]);self.assertTrue(called)

    def test_failed_regeneration_leaves_original_and_wireless_untouched(self):
        r,data,backups,called=self.run_case(b'broken',b'[1,2]')
        self.assertNotEqual(r.returncode,0);self.assertEqual(data,b'broken')
        self.assertEqual(backups,[]);self.assertTrue(called)

    def test_preinit_sets_an_empty_or_unreadable_file_aside_and_generates_nothing(self):
        for original,kept in [(b'',[]),(b'{"network":{"lan":',[b'{"network":{"lan":']),(b'\0'*4096,[b'\0'*4096])]:
            with self.subTest(original=original[:9]):
                r,data,backups,called=self.run_case(original,b'{}','sh /check --preinit')
                self.assertEqual(r.returncode,0,r.stderr);self.assertIn('OpenWrt generates it again',r.stdout)
                self.assertIsNone(data);self.assertEqual(backups,kept);self.assertFalse(called)

    def test_preinit_keeps_an_earlier_backup(self):
        # exec keeps the PID, so the name the check would take first is in use
        r,data,backups,called=self.run_case(b'broken',b'{}',
            'printf earlier > /fixture/root/etc/board.json.corrupt.$$; exec sh /check --preinit')
        self.assertEqual(r.returncode,0,r.stderr);self.assertIsNone(data)
        self.assertEqual(sorted(backups),[b'broken',b'earlier'])

    def test_preinit_leaves_a_valid_file_and_one_it_cannot_check(self):
        original=b'{"model":{"name":"custom"}}\n'
        for parser,status in [('ucode',0),('false',1)]:
            with self.subTest(parser=parser):
                r,data,backups,called=self.run_case(original,b'{}','sh /check --preinit',parser)
                self.assertEqual(r.returncode,status,r.stderr);self.assertEqual(data,original)
                self.assertEqual(backups,[]);self.assertFalse(called)

# The boot after a first one that lost power, with the image's own preinit hooks, board_detect, config_generate and
# 15_odhcpd, and this tree's hook and 90-mu300. Arguments: the files that were not written yet.
NEXT_BOOT=r'''
mkdir -p /opt/mu300/bin
cp /in/bin/openwrt-board-check /in/bin/mu300-lan-ip /in/bin/mu300-device /opt/mu300/bin
chmod 755 /opt/mu300/bin/*
preinit() {
	sh -c '. /lib/functions.sh; . /lib/functions/preinit.sh; boot_hook_init preinit_main
		for f in /lib/preinit/8[12]_*; do . "$f"; done; boot_run_hook preinit_main' >/dev/null 2>&1
}
preinit
: > /etc/board.json   # its copy from /tmp was not on the disk yet; uci syncs what it writes
[ $# = 0 ] || rm "$@"
network=$(md5sum /etc/config/network)
sed 's#/dev/kmsg#/tmp/kmsg#' /in/overlay/lib/preinit/81_mu300_board_json > /lib/preinit/81_mu300_board_json
preinit
echo "log=$(cat /tmp/kmsg)"
[ "$network" = "$(md5sum /etc/config/network)" ] && echo network=kept
sh /etc/uci-defaults/15_odhcpd >/dev/null 2>&1
echo "odhcpd=$(uci -q get dhcp.lan.dhcpv4)"
sh /in/overlay/etc/uci-defaults/90-mu300 >/dev/null 2>&1
echo "dhcpv4=$(uci -q get dhcp.lan.dhcpv4)"
echo "hostname=$(uci -q get system.@system[0].hostname)"
echo "zonename=$(uci -q get system.@system[0].zonename)"
'''

@unittest.skipUnless(IMAGE and shutil.which('docker'),'OpenWrt Docker fixture is opt-in')
class BootAfterPowerCut(unittest.TestCase):
    def test_the_lan_keeps_dhcp_and_the_system_its_name(self):
        for missing in ([],['/etc/config/system']):
            with self.subTest(missing=missing):
                r=subprocess.run(['docker','run','--rm','--network','none','--platform','linux/arm64',
                    '-v',str(SCRIPT.parent)+':/in/bin:ro','-v',str(TOP/'openwrt/overlay')+':/in/overlay:ro',
                    IMAGE,'sh','-c',NEXT_BOOT,'sh',*missing],capture_output=True,text=True,timeout=120)
                self.assertEqual(dict(line.split('=',1) for line in r.stdout.splitlines()),
                    {'log':'mu300: board.json was empty or unreadable; OpenWrt generates it again','network':'kept',
                     'odhcpd':'server','dhcpv4':'server','hostname':'mu300','zonename':'Europe/Istanbul'},r.stderr)

if __name__=='__main__':unittest.main()
