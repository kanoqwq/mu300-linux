"""Exercise actual OTA apply/rollback for every regexp helper and log service."""
from pathlib import Path
import sys
import unittest

TOP=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(TOP/'openwrt/tests'))
import test_ucode_whole_match as scan

source=TOP/'openwrt/tests/traffic-policy-delivery.py'
text=source.read_text().replace("path = 'openwrt/' + APP + '/' + rel",'path = rel')
namespace={'__name__':'backport_delivery','__file__':str(source)}
exec(compile(text,str(source),'exec'),namespace)
files={target:'openwrt/luci-app-mu300/'+rel for target,rel in namespace['FILES'].items()}
for name,text in scan.ucode_sources():
    if not scan.HELPER.search(text):continue
    for prefix in ['rootfs/overlay/','openwrt/overlay/','openwrt/luci-app-mu300/root/']:
        if name.startswith(prefix):files[name[len(prefix):]]=name;break
files['opt/mu300/bin/modem-log-drain']='rootfs/overlay/opt/mu300/bin/modem-log-drain'
namespace['FILES']=files
namespace['SOURCE']=TOP
# Reuse the real generator/applier scenarios with the complete backport payload;
# the original suite separately checks the package's ordinary-update contracts.
class Delivery(namespace['Delivery']):
    def test_tracked_full_and_ordinary_update_delivery(self):
        rootfs=(TOP/'openwrt/build-rootfs.sh').read_text()
        self.assertIn('rootfs/overlay',rootfs)
        self.assertIn('/opt/mu300/bin',rootfs)
        self.assertGreaterEqual(len(files),40)
        for name in ['openwrt/overlay/etc/init.d/mu300-modem-log','rootfs/overlay/etc/systemd/system/mu300-modem-log.service']:
            self.assertIn('/opt/mu300/bin/modem-log-drain',(TOP/name).read_text())


if __name__=='__main__':unittest.main(verbosity=2)
