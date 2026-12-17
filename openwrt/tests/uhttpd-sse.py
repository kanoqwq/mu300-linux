#!/usr/bin/env python3
"""Real HTTP/ubus reconnect regression in a disposable OpenWrt container.

No host ports, hardware, production roots or services are used. The old image
is the negative control; the production build helper updates only its copy.
"""
import json
import os
from pathlib import Path
import subprocess
import tempfile
import time
import runpy

TOP = Path(__file__).resolve().parents[2]
IMAGE = os.environ.get('UHTTPD_TEST_IMAGE', 'u30pro-rootfs:25.12.5')


def run(*args, **kwargs):
    return subprocess.run(list(map(str, args)), text=True, capture_output=True,
                          timeout=kwargs.pop('timeout', 30), **kwargs)


def main():
    state=runpy.run_path(str(TOP/'openwrt/uhttpd-state.py'))
    artifacts=Path(os.environ.get('UNISOC_UHTTPD_APKS',state['artifact_path']()))
    state['inspect'](artifacts)
    with tempfile.TemporaryDirectory(prefix='uhttpd-sse-') as folder:
        fixture = Path(folder)
        (fixture/'index.html').write_text('http-healthy\n')
        (fixture/'cgi-bin').mkdir()
        (fixture/'cgi-bin/probe').write_text('#!/bin/sh\nprintf "Content-Type: text/plain\\r\\n\\r\\ncgi-healthy\\n"\n')
        (fixture/'cgi-bin/probe').chmod(0o755)
        (fixture/'publisher.uc').write_text('''
import * as ubus from 'ubus'; import * as uloop from 'uloop';
uloop.init(); let bus=ubus.connect(), object;
function publish() {object=bus.publish('fixture.events',{get:{call:()=>({ok:1})}});}
publish(); let timer; timer=uloop.timer(150,function(){
 object.remove(); publish(); timer.set(150);
}); uloop.run();
''')
        (fixture/'client.uc').write_text('''
import * as socket from 'socket'; import {readfile} from 'fs';
let count=int(ARGV[0] || 1), mode=ARGV[1] || 'close';
for(let i=0;i<count;i++) {
 let sock=socket.connect('127.0.0.1','18080',null,2000);
 if(!sock)die('connect failed\n');
 let path=mode=='missing'?'/ubus/subscribe/fixture.missing':'/ubus/subscribe/fixture.events';
 sock.send('GET '+path+' HTTP/1.1\r\nHost: localhost\r\nConnection: close\r\n\r\n');
 let reply=sock.recv(8192);
 if(!reply || index(reply,'200 OK')<0)die('bad HTTP reply\n');
 if(mode=='lease')while(sock.recv(8192));
 sock.close();
}
print(sprintf('PASS %d real HTTP %s cycles\n',count,mode));
''')
        # Start only the specific daemons needed by this test.
        startup = '''set -eu
mkdir -p /var/run/ubus
ubusd >/tmp/bus.log 2>&1 &
while [ ! -S /var/run/ubus/ubus.sock ]; do sleep 1; done
rpcd >/tmp/rpc.log 2>&1 &
ucode /fixture/publisher.uc >/tmp/pub.log 2>&1 &
exec sleep 600
'''
        created = run('docker','run','-d','--pull=never','--platform','linux/arm64',
                      '-v',str(fixture)+':/fixture:ro',
                      '-v',str(TOP/'openwrt/upgrade-uhttpd.sh')+':/upgrade-uhttpd.sh:ro',
                      '-v',str(artifacts)+':/uhttpd-apks:ro',
                      '--entrypoint','/bin/sh',IMAGE,'-ec',startup)
        assert created.returncode == 0, created.stderr
        container=created.stdout.strip()
        def execute(*args,**kw):return run('docker','exec',container,*args,**kw)
        def checked(*args,**kw):
            result=execute(*args,**kw)
            assert result.returncode==0, result.stdout+result.stderr
            return result.stdout
        def start():
            checked('sh','-ec', 'uhttpd -f -p 127.0.0.1:18080 -h /fixture -u /ubus -a '
                    '-n 3 -N 32 -t 3 -T 2 -k 1 >/tmp/http.log 2>&1 & echo $! >/tmp/http.pid')
            time.sleep(.2)
        def fd_count():
            return int(checked('sh','-ec','ls /proc/$(cat /tmp/http.pid)/fd | wc -l').strip())
        def health():
            assert 'http-healthy' in checked('wget','-q','-T','2','-O','-','http://127.0.0.1:18080/')
            assert 'cgi-healthy' in checked('wget','-q','-T','2','-O','-','http://127.0.0.1:18080/cgi-bin/probe')
            assert 'session' in checked('ubus','-t','2','list','session')
        def snapshot(name):
            target=fixture/name
            for path in ('usr/sbin/uhttpd','usr/lib/uhttpd_ubus.so',
                         'lib/libubox.so.20260213','lib/libblobmsg_json.so.20260213',
                         'lib/libjson_script.so.20260213','lib/apk/db/installed','etc/apk/world'):
                dest=target/path;dest.parent.mkdir(parents=True,exist_ok=True)
                result=run('docker','cp',container+':/'+path,dest)
                assert result.returncode==0,result.stderr
            return target
        try:
            for _ in range(40):
                if execute('ubus','-t','1','list','fixture.events').stdout.strip():break
                time.sleep(.1)
            else:raise AssertionError(checked('cat','/tmp/pub.log'))
            old=snapshot('old')
            start(); base=fd_count()
            checked('ucode','/fixture/client.uc','20','close')
            time.sleep(.3); before=fd_count()
            assert before>=base+15,(base,before)
            # At the small test connection limit, the old server stops accepting.
            checked('ucode','/fixture/client.uc','12','close')
            failed=execute('wget','-q','-T','1','-O','-','http://127.0.0.1:18080/')
            assert failed.returncode!=0, failed.stdout
            print(f'ROUND 1 PASS old build reproduces FD growth {base}->{before} and HTTP exhaustion',flush=True)
            checked('sh','-ec','kill $(cat /tmp/http.pid)')
            checked('sh','-ec',"printf '\n# preserved HTTP setting\n' >> /etc/config/uhttpd; "
                    "printf private-cert > /etc/uhttpd.crt; printf private-key > /etc/uhttpd.key; "
                    "sha256sum /etc/config/uhttpd /etc/uhttpd.crt /etc/uhttpd.key /etc/apk/world > /tmp/before.sha")
            result=checked('sh','/upgrade-uhttpd.sh','/',timeout=240)
            print(result,flush=True)
            # World may legitimately gain mandatory ubus if absent; in this image
            # both packages were already installed so even the world is unchanged.
            checked('sha256sum','-c','/tmp/before.sha')
            checked('sh','/upgrade-uhttpd.sh','/','check')
            new=snapshot('new')
            print('ROUND 2 PASS actual APK update preserves config, certificates, world; paired modules verified',flush=True)
            start(); base=fd_count()
            for mode in ('close','lease','missing'):
                checked('ucode','/fixture/client.uc','80',mode,timeout=40)
                time.sleep(.2); current=fd_count()
                assert current<=base+2,(mode,base,current)
                health()
                print(f'ROUND 3 PASS {mode}: 80 reconnects, FD {base}->{current}, static/CGI/session healthy',flush=True)
            # Untrusted / unauthenticated callers must remain rejected in normal mode.
            checked('sh','-ec','kill $(cat /tmp/http.pid); uhttpd -f -p 127.0.0.1:18080 -h /fixture '
                    '-u /ubus -n 3 -N 32 -t 3 -T 2 >/tmp/http.log 2>&1 & echo $! >/tmp/http.pid')
            time.sleep(.2)
            reply=json.loads(checked('wget','-q','-T','2','-O','-',
                                     'http://127.0.0.1:18080/ubus/subscribe/fixture.events'))
            assert reply.get('code') == -13,reply
            health()
            print('ROUND 4 PASS denied anonymous subscribe; normal CGI and rpcd remain available',flush=True)
            checked('sh','-ec','sha256sum /usr/sbin/uhttpd /usr/lib/uhttpd_ubus.so /lib/apk/db/installed >/tmp/after.sha')
            checked('sh','/upgrade-uhttpd.sh','/')
            checked('sha256sum','-c','/tmp/after.sha')
            checked('sh','-ec', '''mkdir -p /tmp/version-test/lib/apk/db
for name in uhttpd uhttpd-mod-ubus uhttpd-mod-ucode uhttpd-mod-lua; do
 printf 'P:%s\nV:%s\n\n' "$name" "$(cat /uhttpd-apks/version)"
done >/tmp/version-test/lib/apk/db/installed
sh /upgrade-uhttpd.sh /tmp/version-test check
sed -i '/^P:uhttpd-mod-lua$/{n;s/.*/V:2026.06.16~7b1bec45-r1/;}' /tmp/version-test/lib/apk/db/installed
if sh /upgrade-uhttpd.sh /tmp/version-test check; then exit 1; fi
''')
            print('ROUND 5 PASS repeated staging is idempotent; no package or binary rewrite',flush=True)
            # Optional plugins may already be present in an upgraded base. Start
            # with official plugin versions, then run the same production path.
            checked('sh','-ec','apk --scripts=no --commit-hooks=no add uhttpd-mod-lua uhttpd-mod-ucode',timeout=120)
            checked('sh','/upgrade-uhttpd.sh','/',timeout=120)
            checked('sh','/upgrade-uhttpd.sh','/','check')
            print('ROUND 5 PASS existing Lua/ucode plugins upgraded to matching versions',flush=True)
            runpy.run_path(str(Path(__file__).with_name('uhttpd-delivery.py')))['verify'](old,new)
            print('ROUND 6 PASS real diff generation/apply/rollback preserves user data and APK records',flush=True)
        finally:
            print(run('docker','logs',container).stderr,flush=True)
            print(execute('cat','/tmp/pub.log','/tmp/http.log').stdout,flush=True)
            result=run('docker','rm','-f',container)
            assert result.returncode == 0,result.stderr


if __name__=='__main__':main()
