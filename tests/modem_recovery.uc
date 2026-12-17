// Modem-crash recovery policy: the pure decision table. Run with:
//   ucode tests/modem_recovery.uc
'use strict';
import * as policy from '../openwrt/overlay/opt/mu300/lib/modem-recovery.uc';

let count = 0;
function check(test, name) {
    if (!test) die('FAIL: ' + name + '\n');
    count++;
}

function base() {
    return { wan_up: true, registered: true, err12_delta: 0, blocked: false,
        cooldown: 0, pending: false };
}

function decide(o) {
    let d = base();
    for (let k in o) d[k] = o[k];
    return policy.decide(d);
}

// Registered stats (3GPP registration states the bearer can live on).
let registered = [1, 5, 9, 10];
for (let i = 0; i < length(registered); i++)
    check(policy.is_registered(registered[i]), 'registered ' + registered[i]);
let unregistered = [0, 2, 3, 4, 6, 7, 8, 11, null];
for (let i = 0; i < length(unregistered); i++)
    check(!policy.is_registered(unregistered[i]), 'not registered ' + unregistered[i]);

// errcode 12 lines are the only in-band evidence of the dead data path.
check(policy.err12_count('') == 0, 'empty log');
check(policy.err12_count(null) == 0, 'null log');
check(policy.err12_count('sipa 25220000.sipa: errcode is 12\nsipa 25220000.sipa: errcode is 2\n') == 1,
    'one err12 among others');
check(policy.err12_count('sipa 25220000.sipa: errcode is 12\nsipa 25220000.sipa: errcode is 12\n') == 2,
    'two err12 lines');

let d = decide({});
check(d.action == 'idle' && d.log == null, 'healthy is silent');

// The 2026-12-12 incident: WAN up, registered, errcode 12 flooding.
d = decide({ err12_delta: 800 });
check(d.action == 'recover' && d.log != null, 'flood recovers and logs');

// A handful of stray errors is noise, not a dead bearer.
d = decide({ err12_delta: 4 });
check(d.action == 'idle', 'four errors stay idle');
d = decide({ err12_delta: 5 });
check(d.action == 'recover', 'five errors recover');

// netifd already tore the WAN down: the network-recovery path owns that.
d = decide({ wan_up: false, err12_delta: 800 });
check(d.action == 'idle', 'wan down stays idle');

// The modem is not attached: re-dialling cannot help.
d = decide({ registered: false, err12_delta: 800 });
check(d.action == 'idle', 'not registered stays idle');

// The user turned mobile data off by hand, the radio is frozen, or a SIM
// switch owns the modem: never revive a connection the user did not want.
d = decide({ blocked: true, err12_delta: 800 });
check(d.action == 'skip' && d.log == null, 'blocked is silent');

// One recovery at a time.
d = decide({ pending: true, err12_delta: 800 });
check(d.action == 'skip', 'outstanding recovery skips');
d = decide({ cooldown: 120, err12_delta: 800 });
check(d.action == 'skip', 'cooldown skips');

print('PASS modem-recovery policy (' + count + ' checks)\n');
