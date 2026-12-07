# Real power hotplug hooks -> ubus -> production daemon, in the test container.
mkdir -p "$base/root/sys/class/power_supply/usb" "$base/root/sys/class/typec/port0"
printf USB > "$base/root/sys/class/power_supply/usb/type"
printf 0 > "$base/root/sys/class/power_supply/usb/online"
printf '[sink] source' > "$base/root/sys/class/typec/port0/power_role"
power_event() { ACTION=change sh "/hooks/$1/90-unisoc-wifi-sleep"; sleep 1; }
check state idle
# Charging at the idle deadline prevents radio-down, including full/paused input.
printf 1 > "$base/root/sys/class/power_supply/usb/online"
printf '1301 0' > "$base/root/proc/uptime"
power_event power_supply
check state power;check sleeping false
printf '10000 0' > "$base/root/proc/uptime";refresh
check state power;grep -Eq '"remaining":[[:space:]]*null' "$base/status";check sleeping false
# Fuel-gauge notifications with the same input state must not re-query Wi-Fi.
before=$(ubus call fixture get '{}' | jsonfilter -e '@.status_calls')
for n in $(seq 1 50); do ACTION=change sh /hooks/power_supply/90-unisoc-wifi-sleep; done
sleep 1
after=$(ubus call fixture get '{}' | jsonfilter -e '@.status_calls')
[ "$before" = "$after" ]
# Unplug starts a full new interval; unrelated power events cannot extend it.
printf 0 > "$base/root/sys/class/power_supply/usb/online"
power_event power_supply
check state idle;check remaining 300
printf '10299 0' > "$base/root/proc/uptime";power_event power_supply;refresh
check sleeping false;check remaining 1
printf '10300 0' > "$base/root/proc/uptime";refresh
check sleeping true
# Connecting input power wakes only our owned sleep and keeps it awake.
printf 1 > "$base/root/sys/class/power_supply/usb/online";power_event power_supply
check sleeping false;check state power
test ! -e "$base/run/sleep.json"
# A user's manual off stays off through unplug/plug.
printf ' option disabled 1\n' >> "$base/config/wireless"
ubus call network.wireless down '{"device":"radio0"}' >/dev/null
ubus call unisoc.wifi-sleep manual '{}' >/dev/null
printf 0 > "$base/root/sys/class/power_supply/usb/online";power_event power_supply
printf 1 > "$base/root/sys/class/power_supply/usb/online";power_event power_supply
check state off;check sleeping false
[ "$(ubus call fixture get '{}' | jsonfilter -e '@.up')" = false ]
sed -i '/option disabled/d' "$base/config/wireless"
ubus call network.wireless up '{"device":"radio0"}' >/dev/null;refresh
# OTG/source mode is battery-powered even if a supply reports VBUS online.
printf '[source] sink' > "$base/root/sys/class/typec/port0/power_role"
power_event extcon
check state idle;check remaining 300
printf '10600 0' > "$base/root/proc/uptime";refresh
check sleeping true
printf '[sink] source' > "$base/root/sys/class/typec/port0/power_role"
power_event extcon
check sleeping false;check state power
# Cold restart with input power must never start an idle countdown.
kill -9 "$daemon";wait "$daemon" 2>/dev/null || true
start;check state power;grep -Eq '"remaining":[[:space:]]*null' "$base/status";check sleeping false
grep -q preserved-password "$base/config/wireless"
kill "$daemon";wait "$daemon";daemon=
echo 'PASS charging, deadline race, no repeated Wi-Fi queries, unplug timer, owned wake, manual-off, OTG and cold start'
