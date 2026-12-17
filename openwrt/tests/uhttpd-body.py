#!/usr/bin/env python3
"""Real ARM64 HTTP/ubus requests; no host ports, device or production root."""
import os
from pathlib import Path
import runpy
import subprocess
import tempfile
import time

TOP = Path(__file__).resolve().parents[2]
STATE = runpy.run_path(str(TOP/'openwrt/uhttpd-state.py'))


def main():
    artifacts = Path(os.environ.get('UNISOC_UHTTPD_APKS', STATE['artifact_path']()))
    STATE['inspect'](artifacts)
    def command(*args, timeout=120):
        try:
            return subprocess.check_output(list(map(str,args)), text=True, stderr=subprocess.STDOUT, timeout=timeout)
        except subprocess.CalledProcessError as error:
            print(error.output, flush=True)
            raise
    with tempfile.TemporaryDirectory(prefix='uhttpd-body-') as directory:
        fixture=Path(directory)
        command('openssl','req','-x509','-newkey','rsa:2048','-nodes','-days','1',
                '-subj','/CN=localhost','-keyout',fixture/'test.key','-out',fixture/'test.crt')
        (fixture/'index.html').write_text('http-healthy\n')
        (fixture/'cgi-bin').mkdir()
        for name, script in {
            'upload':'#!/bin/sh\nbytes=$(wc -c)\nprintf "Content-Type: text/plain\\r\\n\\r\\n%s\\n" "$bytes"\n',
            'delayed':'#!/bin/sh\ncat >/dev/null\nsleep 3\nprintf "Content-Type: text/plain\\r\\n\\r\\ndelayed-healthy\\n"\n'
        }.items():
            path=fixture/'cgi-bin'/name;path.write_text(script);path.chmod(0o755)
        (fixture/'publisher.uc').write_text("import * as ubus from 'ubus'; import * as uloop from 'uloop'; uloop.init(); let bus=ubus.connect(); let object=bus.publish('fixture.events',{get:{call:()=>({ok:1})}}); uloop.run();\n")
        container=command('docker','run','-d','--pull=never','--platform','linux/arm64',
            '-v',str(fixture)+':/fixture:ro',
            '-v',str(TOP/'openwrt')+':/source:ro',
            '-v',str(artifacts)+':/uhttpd-apks:ro','--entrypoint','/bin/sh',
            os.environ.get('UHTTPD_TEST_IMAGE','u30pro-rootfs:25.12.5'),'-ec','exec sleep 600').strip()
        def execute(*args,**kwargs):
            return command('docker','exec',container,*args,**kwargs)
        def start():
            execute('sh','-ec', 'uhttpd -f -p 127.0.0.1:18080 -s 127.0.0.1:18443 '
                    '-C /fixture/test.crt -K /fixture/test.key -h /fixture -u /ubus -a '
                    '-n 3 -N 32 -t 8 -T 2 -k 1 >/tmp/http.log 2>&1 & echo $! >/tmp/http.pid')
            time.sleep(.25)
        def fd_count():
            return int(execute('sh','-ec','ls /proc/$(cat /tmp/http.pid)/fd | wc -l'))
        def snapshot(name):
            root=fixture/name
            for file in ('usr/sbin/uhttpd','usr/lib/uhttpd_ubus.so','usr/lib/uhttpd_ucode.so',
                         'lib/libubox.so.20260213','lib/libblobmsg_json.so.20260213',
                         'lib/libjson_script.so.20260213','lib/apk/db/installed','etc/apk/world'):
                path=root/file;path.parent.mkdir(parents=True,exist_ok=True)
                command('docker','cp',container+':/'+file,path)
            return root
        try:
            execute('sh','-ec','mkdir -p /var/run/ubus; ubusd >/tmp/ubusd.log 2>&1 &')
            for _ in range(40):
                if subprocess.run(['docker','exec',container,'test','-S','/var/run/ubus/ubus.sock']).returncode == 0:
                    break
                time.sleep(.1)
            execute('sh','-ec','rpcd >/tmp/rpcd.log 2>&1 & ucode /fixture/publisher.uc >/tmp/pub.log 2>&1 &')
            # Previous delivery used the distribution version, not the local patch.
            print(execute('sh','-ec','apk update >/dev/null; apk --scripts=no --commit-hooks=no add --upgrade python3 uhttpd uhttpd-mod-ubus uhttpd-mod-ucode'),flush=True)
            old=snapshot('old')
            start()
            print(execute('python3','/source/tests/uhttpd-http-probe.py','old'),flush=True)
            execute('sh','-ec','kill $(cat /tmp/http.pid); '
                    'printf fixture-cert >/etc/uhttpd.crt; printf fixture-key >/etc/uhttpd.key; '
                    'sha256sum /etc/config/uhttpd /etc/uhttpd.key /etc/uhttpd.crt /etc/apk/world >/tmp/config.sha')
            print(execute('sh','/source/upgrade-uhttpd.sh','/'),flush=True)
            execute('sha256sum','-c','/tmp/config.sha')
            execute('sh','/source/upgrade-uhttpd.sh','/','check')
            new=snapshot('new')
            start(); base=fd_count()
            for mode in ('timeouts','tls','uploads','exhaustion','sse'):
                print(execute('python3','/source/tests/uhttpd-http-probe.py',mode),flush=True)
                time.sleep(.1)
                count=fd_count()
                assert count <= base+2,(mode,base,count)
            execute('sh','-ec','sha256sum /usr/sbin/uhttpd /usr/lib/uhttpd_ubus.so /lib/apk/db/installed >/tmp/idempotent.sha')
            execute('sh','/source/upgrade-uhttpd.sh','/')
            execute('sha256sum','-c','/tmp/idempotent.sha')
            runpy.run_path(str(TOP/'openwrt/tests/uhttpd-delivery.py'))['verify'](old,new)
            print('ROUND 6 PASS idempotent APK staging, real OTA apply/rollback/subsequent update and ordinary update; configs/plugins preserved',flush=True)
        finally:
            print(execute('sh','-c','cat /tmp/http.log /tmp/pub.log 2>/dev/null || true'),flush=True)
            command('docker','rm','-f',container)


if __name__ == '__main__':
    main()
