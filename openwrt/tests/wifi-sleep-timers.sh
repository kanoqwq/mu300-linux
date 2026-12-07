#!/bin/sh
# Exercise the actual uloop deadline, without refresh requests at expiry.
set -eu
base=/tmp/wifi-sleep-timers
mkdir -p "$base/root/sys/class/power_supply/battery" "$base/root/proc/sys/kernel/random" "$base/config" "$base/run" "$base/policy" /var/run/ubus
printf Battery > "$base/root/sys/class/power_supply/battery/type"
printf timer-test > "$base/root/proc/sys/kernel/random/boot_id"
ln -s /proc/uptime "$base/root/proc/uptime"
cp /policy/wifi-sleep /policy/wifi-sleep.uc /policy/wifi-sleep-input.uc "$base/policy/"
# Speed up only this private test copy. Production keeps the full minute.
sed -i 's/now+delay\*60/now+delay*0.2/' "$base/policy/wifi-sleep.uc"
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
EOF
export WIFI_SLEEP_ROOT="$base/root" WIFI_SLEEP_CONFIG="$base/config" WIFI_SLEEP_RUN="$base/run"
ubusd > "$base/bus.log" 2>&1 & bus=$!
trap 'kill ${daemon:-} ${fixture:-} "$bus" 2>/dev/null || true' EXIT
sleep 1
ucode /tests/wifi-sleep-fixture.uc > "$base/fixture.log" 2>&1 & fixture=$!
sleep 1
ucode "$base/policy/wifi-sleep" daemon > "$base/daemon.log" 2>&1 & daemon=$!
check() {
 ubus -t 2 call unisoc.wifi-sleep get '{}' > "$base/status" || { cat "$base/daemon.log"; exit 1; }
 value=$(jsonfilter -i "$base/status" -e "@.$1")
 [ "$value" = "$2" ] || { cat "$base/status" "$base/daemon.log"; echo "$1 expected $2 got $value"; exit 1; }
}
wake() { ubus call unisoc.wifi-sleep wake '{}' >/dev/null; }
# Startup cancels before first arm; no subsequent bus event may be required.
sleep 3
check sleeping true
# Wake cancels the expired timer. The next deadline must still fire.
wake
sleep 3
check sleeping true
# Client arrival cancels an active deadline; departure must arm a working one.
wake
ubus call fixture set '{"clients":1}' >/dev/null
sleep 3
check sleeping false
check state clients
ubus call fixture set '{"clients":0}' >/dev/null
sleep 3
check sleeping true
# Explicit disable and re-enable must not reuse a cancelled callback.
ubus call unisoc.wifi-sleep set '{"minutes":0}' >/dev/null
sleep 3
check sleeping false
check minutes 0
ubus call unisoc.wifi-sleep set '{"minutes":5}' >/dev/null
sleep 3
check sleeping true
# Input power cancels; unplug starts a fresh, automatically expiring deadline.
mkdir -p "$base/root/sys/class/power_supply/usb"
printf USB > "$base/root/sys/class/power_supply/usb/type"
printf 1 > "$base/root/sys/class/power_supply/usb/online"
wake
ubus send unisoc.wifi-power '{}'
sleep 3
check sleeping false
check state power
printf 0 > "$base/root/sys/class/power_supply/usb/online"
ubus send unisoc.wifi-power '{}'
sleep 3
check sleeping true
cat "$base/daemon.log"
echo 'PASS real uloop expiry after startup, wake, clients, settings and power cancellation; no deadline refresh'
