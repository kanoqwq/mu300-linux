// Firmware-SME configuration shared by the OpenWrt ucode AP generator.
export function configure(config, module) {
	if (!(config.auth_type in [ 'sae', 'psk-sae', 'psk' ]))
		return;
	if (config.auth_type == 'sae')
		config.ieee80211w = 2;
	else if (config.auth_type == 'psk-sae' && !config.ieee80211w)
		config.ieee80211w = 1;
	if (module != '/sys/module/sprd_wlan_combo')
		return;
	config.unisoc_ap = 1;
	if (config.auth_type == 'psk')
		return;
	config.unisoc_sae = 1;
	config.sae_pwe ??= 0;
	// Firmware SAE offload supports group 19 only (hostapd gate);
	// explicit user sae_groups are preserved and rejected there if unsupported.
	config.sae_groups ??= '19';
	// This legacy SME does not report the RSN Selection extension in its
	// association event. Advertising RSN Override then breaks message 2/4.
	config.rsn_override = 0;
	config.rsn_override_pairwise = null;
	config.rsn_override_key_mgmt = null;
	config.rsn_override_mfp = null;
};

// SC2355 firmware AP-SME fails joins when WPA-PSK-SHA256 is advertised
// (U30 Air device-tested, dikeckaan PR #237). Strip it on this path;
// SAE/WPA-PSK remain. Called after iface.wpa_key_mgmt().
export function strip_psk_sha256(config) {
	if (!config.unisoc_ap)
		return;
	for (let field in [ 'wpa_key_mgmt', 'rsn_override_key_mgmt' ]) {
		if (!config[field])
			continue;
		let kept = [];
		for (let akm in split(config[field], ' '))
			if (akm && akm != 'WPA-PSK-SHA256')
				push(kept, akm);
		config[field] = join(' ', kept);
	}
};
