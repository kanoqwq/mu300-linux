#!/usr/bin/env python3
"""Apply the tracked legacy patch order to two files read from stock caches."""
import argparse
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile

TOP=Path(__file__).resolve().parents[1]


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--volume',required=True)
    parser.add_argument('--image',default='mu300-kbuild:latest')
    args=parser.parse_args()
    def stock(repo,path):
        return subprocess.check_output(['docker','run','--rm','--pull=never','-v',args.volume+':/stock:ro',
            '--entrypoint','git',args.image,'-c','safe.directory=/stock/'+repo,
            '-C','/stock/'+repo,'show','HEAD:'+path],text=True)
    def apply(root,path,patches):
        applied=[]
        for patch in patches:
            sections=re.split(r'(?m)(?=^--- a/)',patch.read_text())
            selected=''.join(s for s in sections if s.startswith('--- a/'+path+'\n'))
            if not selected:continue
            result=subprocess.run(['patch','-s','-f','-p1','-d',str(root)],input=selected,
                capture_output=True,text=True)
            if result.returncode:raise AssertionError(patch.name+'\n'+result.stdout+result.stderr)
            applied.append(patch.name)
        print('Applied in build order:',', '.join(applied),flush=True)
        return applied
    with tempfile.TemporaryDirectory(prefix='edma-legacy-') as folder:
        root=Path(folder)
        wcn='drivers/unisoc_platform/sprdwcn/pcie/edma_engine.c'
        wlan='sc2355/pcie.c'
        for path,data in ((wcn,stock('zte-u30air',wcn)),
                          (wlan,stock('realme','kernel_modules/kernel5.4/wcn/wlan/wlan_combo/'+wlan))):
            target=root/path;target.parent.mkdir(parents=True,exist_ok=True);target.write_text(data)
        patches=TOP/'kernel/patches'
        names=re.search(r'^KPATCHES="([^"]+)"',(TOP/'kernel/build-all.sh').read_text(),re.M).group(1).split()
        used=apply(root,wcn,[patches/(name+'.patch') for name in names])
        assert used[-1]=='sprdwcn-zz-edma-backpressure.patch',used
        used=apply(root,wlan,sorted(patches.glob('wlan_combo-*.patch')))
        assert 'wlan_combo-zz-edma-backpressure.patch' in used
        env={**os.environ,'MU300_EDMA_SOURCE':str(root/wcn),'MU300_EDMA_WLAN_SOURCE':str(root/wlan)}
        subprocess.run([sys.executable,'-m','unittest','discover','-s','tests',
                        '-p','test_wifi_edma_backpressure.py','-v'],cwd=TOP,env=env,check=True)
        print('PASS full legacy patch order for both changed files and seven production-C regressions',flush=True)


if __name__=='__main__':main()
