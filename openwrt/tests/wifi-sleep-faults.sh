# Sourced after the real service and mock netifd/hostapd are ready.
check state idle
if ucode /policy/wifi-sleep daemon > "$base/duplicate" 2>&1; then exit 1; fi
grep -q 'already running' "$base/duplicate"
ubus call fixture set '{"fail":"down"}' >/dev/null
printf '1301 0' > "$base/root/proc/uptime";refresh
check sleeping false
check error sleep_failed
check ok true
ubus call unisoc.wifi-sleep set '{"minutes":0}' > "$base/saved-after-error"
[ "$(jsonfilter -i "$base/saved-after-error" -e '@.ok')" = true ]
check minutes 0
check sleeping false
ubus call fixture get '{}' > "$base/hw"
[ "$(jsonfilter -i "$base/hw" -e '@.up')" = true ]
ubus call fixture set '{"fail":""}' >/dev/null
ubus call unisoc.wifi-sleep set '{"minutes":5}' >/dev/null
printf '1602 0' > "$base/root/proc/uptime";refresh
check sleeping true
ubus call fixture set '{"fail":"up"}' >/dev/null
ubus call unisoc.wifi-sleep wake '{}' >/dev/null
check sleeping true
check error wake_failed
test -s "$base/run/sleep.json"
ubus call fixture set '{"fail":""}' >/dev/null
ubus call unisoc.wifi-sleep wake '{}' >/dev/null;sleep 1
check sleeping false
# A failed marker transaction cannot turn wireless off without a recovery record.
mkdir "$base/run/sleep.json.tmp"
printf '1903 0' > "$base/root/proc/uptime";refresh
check sleeping false
check error state_write_failed
rmdir "$base/run/sleep.json.tmp"
ubus call unisoc.wifi-sleep set '{"minutes":5}' >/dev/null
printf '2204 0' > "$base/root/proc/uptime";refresh
check sleeping true
# Enabling relay while sleeping wakes the owned radio before the uplink is used.
cat >> "$base/config/wireless" <<'EOF'
config wifi-iface uplink
 option device radio0
 option mode sta
 option ssid upstream
EOF
refresh
check sleeping false
check state relay
# Exercise the actual compatibility RPC script with real ucode and ubus.
printf 'mu300_sms_pool() { echo /tmp/wifi-test-sms; }\n' > "$base/pool.sh"
export MU300_DASH_BIN=/policy MU300_SMS_POOL_LIB="$base/pool.sh"
printf '{}' | sh /rpc/mu300dash call wifi_sleep_get > "$base/rpc-get"
[ "$(jsonfilter -i "$base/rpc-get" -e '@.minutes')" = 5 ]
printf '{"minutes":"30"}' | sh /rpc/mu300dash call wifi_sleep_set > "$base/rpc-set"
[ "$(jsonfilter -i "$base/rpc-set" -e '@.minutes')" = 30 ]
printf '{"minutes":"5;reboot"}' | sh /rpc/mu300dash call wifi_sleep_set > "$base/rpc-bad" || true
grep -q invalid_timeout "$base/rpc-bad"
check minutes 30
mkdir -p "$base/root/etc/mu300"
for model in f50 v50 f50pro; do
 printf '%s' "$model" > "$base/root/etc/mu300/model"
 ucode /policy/wifi-sleep get > "$base/unsupported"
 [ "$(jsonfilter -i "$base/unsupported" -e '@.supported')" = false ]
done
rm "$base/root/etc/mu300/model"
kill "$daemon";wait "$daemon";daemon=
echo 'PASS native faults: singleton, down/up failures, RAM transaction failure, relay enable, real RPC and USB-only gates'
