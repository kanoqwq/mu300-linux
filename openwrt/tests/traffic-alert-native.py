"""Isolated native ucode and actual accounting/ubus alert tests."""
import argparse
from pathlib import Path
import subprocess

def main():
    p=argparse.ArgumentParser()
    p.add_argument('--repository',type=Path,default=Path(__file__).resolve().parents[2])
    p.add_argument('--section',choices=('projection','events'),required=True)
    a=p.parse_args();repo=a.repository.resolve()
    app='luci-app-t551m' if (repo/'openwrt/luci-app-t551m').exists() else 'luci-app-mu300'
    lib=repo/'openwrt'/app/'root/usr/libexec/unisoc-modem'
    script,exe=('traffic-alert.uc','ucode') if a.section=='projection' else ('traffic-alert-native.sh','sh')
    subprocess.run(['docker','run','--rm','--pull=never','--network','none','--cpus=1','--memory=128m',
        '--mount',f'type=bind,src={lib},dst=/policy,readonly',
        '--mount',f'type=bind,src={repo}/openwrt/tests,dst=/tests,readonly',
        '--entrypoint',exe,'mu300-openwrt-ra-native:25.12.5','/tests/'+script],check=True)

if __name__=='__main__': main()
