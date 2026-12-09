#!/bin/sh
# Sourced with private ubusd, the real daemon and mock netifd/hostapd.
set -eu
count_up() { ubus call fixture get '{}' | jsonfilter -e '@.calls[*]' | grep -c '^up:radio0$' || true; }
burst() {
 ucode -e 'import {connect} from "ubus"; let b=connect(); for(let n=0;n<24;n++) {b.event("unisoc.wifi-wake",{source:n%2?"unlock":"screen"}); b.event("u30pro.panel.request",{request:"wifi_wake"});}'
}
printf '1301 0' > "$base/root/proc/uptime"; refresh; check sleeping true
before=$(count_up); burst; sleep 1
check sleeping false; check state idle
[ "$(count_up)" = "$((before+1))" ]
ubus call fixture get '{}' > "$base/before-awake"
for n in 1 2 3 4 5; do burst; done
sleep 1
ubus call fixture get '{}' > "$base/after-awake"
for key in status_calls client_reads; do
 prior=$(jsonfilter -i "$base/before-awake" -e "@.$key")
 after=$(jsonfilter -i "$base/after-awake" -e "@.$key")
 [ "$after" -le "$((prior+5))" ]
done
[ "$(count_up)" = "$((before+1))" ]

# A notification just before expiry must cancel that deadline immediately,
# even before the coalesced callback. The original key idle reset is preserved.
printf '1602 0' > "$base/root/proc/uptime"
burst; refresh; check sleeping false; check remaining 300
[ "$(count_up)" = "$((before+1))" ]

printf '1903 0' > "$base/root/proc/uptime"; refresh; check sleeping true
ubus call fixture set '{"fail":"up"}' >/dev/null
before=$(count_up); burst; sleep 1
check sleeping true; check error wake_failed
[ "$(count_up)" = "$((before+1))" ]
ubus call fixture set '{"fail":""}' >/dev/null
burst; sleep 1; check sleeping false
[ "$(count_up)" = "$((before+2))" ]

printf '2204 0' > "$base/root/proc/uptime"; refresh; check sleeping true
printf " option disabled 1\n" >> "$base/config/wireless"
before=$(count_up); burst; sleep 1
check sleeping false; check state off
[ "$(count_up)" = "$before" ]
kill "$daemon"; wait "$daemon"; daemon=
echo 'PASS coalesced screen/unlock/panel events: one netifd up per burst, idle-deadline wake wins, failed-up retry and manual-off protection'
