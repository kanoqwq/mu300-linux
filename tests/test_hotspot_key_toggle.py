"""Run the hotspot CLI against isolated libuci files and a fake netifd owner."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

TOP = Path(__file__).resolve().parents[1]
LIB = TOP/'openwrt/luci-app-mu300/root/usr/libexec/unisoc-modem'
UCODE = os.environ.get('UCODE_BIN') or shutil.which('ucode')


@unittest.skipUnless(UCODE, 'native ucode with fs/uci modules required')
class KeyToggle(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix='hotspot-key-')
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        for name in ('config', 'delta'):
            (self.root/name).mkdir()
        (self.root/'config/wireless').write_text("""config wifi-device 'radio0'
 option disabled '1'
 option channel '36'
config wifi-device 'radio1'
 option disabled '1'
config wifi-iface 'renamed_ap'
 option device 'radio0'
 option mode 'ap'
 option ifname 'wlan0'
 option disabled '1'
 option ssid 'KEEP SSID'
 option key 'KEEP PASSWORD'
config wifi-iface 'other_ap'
 option device 'radio1'
 option mode 'ap'
 option disabled '1'
""")
        self.original = self.config()
        (self.root/'runtime').write_text('{}')
        (self.root/'hotspot.uc').write_bytes((LIB/'hotspot.uc').read_bytes())
        (self.root/'ubus.uc').write_text("""import * as fs from 'fs';
let failure=null;
export function connect() {
 return {call:(object,method,args)=>{
  if(object=='network.wireless' && method=='status')return json(fs.readfile(getenv('TEST_ROOT')+'/runtime'));
  if(object!='network' || method!='reload')die('unexpected RPC');
  let f=fs.open(getenv('TEST_ROOT')+'/calls','a');f.write('reload\\n');f.close();
  if(getenv('TEST_FAIL')){failure='failed';return null;}
  return null; // successful netifd reload has no reply body
 }};
};
export function error(clear) {let e=failure;if(clear)failure=null;return e;};
""")
        source = (LIB/'hotspot').read_text().replace("from 'ubus'", "from './ubus.uc'")
        source = source.replace('c=cursor()', "c=cursor(getenv('TEST_ROOT')+'/config',getenv('TEST_ROOT')+'/delta')")
        source = source.replace("'/run/unisoc-modem-hotspot.lock'", "getenv('TEST_ROOT')+'/lock'")
        (self.root/'cli.uc').write_text(source)

    def config(self):
        return (self.root/'config/wireless').read_text()

    def save_enabled(self):
        (self.root/'config/wireless').write_text(self.original.replace("option disabled '1'", "option disabled '0'", 1)
                                                .replace("option ifname 'wlan0'\n option disabled '1'", "option ifname 'wlan0'\n option disabled '0'"))

    def invoke(self, action='toggle', *more, fail=False):
        env = dict(os.environ, TEST_ROOT=str(self.root))
        env.pop('TEST_FAIL', None)
        if fail:
            env['TEST_FAIL'] = '1'
        result = subprocess.run([UCODE, str(self.root/'cli.uc'), action, *more], env=env,
                                capture_output=True, text=True, timeout=10)
        self.assertTrue(result.stdout.strip(), result.stderr)
        return result.returncode, json.loads(result.stdout)

    def test_luci_disabled_ap_and_radio_reopen_then_close(self):
        rc, result = self.invoke()
        self.assertEqual(rc, 0, result)
        self.assertEqual(result['op'], 'wifi on')
        state = self.config()
        self.assertIn("option disabled '0'", state)
        self.assertIn("option key 'KEEP PASSWORD'", state)
        self.assertIn("option ssid 'KEEP SSID'", state)
        self.assertIn("config wifi-device 'radio1'\n\toption disabled '1'", state)
        rc, result = self.invoke()
        self.assertEqual((rc, result['op']), (0, 'wifi off'))
        self.assertEqual((self.root/'calls').read_text().splitlines(), ['reload', 'reload'])

    def test_runtime_down_does_not_override_saved_enabled_intent(self):
        self.save_enabled()
        rc, result = self.invoke()
        self.assertEqual((rc, result['op']), (0, 'wifi off'))

    def test_hold_while_asleep_means_on_and_leaves_the_saved_setting(self):
        self.save_enabled()
        before = self.config()
        # The wake of the key may have the radio down, coming up or up by now; none of them makes it "off".
        for runtime in ('{}', '{"radio0":{"pending":true}}', '{"radio0":{"up":true}}'):
            (self.root/'runtime').write_text(runtime)
            self.assertEqual(self.invoke('toggle', 'asleep'), (0, {'ok': 1, 'op': 'wifi on', 'unchanged': 1}), runtime)
        self.assertEqual(self.config(), before)
        self.assertFalse((self.root/'calls').exists())
        self.assertFalse((self.root/'lock').exists())

    def test_saved_off_switches_on_even_with_a_sleep_record(self):
        rc, result = self.invoke('toggle', 'asleep')
        self.assertEqual((rc, result['op'], result['pending']), (0, 'wifi on', 1))
        self.assertIn("option ifname 'wlan0'\n\toption disabled '0'", self.config())
        self.assertEqual((self.root/'calls').read_text().splitlines(), ['reload'])

    def test_pending_radio_and_busy_lock_do_not_write(self):
        (self.root/'runtime').write_text('{"radio0":{"pending":true}}')
        rc, result = self.invoke()
        self.assertNotEqual(rc, 0)
        self.assertEqual(self.config(), self.original)
        (self.root/'runtime').write_text('{}')
        (self.root/'lock').mkdir()
        (self.root/'lock/pid').write_text(str(os.getpid()))
        rc, result = self.invoke()
        self.assertNotEqual(rc, 0)
        self.assertEqual(self.config(), self.original)
        self.assertFalse((self.root/'calls').exists())

    def test_unapplied_luci_edit_is_preserved(self):
        code = """import {cursor} from 'uci';let c=cursor(ARGV[0],ARGV[1]);
c.set('wireless','renamed_ap','ssid','PENDING USER EDIT');c.save('wireless');"""
        subprocess.run([UCODE, '-e', code, str(self.root/'config'), str(self.root/'delta')], check=True)
        rc, result = self.invoke()
        self.assertNotEqual(rc, 0)
        self.assertEqual(self.config(), self.original)
        self.assertIn('PENDING USER EDIT', (self.root/'delta/wireless').read_text())
        self.assertFalse((self.root/'calls').exists())

    def test_reload_failure_reports_saved_state_and_explicit_retry(self):
        rc, result = self.invoke(fail=True)
        self.assertNotEqual(rc, 0)
        self.assertEqual(result['saved'], 1)
        rc, result = self.invoke('on')
        self.assertEqual(rc, 0, result)
        self.assertEqual((self.root/'calls').read_text().splitlines(), ['reload', 'reload'])

    def test_default_input_dispatch_uses_persistent_hotspot_owner(self):
        source = (TOP/'rootfs/overlay/opt/mu300/bin/mu300-sysd').read_text()
        block = source[source.index('function press_rest('):source.index('\npress_next = function')]
        program = """let wifi_last=null,calls=[],finished=0;
const KEY_POWER=116;function is_openwrt(){return true;}
function button_model(){return 'u30air';}function press_next(){finished++;}
function button_done(argv,cb){push(calls,argv);cb(0);}
function log(tag,text){}function hotspot_is_up(cb){die('old runtime probe used');}
"""+block+"""
press_rest(138,'long');
if(sprintf('%J',calls)!=sprintf('%J',[['/usr/libexec/unisoc-modem/hotspot','toggle']]) || finished!=1)
 die('wrong default Wi-Fi owner');
"""
        subprocess.run([UCODE, '-e', program], check=True, timeout=10)

    def test_key_line_looks_for_the_sleep_before_its_wake_and_passes_it_on(self):
        source = (TOP/'rootfs/overlay/opt/mu300/bin/mu300-sysd').read_text()
        keys = source[source.index('const KEY_POWER'):source.index('// The existing LED helper owns')]
        line = source[source.index('function on_line('):source.index('\nfunction helper_close')]
        program = """const R='';let parts={keys:true},wifi_bus=null,asleep=false,calls=[],custom=3,timers=[],settings={};
const uloop={timer:(ms,cb)=>{let t={run:cb};t.cancel=()=>{t.run=()=>{};};push(timers,t);return t;}};
function require(name){return {cursor:p=>({get:(config,section,key)=>settings[key],unload:()=>{}})};}
function exists(p){return p=='/run/unisoc-wifi-sleep/sleep.json'?asleep:
 p in ['/etc/openwrt_release','/proc/device-tree/charger_policy_service'];}
// wifi-sleep: the wake ends the sleep and removes the record
function ubus_connect(){return {event:(name,msg)=>{if(name=='unisoc.wifi-wake')asleep=false;}};}
function num(k,v){return v;}function deadline(s,p){return null;}function idle_check(){}
function log(tag,text){die(text);}
function spawn(argv,cb){if(argv[0]!='mu300-led')push(calls,join(' ',argv));
 cb(argv[0]=='/usr/libexec/unisoc-modem/buttons'?custom:0);return null;}
""" + keys + line + """
key_model='u30air';
function hold(slept){asleep=slept;calls=[];on_line('138 long');return join(', ',calls);}
function twice(slept){asleep=slept;calls=[];on_line('138 short');on_line('138 short');
 for(let t in timers)t.run();return join(', ',calls);}
const B='/usr/libexec/unisoc-modem/buttons run function ',H='/usr/libexec/unisoc-modem/hotspot toggle';
function check(got,want){if(got!=want)die('got '+got+', want '+want);}
check(hold(true),B+'long asleep, '+H+' asleep');
check(hold(false),B+'long, '+H);
custom=0;settings.u30air_button_double='toggle-wifi';
check(twice(true),B+'double asleep');
check(twice(false),B+'double');
"""
        result = subprocess.run([UCODE, '-e', program], capture_output=True, text=True, timeout=10)
        self.assertEqual(result.returncode, 0, result.stdout+result.stderr)


if __name__ == '__main__':
    unittest.main(verbosity=2)
