#!/bin/sh
# Disposable OpenWrt container only: real rpcd/ubus, fake owner transport.
set -eu
mkdir -p /usr/libexec/unisoc-modem /var/lock /var/run/ubus
cp /policy/sim-pin /policy/sim-pin.uc /usr/libexec/unisoc-modem/
cat > /usr/libexec/unisoc-modem/at <<'EOF'
#!/bin/sh
printf '%s:%s\n' "$MU300_SIM_SLOT" "$3" >> /tmp/pin-test-commands
[ ! -e /tmp/pin-delay ] || sleep 2
if [ "$3" = 'AT+CLCK="SC",2' ]; then
    printf '+CLCK: %s\nOK\n' "$(cat /tmp/pin-enabled)"
elif [ "$3" = 'AT+CLCK="SC",0,"1234"' ]; then
    echo 0 > /tmp/pin-enabled; echo OK
elif [ "$3" = 'AT+CPINR="SIM PIN"' ]; then
    printf '+CPINR: SIM PIN,2,3\nOK\n'
elif [ "$3" = 'AT+CPINR="SIM PUK"' ]; then
    printf '+CPINR: SIM PUK,10,10\nOK\n'
elif [ "$3" = 'AT+CPIN?' ]; then
    printf '+CPIN: %s\nOK\n' "$(cat /tmp/pin-state)"
else
    echo READY > /tmp/pin-state
    echo OK
fi
EOF
chmod 755 /usr/libexec/unisoc-modem/at
echo 'mu300_sms_pool() { echo /tmp/sms-fixture; }' > /tmp/sms-lib
export MU300_SMS_POOL_LIB=/tmp/sms-lib
echo 'SIM PIN' > /tmp/pin-state
echo 1 > /tmp/pin-enabled
ubusd >/tmp/pin-ubus.log 2>&1 &
bus=$!
for n in 1 2 3 4 5; do
    [ ! -S /var/run/ubus/ubus.sock ] || break
    sleep 1
done
rpcd >/tmp/pin-rpcd.log 2>&1 &
rpc=$!
trap 'kill "$rpc" "$bus" 2>/dev/null || true' EXIT INT TERM
for n in 1 2 3 4 5; do
    ubus list mu300dash 2>/dev/null | grep -q mu300dash && break
    sleep 1
done
ubus -t 10 call mu300dash sim_pin_get '{"slot":"0"}' > /tmp/pin-first
grep -q 'SIM PIN' /tmp/pin-first
grep -q '"remaining": 2' /tmp/pin-first
grep -q '"remaining": 10' /tmp/pin-first
ubus -t 10 call mu300dash sim_pin_get '{"slot":"1"}' > /tmp/pin-second
grep -q 'SIM PIN' /tmp/pin-second
grep -q '^1:AT+CPIN?' /tmp/pin-test-commands
ubus -t 10 call mu300dash sim_pin_unlock '{"slot":"1","kind":"SIM PIN","pin":"1234"}' > /tmp/pin-unlock
grep -q READY /tmp/pin-unlock
grep -q '^1:AT+CPIN="1234"' /tmp/pin-test-commands
ubus -t 10 call mu300dash sim_pin_set '{"slot":"1","enabled":false,"pin":"1234"}' > /tmp/pin-disable
grep -q '"ok": 1' /tmp/pin-disable
grep -q '^1:AT+CLCK="SC",0,"1234"' /tmp/pin-test-commands
ubus -t 10 call mu300dash sim_pin_change '{"slot":"1","pin":"1234","new_pin":"5678"}' > /tmp/pin-change
grep -q '"ok": 1' /tmp/pin-change
grep -q '^1:AT+CPWD="SC","1234","5678"' /tmp/pin-test-commands
[ ! -e /tmp/unisoc-modem/at-history ]
# A transport delay overlaps two callers; only one acquires the PIN lock.
touch /tmp/pin-delay
(echo '{"slot":"0"}' | ucode /policy/sim-pin sim_pin_get > /tmp/pin-parallel) &
first=$!
sleep 1
echo '{"slot":"0"}' | ucode /policy/sim-pin sim_pin_get > /tmp/pin-busy
grep -q '"ok": 0' /tmp/pin-busy
wait "$first"
rm /tmp/pin-delay
echo '{"slot":"0"}' | ucode /policy/sim-pin sim_pin_get > /tmp/pin-restored
grep -q READY /tmp/pin-restored
echo 'SIM PIN real RPC: stack selection, unlock, no history, concurrency and lock release passed'
