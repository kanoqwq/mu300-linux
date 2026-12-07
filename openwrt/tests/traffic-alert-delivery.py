"""Extend the real traffic OTA introduction/follow-up/rollback matrix."""
import importlib.util
from pathlib import Path
import unittest
import io
import os
import shutil
import subprocess
import sys
import tarfile
import tempfile

spec = importlib.util.spec_from_file_location('delivery', Path(__file__).with_name('traffic-policy-delivery.py'))
m = importlib.util.module_from_spec(spec)
spec.loader.exec_module(m)
for target, source in {
    'usr/libexec/unisoc-modem/traffic-alert.uc':'root/usr/libexec/unisoc-modem/traffic-alert.uc',
    'usr/share/rpcd/acl.d/unisoc-traffic-alert.json':'root/usr/share/rpcd/acl.d/unisoc-traffic-alert.json',
    'www/luci-static/resources/mu300/traffic-alert.js':'htdocs/luci-static/resources/mu300/traffic-alert.js',
    'www/luci-static/resources/preload/unisoc-traffic-alert.js':'htdocs/luci-static/resources/preload/unisoc-traffic-alert.js',
}.items():
    m.FILES[target] = source

class Delivery(m.Delivery):
    def test_preload_and_read_only_acl_delivery(self):
        import json
        acl=json.loads((m.SOURCE/'root/usr/share/rpcd/acl.d/unisoc-traffic-alert.json').read_text())
        group=next(iter(acl.values()))
        self.assertEqual(group['read']['ubus']['unisoc.traffic-alerts'], ['get', ':subscribe'])
        self.assertNotIn('write', group)
        make=(m.SOURCE/'Makefile').read_text()
        self.assertIn('./htdocs/.', make)
        self.assertIn('./root/.', make)

SAVED={'etc/config/wireless':b'user wifi', 'etc/unisoc-modem/traffic/state.json':b'first SIM ledger',
       'etc/unisoc-modem/traffic/sim1/state.json':b'second SIM ledger',
       'etc/unisoc-modem/traffic/policy.json':b'user cutoff and schedule'}

class Ordinary(unittest.TestCase):
    def test_actual_config_migration_keeps_alert_code_and_user_records(self):
        current={target:(m.SOURCE/source).read_bytes() for target,source in m.FILES.items()}
        if m.APP=='luci-app-t551m':
            source=(m.ROOT/'openwrt/device-install-image.sh').read_text()
            code=source[source.index('keep_config() {'):source.index("# The device's own files")]
            with tempfile.TemporaryDirectory() as folder:
                root=Path(folder);old=root/'old';new=root/'new'
                for iteration in (0,1):
                    for name,data in SAVED.items():
                        p=old/name;p.parent.mkdir(parents=True,exist_ok=True);p.write_bytes(data)
                    for name,data in current.items():
                        p=new/name;p.parent.mkdir(parents=True,exist_ok=True);p.write_bytes(data+b'\n'*iteration)
                    subprocess.run(['sh','-ec',code+'\nkeep_config "$OLD" "$NEW"'],check=True,
                        env={**os.environ,'OLD':str(old),'NEW':str(new),'E5_NV_POLICY':'preserve'})
                    for name,data in current.items():self.assertEqual((new/name).read_bytes(),data+b'\n'*iteration,name)
                    for name,data in SAVED.items():self.assertEqual((new/name).read_bytes(),data,name)
        else:
            sys.path.insert(0,str(m.ROOT/'tests'))
            from test_update import Update
            fixture=Update();fixture.setUp()
            try:
                for shell in fixture.each_shell():
                    old,_=fixture.vendor_update_fixture()
                    for name,data in SAVED.items():
                        p=old/name;p.parent.mkdir(parents=True,exist_ok=True);p.write_bytes(data)
                    for iteration in (0,1):
                        content={name:data+b'\n'*iteration for name,data in current.items()}
                        with tarfile.open(fixture.disk/'.mu300-update/mu300-openwrt-rootfs.tar.gz','w:gz') as tar:
                            for name,data in dict(content,**{'sbin/init':b'#!/bin/sh\n'}).items():
                                item=tarfile.TarInfo(name);item.size=len(data);item.mode=0o755
                                tar.addfile(item,io.BytesIO(data))
                        result=fixture.up(shell,'sync() { :; }; is_root() { false; }; apply_one openwrt traffic-alert')
                        self.assertEqual(result.returncode,0,result.stdout+result.stderr)
                        for name,data in dict(content,**SAVED).items():self.assertEqual((old/name).read_bytes(),data,name)
                        shutil.rmtree(fixture.disk/'openwrt.old')
                    shutil.rmtree(old)
            finally:fixture.tearDown()

if __name__ == '__main__': unittest.main(verbosity=2)
