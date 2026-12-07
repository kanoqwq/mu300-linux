"""Six logged offline rounds. Does not build releases or access a device."""
import argparse
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor

def main():
    p=argparse.ArgumentParser()
    p.add_argument('--repositories',nargs='+',type=Path,required=True)
    a=p.parse_args();repos=[r.resolve() for r in a.repositories]
    output=repos[0]/'out/build-logs'/('traffic-alert-six-rounds-'+datetime.now(timezone.utc).strftime('%Y%m%d-%H%M%S'))
    output.mkdir(parents=True)
    report={'offline_only':True,'state':'running','rounds':[],'sources':{}}
    for repo in repos:
        app='luci-app-t551m' if (repo/'openwrt/luci-app-t551m').exists() else 'luci-app-mu300'
        report['sources'][str(repo)]={str(f.relative_to(repo)):hashlib.sha256(f.read_bytes()).hexdigest()
            for f in (repo/'openwrt'/app).rglob('*') if f.is_file() and 'traffic-alert' in f.name}
    def save(): (output/'results.json').write_text(json.dumps(report,indent=2)+'\n')
    save();print('Results:',output,flush=True)
    stages=[('1-projection', [('traffic-alert-native.py',['--section','projection']),('traffic-policy.py',['--section','unit'])]),
      ('2-real-rpc-sse-events',[('traffic-alert-native.py',['--section','events'])]),
      ('3-browser',[('traffic-alert-browser.py',[])]),
      ('4-policy-fault-recovery',[('traffic-policy.py',['--section','faults'])]),
      ('5-update-rollback',[('traffic-alert-delivery.py',[])]),
      ('6-sustained-original-policy',[('traffic-policy.py',['--section','stress'])])]
    def execute(job):
        name,repo,script,extra=job
        path=repo/'openwrt/tests'/script
        cmd=[sys.executable,str(path),*extra]
        if script=='traffic-alert-browser.py':
            win=lambda path:subprocess.check_output(['wslpath','-w',str(path)],text=True).strip()
            cmd=['/mnt/c/Python312/python.exe',win(path),'--repository',win(repo),'--output',win(repo/'work/traffic-alert-validation')]
        elif script!='traffic-alert-delivery.py':cmd+=['--repository',str(repo)]
        env=dict(os.environ,PYTHONDONTWRITEBYTECODE='1',PYTHONPATH=str(repo/'tests'),
            GIT_CONFIG_COUNT='2',GIT_CONFIG_KEY_0='safe.directory',GIT_CONFIG_VALUE_0=str(repo),
            GIT_CONFIG_KEY_1='safe.directory',GIT_CONFIG_VALUE_1=str(repo/'installer'))
        log=output/(name+'-'+repo.name+'-'+script+'.log');start=time.monotonic()
        with log.open('w') as stream:r=subprocess.run(cmd,stdout=stream,stderr=subprocess.STDOUT,env=env,cwd=repo)
        return {'repository':str(repo),'script':script,'returncode':r.returncode,
            'seconds':round(time.monotonic()-start,2),'log':str(log)}
    try:
        # Each repository uses its own private containers/temp roots and logs.
        os.chdir('/')
        with ThreadPoolExecutor(max_workers=3) as pool:
            for name,commands in stages:
                row={'round':name,'commands':[]};report['rounds'].append(row)
                for result in pool.map(execute,[(name,repo,script,extra) for repo in repos for script,extra in commands]):
                    row['commands'].append(result);save()
                    if result['returncode']:raise RuntimeError(Path(result['log']).read_text()[-7000:])
                row['state']='complete';save();print('PASS',name,flush=True)
        for repository,sources in report['sources'].items():
            for source,digest in sources.items():
                if hashlib.sha256((Path(repository)/source).read_bytes()).hexdigest()!=digest:raise RuntimeError('Source changed during validation: '+source)
        report['state']='complete';save()
    except BaseException as e:
        report.update(state='failed',error=str(e));save();raise

if __name__=='__main__':main()
