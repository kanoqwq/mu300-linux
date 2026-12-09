"""Six offline regression rounds for the December regulatory/log/regexp backport.

Run with tools/build-release.py run. Uses registered kernel caches and existing
test images; no hardware access, package assembly, downloads or service changes.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import time

TOP=Path(__file__).resolve().parents[1]


def main():
    p=argparse.ArgumentParser()
    p.add_argument('--host-ucode',type=Path,required=True)
    p.add_argument('--feed-ucode',type=Path,required=True)
    p.add_argument('--workspace',type=Path,required=True)
    p.add_argument('--output',type=Path,required=True)
    p.add_argument('--resume-final-round',action='store_true',
                   help='Reuse completed rounds 1-5 after a test-fixture-only repair')
    a=p.parse_args();out=a.output.resolve();out.mkdir(parents=True,exist_ok=True)
    os.chdir('/')
    env=dict(os.environ,PATH=str(a.feed_ucode.resolve().parent)+':'+os.environ['PATH'],
             MU300_TEST_UCODE=str(a.feed_ucode.resolve()),PYTHONUTF8='1')
    gitdir=(TOP/'.git').read_text().strip().split(': ',1)[1]
    if len(gitdir)>2 and gitdir[1]==':':gitdir='/mnt/'+gitdir[0].lower()+gitdir[2:]
    env.update(GIT_DIR=gitdir,GIT_WORK_TREE=str(TOP),GIT_CONFIG_COUNT='1',
               GIT_CONFIG_KEY_0='safe.directory',GIT_CONFIG_VALUE_0=str(TOP))
    report={'hardware_accessed':False,'state':'running','rounds':[]}
    if a.resume_final_round:
        previous=json.loads((out/'results.json').read_text())
        completed=[r for r in previous['rounds'] if r['round']<6]
        if set(r['round'] for r in completed)!=set(range(1,6)) or any(r.get('returncode')!=0 for r in completed):
            raise RuntimeError('Rounds 1-5 must all have completed before resuming round 6')
        (out/'results.before-final-fixture-repair.json').write_text(json.dumps(previous,indent=2))
        failed=out/'round6-unit.log'
        if failed.exists():failed.rename(out/('round6-unit.fixture-failure-'+str(int(time.time()))+'.log'))
        report['rounds']=completed
        report['resumed_after_test_fixture_repair']=True
    def save():(out/'results.json').write_text(json.dumps(report,indent=2))
    def execute(round_no,label,command,extra=None):
        if a.resume_final_round and round_no<6:return
        record={'round':round_no,'label':label,'command':list(map(str,command)),'log':str(out/(label+'.log'))}
        report['rounds'].append(record);save();start=time.monotonic()
        with open(record['log'],'w') as log:
            result=subprocess.run(command,cwd=TOP,env=dict(env,**(extra or {})),stdout=log,stderr=subprocess.STDOUT)
        record.update(returncode=result.returncode,seconds=round(time.monotonic()-start,2));save()
        print(('PASS ' if result.returncode==0 else 'FAIL ')+str(round_no)+' '+label,flush=True)
        if result.returncode:raise RuntimeError('Failed '+label+'; see '+record['log'])
    def unit(round_no,*names):
        execute(round_no,'round'+str(round_no)+'-unit',[sys.executable,'-m','unittest','discover','-s','tests','-p',names[0],'-v']) if len(names)==1 else execute(round_no,'round'+str(round_no)+'-unit',[sys.executable,'-m','unittest','-v',*names],{'PYTHONPATH':str(TOP/'tests')})
    image='mu300-openwrt-ra-native:25.12.5'
    try:
        unit(1,'test_ucode_whole_match','test_sc2355_regdom_restore','test_modem_log_drain','test_regdb_boot')
        unit(2,'test_cellparse_ucode','test_registration_ucode','test_apn','test_hotspot','test_cpu_idle','test_usb_link')
        # Native musl ubus helpers, from the already-used isolated test image.
        bindir=out/'bus-tools';bindir.mkdir(exist_ok=True)
        cid=subprocess.check_output(['docker','create','--entrypoint','sh',image],text=True).strip()
        try:
            for name in ['ubus','ubusd']:
                path='/bin/ubus' if name=='ubus' else '/sbin/ubusd'
                subprocess.run(['docker','cp',cid+':'+path,str(bindir/(name+'.bin'))],check=True,capture_output=True)
                libraries=':'.join(map(str,[a.feed_ucode.resolve().parent.parent/'lib',a.feed_ucode.resolve().parent.parent/'usr/lib',a.host_ucode.resolve().parent.parent/'lib']))
                wrapper=bindir/name;wrapper.write_text('#!/bin/sh\nexec '+str(a.host_ucode.resolve().parent.parent/'lib/ld-musl-x86_64.so.1')+' --library-path '+libraries+' '+str(bindir/(name+'.bin'))+' "$@"\n');wrapper.chmod(0o755)
        finally:subprocess.run(['docker','rm',cid],check=True,stdout=subprocess.DEVNULL)
        execute(3,'round3-modem-rpc-events',[sys.executable,'-m','unittest','discover','-s','tests','-p','test_modemd.py','-v'],
                {'MU300_TEST_UBUS':str(bindir/'ubus'),'MU300_TEST_UBUSD':str(bindir/'ubusd')})
        if 'skipped' in (out/'round3-modem-rpc-events.log').read_text():
            raise RuntimeError('Real modem/RPC tests were skipped; supply working native modules')
        execute(3,'round3-traffic-policy-events',[sys.executable,'openwrt/tests/traffic-policy.py','--image',image,'--section','all'])
        execute(4,'round4-real-ota-preserve',[sys.executable,'openwrt/tests/traffic-policy-delivery.py'])
        execute(4,'round4-real-ota-backports',[sys.executable,'tests/test_upstream_pick_delivery.py'])
        for kv in ['7.2.8','6.18.54']:
            execute(5,'round5-kernel-'+kv,['docker','run','--rm','--pull=never','--cpus=8',
                    '-e','KV='+kv,'-e','MU300_OUT_DIR=/out',
                    '-v',str(TOP/'upstream')+':/work:ro','-v','mu300-mainline-clean-tf-7-2:/src',
                    '-v',str(a.workspace.resolve()/'kernels'/('mu300-'+kv))+':/out',
                    '--entrypoint','bash','mu300-mainline-build:latest','-c',
                    'bash /work/build.sh && bash /work/build-modules.sh wcn_bsp sprd_wlan_combo'])
        unit(6,'test_ucode_whole_match','test_sc2355_regdom_restore','test_modem_log_drain')
        execute(6,'round6-traffic-stress',[sys.executable,'openwrt/tests/traffic-policy.py','--image',image,'--section','stress'])
        execute(6,'round6-validation-legacy',[sys.executable,'tests/ucode_validation_corpus.py','--ucode',str(a.host_ucode.resolve())])
        execute(6,'round6-validation-feed',[sys.executable,'tests/ucode_validation_corpus.py','--ucode',str(a.feed_ucode.resolve())])
        report['state']='complete';save()
    except BaseException as error:
        report.update(state='failed',error=str(error));save();raise


if __name__=='__main__':main()
