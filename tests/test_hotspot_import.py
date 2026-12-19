"""Import credentials through the shipped script and real UCI, no hardware."""
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest
from helpers import TOP, BIN

@unittest.skipUnless(shutil.which('uci') and os.name=='posix','real host UCI required')
class HotspotImport(unittest.TestCase):
    def test_pristine_template_imports_special_characters_and_keeps_phy(self):
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory)
            for part in ('etc/mu300','etc/config','sys/class/ieee80211/phy0','bin','delta'):
                (root/part).mkdir(parents=True,exist_ok=True)
            (root/'etc/openwrt_release').write_text('OpenWrt')
            is_pro=(TOP/'devices/u30pro/overlay/etc/config/wireless').is_file()
            (root/'etc/mu300/platform').write_text('u30pro' if is_pro else 'mu300')
            template=TOP/'devices/u30pro/overlay/etc/config/wireless'
            if template.exists():shutil.copyfile(template,root/'etc/config/wireless')
            ssid="User's & WiFi"; key="quote'\\dollar$;password"
            conf=root/'etc/mu300/hotspot.conf'
            conf.write_text(f'SSID={ssid}\nPSK={key}\nBAND=5\nCHANNEL=36\nCOUNTRY=CN\n')
            real=shutil.which('uci')
            wrapper=root/'bin/uci'
            wrapper.write_text(f'#!/bin/sh\nexec "{real}" -c "{root}/etc/config" -t "{root}/delta" "$@"\n')
            wrapper.chmod(0o755)
            for name in ('wifi','sleep','logger'):
                stub=root/'bin'/name;stub.write_text('#!/bin/sh\nexit 0\n');stub.chmod(0o755)
            env=dict(os.environ,PATH=str(root/'bin')+':'+os.environ['PATH'],MU300_SYSROOT=str(root))
            for attempt in range(2):
                result=subprocess.run(['sh',str(BIN/'openwrt-wifi-config')],env=env,capture_output=True,text=True)
                self.assertEqual(result.returncode,0,result.stderr)
                self.assertIn("config wifi-iface 'ap0'",(root/'etc/config/wireless').read_text(),result.stdout+result.stderr)
                options=[('ap0.ssid',ssid),('ap0.key',key),('radio0.phy','phy0'),('radio0.htmode','HE80' if is_pro else 'VHT80')]
                if is_pro:options += [('ap0.bss_load_update_period','0'),('ap0.disassoc_low_ack','0')]
                for option,value in options:
                    got=subprocess.check_output([str(wrapper),'get','wireless.'+option],text=True).rstrip('\n')
                    self.assertEqual(got,value)
                self.assertNotIn(key,result.stdout+result.stderr)
                self.assertTrue((root/'etc/mu300/wifi-configured').exists())
                conf.write_text('SSID=Must not overwrite user config\nPSK=different-password\n')

if __name__=='__main__':unittest.main()
