"""Transient AT transport gaps while SIM/RF is already starting must be bounded waits."""
import json
import unittest

import test_v50_sim as v50


class Readiness(unittest.TestCase):
    def fixtures(self):
        return [(v50.V50Cards, 'v50', 3), (v50.V50Cards, 'v50', 2)]

    def install_fault(self, f):
        original = f.stubs/'mu300-at-original'
        original.write_bytes((f.stubs/'mu300-at').read_bytes())
        original.chmod(0o755)
        f.stub('mu300-at', '''exec python3 - "$@" <<'PY'
import os,sys,subprocess
from pathlib import Path
root=Path(os.environ['STUBLOG']);cmd=sys.argv[-1]
if os.environ.get('READINESS_RESTORE_EMPTY') and (root/'failed-logical-once').exists() and 'CPIN?' in cmd:
 print('+CME ERROR: 10');sys.exit(0)
phase='pin' if 'CPIN?' in cmd else 'rf' if 'CFUN?' in cmd and (root/'rf-on-seen').exists() else None
if os.environ.get('READINESS_RESTORE_ONLY') and not (root/'failed-logical-once').exists():phase=None
if phase and os.environ.get('READINESS_FAULT')==phase:
 p=root/(phase+'-transport-gaps');n=int(p.read_text()) if p.exists() else 0
 if n<int(os.environ.get('READINESS_GAPS','2')):
  p.write_text(str(n+1));print('mu300-at: no answer from the daemon',file=sys.stderr);sys.exit(1)
rc=subprocess.call([str(Path(os.environ['MU300_BIN'])/'mu300-at-original'),*sys.argv[1:]])
if '+SFUN=4' in cmd and rc==0:(root/'rf-on-seen').touch()
sys.exit(rc)
PY''')

    def exercise(self, phase, gaps=2, success=True, restored=False, empty=False):
        for cls, model, target in self.fixtures():
            if empty and target==3:continue  # Exercise the previously unused peer stack.
            f=cls();f.setUp()
            try:
                self.install_fault(f)
                for shell in f.each_shell():
                    with self.subTest(model=model,target=target,shell=shell,phase=phase):
                        initial=dict(f.initial)
                        if empty:initial['cfun']=[1,0]
                        f.state.write_text(json.dumps(initial))
                        for name in ('chip_select','psim_select'):
                            (f.hw/name).write_text('1\n' if model=='f50pro' else '0\n')
                        for name in ('pin-transport-gaps','rf-transport-gaps','rf-on-seen','commands','failed-logical-once'):
                            (f.tmp/name).unlink(missing_ok=True)
                        marker=f.run/'mu300'/f'{model}-switch-incomplete'
                        marker.unlink(missing_ok=True)
                        env=dict(READINESS_FAULT=phase,READINESS_GAPS=str(gaps))
                        if restored:env.update(FAIL_LOGICAL='1',READINESS_RESTORE_ONLY='1')
                        if empty:env.update(READINESS_RESTORE_EMPTY='1')
                        result=f.call(shell,'apply',str(target),**env)
                        state=json.loads(f.state.read_text())
                        if success:
                            self.assertEqual(result.returncode,0,result.stderr)
                            self.assertEqual(state[model+'_card'],target)
                            self.assertTrue(state['up'])
                            self.assertFalse(marker.exists())
                            status=json.loads(f.call(shell,'status').stdout)
                            self.assertTrue(status['ready'])
                            self.assertEqual(status['active_card'],target)
                        elif restored:
                            self.assertNotEqual(result.returncode,0)
                            self.assertIn('sim_switch_failed_restored',result.stderr)
                            self.assertFalse(marker.exists())
                            self.assertTrue(state['up'])
                            self.assertTrue(json.loads(f.call(shell,'status').stdout)['ready'])
                            self.assertEqual(state[model+'_card'],f.initial[model+'_card'])
                            if empty:
                                self.assertEqual(state['cfun'],[1,0])
                                self.assertNotIn('AT+SPACTCARD=0;+SFUN',(f.tmp/'commands').read_text())
                        else:
                            self.assertNotEqual(result.returncode,0)
                            active=target==3
                            self.assertIn('sim_rollback_failed' if active else 'sim_switch_failed_restored',result.stderr)
                            self.assertEqual(marker.exists(),active)
                            self.assertEqual(json.loads(f.call(shell,'status').stdout)['ready'],not active)
                            if not active:self.assertEqual(state['cfun'][0],1)
                            self.assertEqual(state.get(model+'_card'),f.initial[model+'_card'])
                            # Original budget: eight SIM checks on the target,
                            # then eight while restoring the previous source.
                            self.assertEqual(int((f.tmp/(phase+'-transport-gaps')).read_text()),16)
                        self.assertFalse((f.run/'unisoc-data-sim-switch').exists())
                        self.assertFalse((f.run/'mu300/sim-sequence').exists())
            finally:
                f.tearDown()

    def test_sim_transport_gaps_do_not_poison_recovery_state(self):
        self.exercise('pin')

    def test_rf_transport_gaps_do_not_poison_recovery_state(self):
        self.exercise('rf')

    def test_persistent_failure_remains_bounded_and_does_not_fake_readiness(self):
        self.exercise('pin',gaps=999,success=False)

    def test_rollback_waits_through_transport_gaps_before_releasing_readiness(self):
        self.exercise('pin',success=False,restored=True)

    def test_rollback_allows_original_empty_peer_without_disabling_old_data_stack(self):
        self.exercise('pin',gaps=0,success=False,restored=True,empty=True)


if __name__=='__main__':
    unittest.main(verbosity=2)
