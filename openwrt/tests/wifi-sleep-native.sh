#!/bin/sh
set -eu
base=/tmp/wifi-sleep-test
mkdir -p "$base/root/sys/class/power_supply/battery" "$base/root/proc/sys/kernel/random" "$base/config" "$base/run" /var/run/ubus
printf Battery > "$base/root/sys/class/power_supply/battery/type"
printf boot-test > "$base/root/proc/sys/kernel/random/boot_id"
printf '1000 0' > "$base/root/proc/uptime"
cat > "$base/config/unisoc_modem" <<'EOF'
config core main
 option wifi_sleep_minutes 5
EOF
cat > "$base/config/wireless" <<'EOF'
config wifi-device radio0
 option type mac80211
config wifi-iface ap
 option device radio0
 option mode ap
 option ssid preserved-name
 option key preserved-password
EOF
export WIFI_SLEEP_ROOT="$base/root" WIFI_SLEEP_CONFIG="$base/config" WIFI_SLEEP_RUN="$base/run"
ubusd > "$base/bus.log" 2>&1 & bus=$!
trap 'kill ${daemon:-} ${fixture:-} "$bus" 2>/dev/null || true' EXIT
sleep 1
ucode /tests/wifi-sleep-fixture.uc > "$base/fixture.log" 2>&1 & fixture=$!
sleep 1
start() { ucode /policy/wifi-sleep daemon > "$base/daemon.log" 2>&1 & daemon=$!; sleep 1; }
check() {
 ubus -t 2 call unisoc.wifi-sleep get '{}' > "$base/status" || { cat "$base/daemon.log" "$base/fixture.log";exit 1; }
 value=$(jsonfilter -i "$base/status" -e "@.$1")
 [ "$value" = "$2" ] || { cat "$base/status" "$base/daemon.log" "$base/fixture.log";echo "$1 expected $2 got $value";exit 1; }
}
refresh() { ubus call unisoc.wifi-sleep refresh '{}' >/dev/null;sleep 1; }
start
if [ "${WIFI_SLEEP_TEST_CASE:-}" = wake-events ]; then . /tests/wifi-sleep-wake-events.sh; exit 0; fi
if [ "${WIFI_SLEEP_TEST_CASE:-}" = faults ]; then . /tests/wifi-sleep-faults.sh; exit 0; fi
if [ "${WIFI_SLEEP_TEST_CASE:-}" = stress ]; then . /tests/wifi-sleep-stress.sh; exit 0; fi
if [ "${WIFI_SLEEP_TEST_CASE:-}" = power ]; then . /tests/wifi-sleep-power.sh; exit 0; fi
check state idle
check remaining 300
ubus call fixture set '{"clients":1}' >/dev/null;sleep 1
check state clients
# No new sample: sustained client presence has no timer capable of disconnecting it.
printf '2000 0' > "$base/root/proc/uptime";refresh
check state clients
ubus call fixture set '{"clients":0}' >/dev/null;sleep 1
check state idle
printf '2301 0' > "$base/root/proc/uptime";refresh
check sleeping true
grep -q preserved-password "$base/config/wireless"
! grep -q disabled "$base/config/wireless"
test -s "$base/run/sleep.json"
ubus send unisoc.wifi-wake '{}';sleep 1
check sleeping false
check state idle
# Only automatically sleeping APs may wake. A manual off remains off.
printf '2602 0' > "$base/root/proc/uptime";refresh
check sleeping true
printf " option disabled 1\n" >> "$base/config/wireless"
ubus send unisoc.wifi-wake '{}';sleep 1
check sleeping false
check state off
ubus call fixture get '{}' > "$base/hw"
[ "$(jsonfilter -i "$base/hw" -e '@.up')" = false ]
sed -i '/option disabled/d' "$base/config/wireless"
ubus call network.wireless up '{"device":"radio0"}' >/dev/null;refresh
# Configured relay blocks sleep even before association.
cat >> "$base/config/wireless" <<'EOF'
config wifi-iface uplink
 option device radio0
 option mode sta
 option ssid upstream
EOF
refresh;check state relay
printf '9000 0' > "$base/root/proc/uptime";refresh
check sleeping false
sed -i '/config wifi-iface uplink/,$d' "$base/config/wireless"
refresh
# Missing hostapd and a failing count cannot be interpreted as zero clients.
ubus call fixture set '{"bss":false}' >/dev/null;sleep 1
check state unknown
printf '10000 0' > "$base/root/proc/uptime";refresh
check sleeping false
ubus call fixture set '{"bss":true}' >/dev/null;sleep 1
check state idle
# Invalid RPC never changes settings, disabling sleep wakes an owned AP.
ubus call unisoc.wifi-sleep set '{"minutes":7}' > "$base/invalid"
grep -q invalid_timeout "$base/invalid"
printf '10301 0' > "$base/root/proc/uptime";refresh
check sleeping true
ubus call unisoc.wifi-sleep set '{"minutes":0}' > "$base/set";sleep 1
check sleeping false
check minutes 0
# Restart recovery is exercised with a real owned radio-down marker.
ubus call unisoc.wifi-sleep set '{"minutes":5}' >/dev/null
printf '10602 0' > "$base/root/proc/uptime";refresh
check sleeping true
kill -9 "$daemon";wait "$daemon" 2>/dev/null || true
start
check sleeping false
ubus call fixture get '{}' > "$base/hw"
[ "$(jsonfilter -i "$base/hw" -e '@.up')" = true ]
# Every supported choice and same-service concurrent calls are serialized.
for n in 5 10 30 60 120 0; do
 ubus call unisoc.wifi-sleep set "{\"minutes\":$n}" >/dev/null
 check minutes "$n"
done
for n in 1 2 3 4 5 6 7 8; do ubus call unisoc.wifi-sleep wake '{}' >/dev/null & done
sleep 1
check sleeping false
kill "$daemon";wait "$daemon";daemon=
cat "$base/daemon.log"
echo 'PASS native Wi-Fi sleep: real ubus RPC/subscriptions, deadline, manual-off, relay, unknown, restart and concurrent wake'
