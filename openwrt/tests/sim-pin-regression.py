"""Run the production scripts against an isolated OpenWrt userspace, never hardware."""
import argparse
from pathlib import Path
import subprocess


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--image',default='mu300-openwrt-ra-native:25.12.5')
    args=parser.parse_args()
    repo=Path(__file__).resolve().parents[2]
    app='luci-app-t551m' if (repo/'openwrt/luci-app-t551m').exists() else 'luci-app-mu300'
    root=repo/'openwrt'/app/'root'
    lib=root/'usr/libexec/unisoc-modem'
    tests=Path(__file__).resolve().parent
    base=['docker','run','--rm','--network','none','-e','TZ=UTC0',
          '-v',f'{lib}:/policy:ro','-v',f'{tests}:/tests:ro',
          '-v',f'{repo}:/repo:ro']
    for test in ('sim-pin.uc','traffic-retention.uc'):
        subprocess.run([*base,'--entrypoint','ucode',args.image,'-L','/policy/*.uc',f'/tests/{test}'],check=True)
    if app=='luci-app-t551m':
        scripts=['/tests/traffic-csv.uc','/tests/traffic-policy.uc']
    else:
        scripts=['/repo/tests/traffic_core.uc','/repo/tests/traffic_csv.uc']
    for script in scripts:
        subprocess.run([*base,'--entrypoint','ucode',args.image,'-L','/policy/*.uc',script],check=True)
    subprocess.run([*base,'-v',f'{root}/usr/libexec/rpcd/mu300dash:/usr/libexec/rpcd/mu300dash:ro',
                    '--entrypoint','/bin/sh',args.image,'/tests/sim-pin-rpc.sh'],check=True)


if __name__=='__main__':main()
