"""Run inside an isolated ARM64 fixture with Python, ubusd and ucode.

Uses actual production modules. Never run against a device/system ubus socket.
"""
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import time


def main():
    with tempfile.TemporaryDirectory(prefix='alert-churn-') as folder:
        root=Path(folder);lib=root/'lib';lib.mkdir()
        for p in Path('/policy').glob('traffic*'):
            if p.is_file():shutil.copyfile(p,lib/p.name)
        source=(lib/'traffic-alert.uc').read_text()
        assert 'notify.set(-1);lease.set(-1);' in source
        os.makedirs('/var/run/ubus',exist_ok=True)
        assert not Path('/var/run/ubus/ubus.sock').exists(), 'Require a private container'
        bus=subprocess.Popen(['ubusd'],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
        def rpc(obj,method='get',data='{}'):
            return subprocess.run(['ubus','-t','2','call',obj,method,data],capture_output=True)
        try:
            time.sleep(.5)
            for mode in ('negative','churn','mixed','lease','multi','restart'):
                text=source.replace('notify.set(-1);lease.set(-1);','notify.cancel();lease.cancel();') if mode=='negative' else source
                (lib/'traffic-alert.uc').write_text(text)
                base=root/mode;base.mkdir()
                env=dict(os.environ,MU300_TRAFFIC_DIR=str(base/'disk'),MU300_TRAFFIC_RUN=str(base/'run'),
                         MU300_TRAFFIC_BUS='unisoc.traffic.churn',MU300_TRAFFIC_DEVICES='[]')
                for k in ('MU300_TRAFFIC_DIR','MU300_TRAFFIC_RUN'):Path(env[k]).mkdir()
                daemon=subprocess.Popen(['ucode','-g','1000',str(lib/'traffic')],env=env,stdout=subprocess.DEVNULL,stderr=subprocess.PIPE)
                keeper=None;cycles=0
                try:
                    for _ in range(30):
                        if rpc('unisoc.traffic.churn-alerts').returncode==0:break
                        time.sleep(.1)
                    else:raise AssertionError('RPC did not appear')
                    if mode=='lease':
                        lease_id=subprocess.check_output(['ubus','-v','list','unisoc.traffic.churn-alerts']).splitlines()[0]
                        keeper=subprocess.Popen(['ubus','subscribe','unisoc.traffic.churn-alerts'],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
                    start=time.monotonic();duration=34 if mode=='lease' else 4
                    while time.monotonic()-start<duration and daemon.poll() is None:
                        subs=[subprocess.Popen(['ubus','subscribe','unisoc.traffic.churn-alerts'],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL) for _ in range(3 if mode=='multi' else 1)]
                        try:
                            rpc('unisoc.traffic.churn-alerts')
                            if mode=='mixed':
                                subprocess.run(['ubus','send','unisoc.traffic.churn','{}'],check=True)
                                subprocess.run(['ubus','send','mu300.sim-state','{}'],check=True)
                            time.sleep(.04)
                        finally:
                            for p in subs:p.kill();p.wait()
                        time.sleep(.04);cycles+=1
                    if mode=='negative':
                        daemon.wait(timeout=3);assert daemon.returncode==-11,daemon.returncode
                    else:
                        assert daemon.poll() is None,(mode,daemon.returncode,daemon.stderr.read())
                        assert rpc('unisoc.traffic.churn').returncode==0
                        assert rpc('unisoc.traffic.churn-alerts').returncode==0
                        if keeper is not None:
                            # CLI subscribers may remain running after removal.
                            # Check actual object identity rather than CLI exit.
                            after=subprocess.check_output(['ubus','-v','list','unisoc.traffic.churn-alerts']).splitlines()[0]
                            assert after!=lease_id,(lease_id,after)
                    print('PASS',mode,'cycles',cycles,flush=True)
                finally:
                    if keeper is not None and keeper.poll() is None:keeper.kill();keeper.wait()
                    if daemon.poll() is None:daemon.terminate()
                    daemon.wait(timeout=5)
        finally:
            bus.terminate();bus.wait(timeout=5)


if __name__=='__main__':main()
