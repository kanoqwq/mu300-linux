"""Six documented offline rounds, using real ucode/ubus/Chromium/OTA owners.

Invoke through tools/build-release.py run. --host-ucode is an explicitly selected
host interpreter, used for shell + ucode SIM transactions (never a firmware input).
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import time


def main():
    p=argparse.ArgumentParser()
    p.add_argument('--repositories',type=Path,nargs='+',required=True)
    p.add_argument('--host-ucode',type=Path,required=True)
    p.add_argument('--workspace',type=Path,required=True)
    p.add_argument('--windows-python',default='/mnt/c/Python312/python.exe')
    p.add_argument('--output',type=Path,required=True)
    a=p.parse_args();repos=[r.resolve() for r in a.repositories];out=a.output.resolve();out.mkdir(parents=True,exist_ok=True)
    interpreter=a.host_ucode.resolve()
    env=dict(os.environ,PATH=str(interpreter.parent)+':'+os.environ['PATH'],PYTHONUTF8='1')
    env.pop('MU300_TEST_UCODE',None)
    env['U30PRO_WORKSPACE']=str(a.workspace.resolve())
    env['GIT_CONFIG_COUNT']=str(len(repos)*2)
    for i,r in enumerate(repos):
        for k,path in ((i*2,r),(i*2+1,r/'installer')):
            env['GIT_CONFIG_KEY_'+str(k)]='safe.directory';env['GIT_CONFIG_VALUE_'+str(k)]=str(path)
    image='mu300-openwrt-ra-native:25.12.5'
    receipt={'hardware_accessed':False,'rounds':[],'image':subprocess.check_output(['docker','image','inspect','--format','{{.Id}}',image],text=True).strip()}
    def fingerprints():
        result={}
        for r in repos:
            app='luci-app-t551m' if (r/'openwrt/luci-app-t551m').exists() else 'luci-app-mu300'
            for path in [*list((r/'openwrt'/app/'root/usr/libexec/unisoc-modem').glob('wifi-sleep*')),
                         r/'openwrt'/app/'htdocs/luci-static/resources/mu300/wifi-sleep.js',
                         r/'openwrt'/app/'root/etc/init.d/unisoc-wifi-sleep',
                         r/'openwrt'/app/'root/etc/hotplug.d/power_supply/90-unisoc-wifi-sleep',
                         r/'openwrt'/app/'root/etc/hotplug.d/extcon/90-unisoc-wifi-sleep']:
                result[str(path)]=hashlib.sha256(path.read_bytes()).hexdigest()
        return result
    before=fingerprints();receipt['inputs']=before
    def execute(round_number,repo,name,cmd,extra=None):
        e=dict(env,PYTHONPATH=str(repo/'tests')+':'+str(repo/'openwrt/tests'))
        e.update(extra or {})
        log=out/f'{round_number}-{repo.name}-{name}.log';start=time.monotonic()
        # Docker bind mounts can invalidate a Windows-mounted cwd. All paths
        # and subprocess cwd values are explicit; no relative cache selection.
        os.chdir('/')
        with log.open('w') as stream:
            result=subprocess.run([str(v) for v in cmd],cwd=str(repo),env=e,stdout=stream,stderr=subprocess.STDOUT)
        row=dict(round=round_number,repository=repo.name,check=name,code=result.returncode,seconds=round(time.monotonic()-start,2),log=str(log))
        receipt['rounds'].append(row);(out/'results.json').write_text(json.dumps(receipt,indent=2)+'\n')
        print(f'round {round_number} {repo.name} {name}: {result.returncode}',flush=True)
        if result.returncode:
            print(log.read_text()[-5000:],flush=True);raise SystemExit(result.returncode)
    def docker(repo,script,mode=None,screen=False,command=None):
        app='luci-app-t551m' if (repo/'openwrt/luci-app-t551m').exists() else 'luci-app-mu300'
        base=repo/'openwrt'/app/'root/usr/libexec'
        cmd=['docker','run','--rm','--pull=never','--network','none','--cpus=1','--memory=128m']
        if mode:cmd+=['--env','WIFI_SLEEP_TEST_CASE='+mode]
        for src,dst in ((base/'unisoc-modem','/policy'),(base/'rpcd','/rpc'),(repo/'openwrt/tests','/tests'),
                        (repo/'openwrt'/app/'root/etc/hotplug.d','/hooks')):
            cmd+=['--mount',f'type=bind,src={src},dst={dst},readonly']
        if screen:cmd+=['--mount',f'type=bind,src={repo}/devices/common/infoscreen/base,dst=/screen,readonly']
        return cmd+['--entrypoint','sh',image]+(['-c',command] if command else ['-c','exec '+('ucode ' if script.endswith('.uc') else 'sh ')+'/tests/'+script])
    for r in repos:
        setup='ucode /tests/wifi-sleep-unit.uc && mkdir -p /tmp/input-fixture/dev/input /tmp/input-fixture/sys/class/input/event0/device/capabilities /tmp/input-fixture/usr/share/unisoc-wifi-sleep && echo "10000000000000 0" >/tmp/input-fixture/sys/class/input/event0/device/capabilities/key && echo evdev >/tmp/input-fixture/usr/share/unisoc-wifi-sleep/keys && mkfifo /tmp/input-fixture/dev/input/event0 && exec 9<> /tmp/input-fixture/dev/input/event0 && ucode /tests/wifi-sleep-input.uc'
        execute(1,r,'policy-input',docker(r,'',command=setup))
    for r in repos:
        execute(2,r,'real-events-deadline-restart',docker(r,'wifi-sleep-native.sh'))
        execute(2,r,'automatic-deadline-cancel-rearm',docker(r,'wifi-sleep-timers.sh'))
        execute(2,r,'charging-events-and-timers',docker(r,'wifi-sleep-native.sh','power'))
    for r in repos:
        execute(3,r,'faults-concurrency-rpc',docker(r,'wifi-sleep-native.sh','faults'))
        execute(3,r,'wake-event-bursts',docker(r,'wifi-sleep-native.sh','wake-events'))
    for r in repos:
        win='D:'+str(r).split('/mnt/d',1)[1] if str(r).startswith('/mnt/d/') else str(r)
        execute(4,r,'browser',[a.windows_python,'-X','utf8',win+'/openwrt/tests/wifi-sleep-browser.py','--repository',win])
        if (r/'devices/common/infoscreen/base').exists():
            execute(4,r,'e5-settings',docker(r,'wifi-sleep-settings.uc',screen=True))
        if (r/'devices/u30pro/native').exists():
            execute(4,r,'native-screen-card',[sys.executable,'-m','unittest','test_u30pro_screen_traffic','test_u30pro_screen_gateway','test_u30pro_card_pair','test_f50pro_cards.F50ProCards.test_pair_resumes_old_registration_wait_and_keeps_manual_off'])
        elif (r/'tests/test_v50_sim.py').exists():
            execute(4,r,'v50-registration-recovery',[sys.executable,'-m','unittest','test_v50_sim.V50Cards.test_physical_switch_releases_old_registration_wait_preserving_data_intent','test_sysd_service'])
    for r in repos:
        execute(5,r,'real-ota-ordinary-rollback',[sys.executable,str(r/'openwrt/tests/wifi-sleep-delivery.py')])
        if (r/'devices/u30pro/native').exists():
            execute(5,r,'native-screen-delivery',[sys.executable,'-m','unittest',
                'test_u30pro_screen_traffic_delivery.OrdinaryTraffic.test_first_and_followup_preserve_both_ledgers_and_choices',
                'test_u30pro_screen_traffic_delivery.DifferentialTraffic'])
        if (r/'devices/common/infoscreen/base').exists():
            execute(5,r,'shared-screen-delivery',[sys.executable,str(r/'devices/common/infoscreen/tests/test_output_delivery.py'),'--profile','e5'])
    for r in repos:execute(6,r,'sustained-native-events',docker(r,'wifi-sleep-native.sh','stress'))
    if before!=fingerprints():raise RuntimeError('Sources changed during validation; rerun the final matrix')
    receipt['complete']=True;(out/'results.json').write_text(json.dumps(receipt,indent=2)+'\n')
    print('PASS six offline rounds; hardware acceptance remains separate',flush=True)


if __name__=='__main__':main()
