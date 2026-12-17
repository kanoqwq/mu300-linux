"""Actual OTA transaction with uhttpd binaries/metadata from the HTTP regression."""
import io
import json
import os
from pathlib import Path
import subprocess
import shutil
import sys
import tarfile
import tempfile

TOP=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(TOP/'installer/tests'))
from test_ota import mu_release, analyze, Engine, Patch


def verify(old,new):
    with tempfile.TemporaryDirectory(prefix='uhttpd-delivery-') as directory:
        base=Path(directory);live=base/'live'
        images=[]
        for number,source in enumerate((old,new,new),1):
            image=base/str(number);images.append(image)
            files={p.relative_to(source).as_posix():p.read_bytes()
                   for p in source.rglob('*') if p.is_file()}
            # A subsequent image also checks that the normal update path remains
            # usable after this package replacement, without corrupting libraries.
            files['usr/share/uhttpd-regression']=str(number).encode()
            mu_release(image,'mu300-r'+str(number),files)
            parents={str(p) for name in files for p in Path(name).parents if str(p)!='.'}
            with tarfile.open(image/'payload/mu300-openwrt.tar.gz','w:gz') as tar:
                for name in sorted(parents,key=lambda s:(s.count('/'),s)):
                    item=tarfile.TarInfo(name);item.type=tarfile.DIRTYPE;item.mode=0o755;tar.addfile(item)
                for name,data in files.items():
                    item=tarfile.TarInfo(name);item.size=len(data)
                    item.mode=0o755 if name.startswith(('usr/sbin/','usr/lib/','lib/lib')) else 0o644
                    tar.addfile(item,io.BytesIO(data))
            import hashlib
            manifest=image/'desktop/manifest.json';record=json.loads(manifest.read_text())
            record['magisk']['payload/mu300-openwrt.tar.gz']=hashlib.sha256((image/'payload/mu300-openwrt.tar.gz').read_bytes()).hexdigest()
            manifest.write_text(json.dumps(record))
            if number==1:
                for name,data in files.items():
                    target=live/name;target.parent.mkdir(parents=True,exist_ok=True);target.write_bytes(data)
                    target.chmod(0o755 if name.startswith(('usr/sbin/','usr/lib/','lib/lib')) else 0o644)
        saved={'etc/config/uhttpd':b'user HTTP listeners and timeout',
               'etc/uhttpd.key':b'user private key', 'etc/uhttpd.crt':b'user TLS certificate',
               'etc/config/wireless':b'user wifi', 'root/personal':b'user data',
               'usr/share/personal-addon':b'user plugin'}
        for name,data in saved.items():
            target=live/name;target.parent.mkdir(parents=True,exist_ok=True);target.write_bytes(data)
        db=live/'lib/apk/db/installed'
        addon=b'P:personal-addon\nV:1\nA:all\nD:\nF:usr/share\nR:personal-addon\n\n'
        db.write_bytes(db.read_bytes().rstrip()+b'\n\n'+addon)
        world=live/'etc/apk/world';world.write_bytes(world.read_bytes()+b'\npersonal-addon=1\n')
        identity=live/'etc/mu300/release.json';identity.parent.mkdir(parents=True,exist_ok=True)
        identity.write_text(json.dumps(dict(profile='mu300',image_version='mu300-r1',kernel_release='7.2.8')))
        for index in (0,1):
            patch=base/(str(index)+'.ota');result=analyze(images[index],images[index+1],patch)
            assert result['can_export'],result['blockers']
            if index==0:
                names={op['path'] for op in result['manifest']['operations']}
                # A core-only fix can leave an ABI-compatible plugin byte-for-
                # byte identical. Require every actual change, not a fake edit.
                changed={p.relative_to(new).as_posix() for p in new.rglob('*')
                         if p.is_file() and (not (old/p.relative_to(new)).exists()
                            or p.read_bytes() != (old/p.relative_to(new)).read_bytes())}
                assert changed<=names,(changed,names)
                assert 'usr/sbin/uhttpd' in names,names
            with Patch(patch) as archive:assert Engine(live).apply(archive)['status']=='complete'
            for name,data in saved.items():assert (live/name).read_bytes()==data,name
            assert b'P:personal-addon\n' in db.read_bytes()
            assert b'personal-addon=1' in world.read_bytes()
            for name in ('usr/sbin/uhttpd','usr/lib/uhttpd_ubus.so','lib/libubox.so.20260213'):
                assert (live/name).read_bytes()==(new/name).read_bytes(),name
            engine=TOP/'installer/runtime/luci-app-unisoc-ota/root/usr/lib/unisoc-ota/engine.py'
            rollback=subprocess.run([sys.executable,str(engine),'rollback','--root',str(live)],capture_output=True,text=True)
            assert rollback.returncode==0,rollback.stdout+rollback.stderr
            source=old if index==0 else new
            for name in ('usr/sbin/uhttpd','usr/lib/uhttpd_ubus.so','lib/libubox.so.20260213'):
                assert (live/name).read_bytes()==(source/name).read_bytes(),name
            for name,data in saved.items():assert (live/name).read_bytes()==data,name
            if index==0:
                with Patch(patch) as archive:Engine(live).apply(archive)
        if (TOP/'openwrt/device-install-image.sh').exists():
            script=(TOP/'openwrt/device-install-image.sh').read_text()
            code=script[script.index('keep_config() {'):script.index("# The device's own files")]
            incoming=base/'ordinary';incoming.mkdir()
            for path in new.rglob('*'):
                if path.is_file():
                    dest=incoming/path.relative_to(new);dest.parent.mkdir(parents=True,exist_ok=True)
                    dest.write_bytes(path.read_bytes())
            result=subprocess.run(['sh','-ec',code+'\nkeep_config "$OLD" "$NEW"'],
                env={**os.environ,'OLD':str(live),'NEW':str(incoming),'E5_NV_POLICY':'preserve'},
                capture_output=True,text=True)
            assert result.returncode==0,result.stdout+result.stderr
            for name in ('etc/config/uhttpd','etc/uhttpd.key','etc/uhttpd.crt','etc/config/wireless'):
                assert (incoming/name).read_bytes()==saved[name],name
            assert (incoming/'usr/lib/uhttpd_ubus.so').read_bytes()==(new/'usr/lib/uhttpd_ubus.so').read_bytes()
        else:
            sys.path.insert(0,str(TOP/'tests'))
            from test_update import Update
            fixture=Update();fixture.setUp()
            try:
                for shell in fixture.each_shell():
                    target,_=fixture.vendor_update_fixture()
                    for name,data in saved.items():
                        dest=target/name;dest.parent.mkdir(parents=True,exist_ok=True);dest.write_bytes(data)
                    files={p.relative_to(new).as_posix():p.read_bytes() for p in new.rglob('*') if p.is_file()}
                    files['sbin/init']=b'#!/bin/sh\n'
                    with tarfile.open(fixture.disk/'.mu300-update/mu300-openwrt-rootfs.tar.gz','w:gz') as tar:
                        for name,data in files.items():
                            item=tarfile.TarInfo(name);item.size=len(data);item.mode=0o755;tar.addfile(item,io.BytesIO(data))
                    result=fixture.up(shell,'sync() { :; }; is_root() { false; }; apply_one openwrt uhttpd')
                    assert result.returncode==0,result.stdout+result.stderr
                    # MU300's existing ordinary updater retains UCI settings;
                    # its TLS identity policy is separate from the APK/diff
                    # preservation verified above and is unchanged here.
                    for name in ('etc/config/uhttpd','etc/config/wireless'):
                        assert (target/name).read_bytes()==saved[name],name
                    assert (target/'usr/lib/uhttpd_ubus.so').read_bytes()==files['usr/lib/uhttpd_ubus.so']
                    shutil.rmtree(target)
                    shutil.rmtree(fixture.disk/'openwrt.old')
            finally:fixture.tearDown()
