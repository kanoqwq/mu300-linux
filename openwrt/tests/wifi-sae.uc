import { configure, strip_psk_sha256 } from '../hostapd-unisoc.uc';

function check(c, module, pmf, pwe, enabled, groups) {
	configure(c, module);
	if (c.ieee80211w != pmf || c.sae_pwe != pwe || c.unisoc_sae != enabled || c.sae_groups != groups)
		die('Unisoc SAE policy mismatch: ' + sprintf('%J', c));
	if (enabled && (c.rsn_override != 0 || c.rsn_override_pairwise != null || c.rsn_override_key_mgmt != null))
		die('Unsupported RSN Override must not be advertised');
}
const native = '/sys/module/sprd_wlan_combo';
check({auth_type: 'sae', ieee80211w: 0}, native, 2, 0, 1, '19');
check({auth_type: 'sae', ieee80211w: 1}, native, 2, 0, 1, '19');
check({auth_type: 'sae'}, native, 2, 0, 1, '19');
check({auth_type: 'psk-sae', ieee80211w: 0}, native, 1, 0, 1, '19');
check({auth_type: 'psk-sae', rsn_override: 1, rsn_override_pairwise: 'GCMP-256'}, native, 1, 0, 1, '19');
check({auth_type: 'psk-sae', ieee80211w: 2, sae_pwe: 1, sae_groups: '19 20'}, native, 2, 1, 1, '19 20');
check({auth_type: 'psk', ieee80211w: 0}, native, 0, null, null, null);
check({auth_type: 'sae', ieee80211w: 0}, '/sys/module/mt76', 2, null, null, null);
check({auth_type: 'psk-sae', ieee80211w: 0}, null, 1, null, null, null);
for (let tc in [
	['sae', 'SAE', 'SAE'],
	['psk-sae', 'SAE WPA-PSK WPA-PSK-SHA256', 'SAE WPA-PSK'],
	['psk', 'WPA-PSK WPA-PSK-SHA256', 'WPA-PSK'],
	['psk', 'WPA-PSK', 'WPA-PSK']]) {
	let c = {auth_type: tc[0], ieee80211w: 1, wpa_key_mgmt: tc[1]};
	let exp = tc[2];
	configure(c, native);
	strip_psk_sha256(c);
	if (c.wpa_key_mgmt != exp)
		die('PSK-SHA256 strip mismatch: ' + sprintf('%J', c));
}
let other = {auth_type: 'psk', ieee80211w: 1, wpa_key_mgmt: 'WPA-PSK WPA-PSK-SHA256'};
configure(other, '/sys/module/mt76');
strip_psk_sha256(other);
if (other.wpa_key_mgmt != 'WPA-PSK WPA-PSK-SHA256')
	die('non-Unisoc AKM must be unchanged');
print('PASS: actual ucode SAE/PMF generation policy + PSK-SHA256 strip\n');
