"""Use the existing real OTA + ordinary-update migration matrix for this feature."""
import importlib.util
from pathlib import Path
import unittest
import hashlib,io,json,tarfile,tempfile,subprocess,sys



spec=importlib.util.spec_from_file_location('delivery',Path(__file__).with_name('traffic-alert-delivery.py'))
matrix=importlib.util.module_from_spec(spec);spec.loader.exec_module(matrix)
m=matrix.m
for name in ('wifi-sleep','wifi-sleep.uc','wifi-sleep-input.uc'):
    m.FILES['usr/libexec/unisoc-modem/'+name]='root/usr/libexec/unisoc-modem/'+name
for path in ('etc/init.d/unisoc-wifi-sleep','usr/share/unisoc-wifi-sleep/keys',
             'etc/hotplug.d/power_supply/90-unisoc-wifi-sleep','etc/hotplug.d/extcon/90-unisoc-wifi-sleep'):
    m.FILES[path]='root/'+path
for path in ('mu300/wifi-sleep.js','view/mu300/device.js'):
    m.FILES['www/luci-static/resources/'+path]='htdocs/luci-static/resources/'+path
matrix.SAVED['etc/config/unisoc_modem']=b"config core 'main'\n option wifi_sleep_minutes '30'\n"

# uci-defaults are intentionally not replayed by OTA. The actual image ships
# startup symlinks, which the normal first-introduction default merge delivers.
original_release=m.release
LINKS={'etc/rc.d/S97unisoc-wifi-sleep':'../init.d/unisoc-wifi-sleep',
       'etc/rc.d/K01unisoc-wifi-sleep':'../init.d/unisoc-wifi-sleep'}
def release(root,version,files):
    original_release(root,version,files)
    if 'etc/init.d/unisoc-wifi-sleep' not in files:return
    path=root/'payload/mu300-openwrt.tar.gz'
    with tarfile.open(path,'r:gz') as src:
        entries=[(row,src.extractfile(row).read() if row.isfile() else None) for row in src]
    with tarfile.open(path,'w:gz') as tar:
        for row,data in entries:tar.addfile(row,io.BytesIO(data) if data is not None else None)
        row=tarfile.TarInfo('etc/rc.d');row.type=tarfile.DIRTYPE;row.mode=0o755;tar.addfile(row)
        for name,target in LINKS.items():
            row=tarfile.TarInfo(name);row.type=tarfile.SYMTYPE;row.linkname=target;row.mode=0o777;tar.addfile(row)
    meta=root/'desktop/manifest.json';data=json.loads(meta.read_text())
    data['magisk']['payload/mu300-openwrt.tar.gz']=hashlib.sha256(path.read_bytes()).hexdigest();meta.write_text(json.dumps(data))
m.release=release

class Differential(matrix.Delivery):
    def test_real_first_introduction_delivers_startup_links_without_uci_defaults_replay(self):
        from test_ota import analyze,Engine,Patch
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);live=root/'live';live.mkdir()
            code={target:(m.SOURCE/source).read_bytes() for target,source in m.FILES.items()}
            for n,files in [(1,{}),(2,code),(3,dict(code,**{'usr/libexec/unisoc-modem/wifi-sleep.uc':code['usr/libexec/unisoc-modem/wifi-sleep.uc']+b'\n// next update\n'}))]:
                release(root/str(n),'mu300-r'+str(n),files)
            meta=live/'etc/mu300/release.json';meta.parent.mkdir(parents=True);meta.write_text(json.dumps(dict(profile='mu300',image_version='mu300-r1',kernel_release='7.2.8')))
            config=live/'etc/config/unisoc_modem';config.parent.mkdir();config.write_bytes(b"config core main\n option wifi_sleep_minutes 30\n")
            saved=config.read_bytes()
            for n in (1,2):
                output=root/('update'+str(n)+'.ota');result=analyze(root/str(n),root/str(n+1),output)
                self.assertTrue(result['can_export'],result['blockers'])
                with Patch(output) as patch:Engine(live).apply(patch)
                for name,target in LINKS.items():self.assertTrue((live/name).is_symlink());self.assertEqual((live/name).readlink(),Path(target))
                self.assertEqual(config.read_bytes(),saved)
                self.assertFalse((live/'etc/uci-defaults/98-unisoc-wifi-sleep').exists())

    def test_sleep_files_are_image_owned_and_both_rpc_permissions_match(self):
        import json
        make=(m.SOURCE/'Makefile').read_text()
        self.assertIn('etc/init.d/unisoc-wifi-sleep',make)
        self.assertIn('/etc/init.d/unisoc-wifi-sleep enable',make)
        acl=json.loads((m.SOURCE/'root/usr/share/rpcd/acl.d/luci-app-mu300.json').read_text())['luci-app-mu300']
        self.assertIn('wifi_sleep_get',acl['read']['ubus']['mu300dash'])
        self.assertNotIn('wifi_sleep_set',acl['read']['ubus']['mu300dash'])
        self.assertIn('wifi_sleep_set',(m.SOURCE/'root/usr/libexec/rpcd/mu300dash').read_text())
        self.assertNotIn('option wifi_sleep_minutes',(m.SOURCE/'root/etc/uci-defaults/98-unisoc-wifi-sleep').read_text())

class Ordinary(matrix.Ordinary):pass

if __name__=='__main__':unittest.main(verbosity=2)
