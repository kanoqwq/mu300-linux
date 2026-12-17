// Pure policy for post-crash cellular recovery. State comes from the existing
// owners (netifd, the registration cache, the kernel log); no AT I/O here.
//
// A crash is: the modem rebooted while netifd still believed the WAN was up,
// so the bearer the AP holds is gone on the modem side and every TX completion
// comes back with sipa errcode 12 (2026-12-12: 800 in four minutes, no
// recovery, no netifd activity). The daemon acts on that, never on a guess.
'use strict';

// Registration states the bearer can live on (3GPP +CEREG/+C5GREG stat).
export function is_registered(stat) {
    return stat == 1 || stat == 5 || stat == 9 || stat == 10;
};

// Lines with 'errcode is 12' in the kernel log. The errored skb is freed, not
// counted in tx_errors, so the log is the only in-band evidence of the storm.
export function err12_count(dmesg) {
    let lines = split(dmesg ?? '', '\n'), n = 0;
    for (let i = 0; i < length(lines); i++)
        if (index(lines[i], 'errcode is 12') >= 0)
            n++;
    return n;
};

// decide(o): o = { wan_up, registered, err12_delta, blocked, cooldown, pending }
// wan_up: netifd says the WAN is up. registered: the data SIM is registered.
// err12_delta: 'errcode is 12' lines since the baseline (the daemon only
// advances the baseline when the lines are history: on a recovery, when an
// outstanding recovery is resolved, or when healthy with no new lines or a
// baseline an hour old, so a burst of events cannot consume the flood line
// by line). blocked: the user turned mobile data off by hand, the radio
// is frozen, or a SIM switch owns the modem. cooldown: seconds left after a
// failed attempt; a new attempt waits it out. pending: a recovery was issued
// and its outcome is not yet known.
// Returns { action: 'recover' | 'idle' | 'skip', log: null | string }.
// Silent unless a recovery starts: an idle daemon says nothing.
export function decide(o) {
    if (o.blocked)
        return { action: 'skip', log: null };
    if (o.pending)
        return { action: 'skip', log: null };
    if (o.cooldown > 0)
        return { action: 'skip', log: null };
    if (!o.wan_up || !o.registered)
        return { action: 'idle', log: null };
    if (o.err12_delta >= 5)
        return { action: 'recover', log: 'stale bearer after modem restart (sipa errcode 12 x' + o.err12_delta + '); re-running the WAN setup' };
    return { action: 'idle', log: null };
};
