// Pure decisions shared by the event service and offline regressions.
// Whole-subject match. From libucode 2026.07.09 a pattern without the s flag is multi-line: ^ and $ also
// anchor at line breaks, so a match must cover the entire value for the value to be valid.
function whole(s, re) { let m = match(s, re); return m && m[0] === '' + s ? m : null; }
export const choices = [5, 10, 30, 60, 120, 0];
export function minutes(value) {
    if (value == null || value === '') return 10;
    if (!whole(''+value, /^(0|5|10|30|60|120)$/)) return null;
    return int(value);
};

// Sleep whole radios only after every enabled BSS has a known client count.
// An enabled station is an uplink even while reconnecting: never interrupt it.
export function inspect(radios, ifaces, runtime, counts) {
    let active=[], clients=0, pending=false, unknown=false, relay=false;
    for (let radio in radios) {
        if (radio.disabled == '1') continue;
        let aps=filter(ifaces, i=>i.device==radio.name && i.disabled!='1' && i.mode=='ap');
        if (!length(aps)) continue;
        push(active,radio.name);
        for (let i in ifaces) if (i.device==radio.name && i.disabled!='1' && i.mode=='sta') relay=true;
        let state=runtime?.[radio.name];
        if (!state || state.pending || state.up!==true) pending=true;
        for (let ap in aps) {
            let iface=filter(state?.interfaces || [], i=>i.section==ap.name)[0]?.ifname;
            let count=iface ? counts[iface] : null;
            if (type(count)!='int' || count<0) unknown=true;
            else clients+=count;
        }
    }
    // Pro uses one radio today; also preserve a relay on any other radio.
    for (let i in ifaces) if (i.mode=='sta' && i.disabled!='1' &&
        filter(radios,r=>r.name==i.device && r.disabled!='1')[0]) relay=true;
    return {radios:active,clients,reason:!length(active)?'off':relay?'relay':pending?'pending':unknown?'unknown':clients?'clients':'idle'};
};

export function deadline(previous, state, now, delay) {
    if (!delay || state.reason!='idle') return null;
    return previous ?? now+delay*60;
};

// Input power stays online at full charge, during charge limits and bypass.
// OTG/source mode supplies a peripheral; it is not external input power.
export function external_power(supplies, source) {
    if (source) return false;
    for (let supply in supplies)
        if (supply.type!='Battery' && supply.online=='1' && !match(supply.usb_type || '', /\[ACA\]/)) return true;
    return false;
};
