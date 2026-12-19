'use strict';
'require view';
'require dom';
'require mu300.common as M';

/* Security > Login protection: after the password (or an SSH key) a login also needs an NFC tap, a code from the NFC tag
 * or a code of an authenticator app (mu300-tap-login through mu300dash security_get/set/act; off by default).
 * Every value from the backend goes into E() inside an array: E() takes a lone string as HTML. */
return view.extend({
	load: function() { return L.resolveDefault(M.callSecurityGet(), {}); },

	render: function(st) {
		M.injectCss();
		this.root = E('div', { 'class': 'mud' });
		this.paint(st || {});
		return this.root;
	},

	reload: function() {
		var self = this;
		return L.resolveDefault(M.callSecurityGet(), {}).then(function(st) { self.paint(st || {}); return st; });
	},

	done: function(btn, r, okText) {
		M.busy(btn, false);
		if (!r || r.ok !== 1) {
			M.toast(_('Failed: %s').format(M.errText(r)), { type: 'error', timeout: 8000 });
			return false;
		}
		if (okText) M.toast(okText, { type: 'success' });
		return true;
	},

	set: function(btn, key, value) {
		var self = this;
		M.busy(btn, true);
		return M.callSecuritySet(key, String(value)).then(function(r) {
			self.done(btn, r, _('Saved'));
			return self.reload();
		});
	},

	/* enabling: the app's code in 2FA mode; otherwise a test tap, in the background (up to a minute) */
	act: function(btn, op, code) {
		var self = this;
		M.busy(btn, true);
		return M.callSecurityAct(op, code || '').then(function(r) {
			if (!self.done(btn, r, r && r.started ? _('Hold a phone to the device now (within a minute).') : _('Saved')))
				return self.reload();
			if (r.started) self.poll();
			return self.reload();
		});
	},

	poll: function() {
		var self = this, n = 0;
		var tick = function() {
			return L.resolveDefault(M.callSecurityGet(), {}).then(function(st) {
				if (st.job === 'running' && n++ < 45) { window.setTimeout(tick, 2000); return; }
				if (st.job === 'ok') M.toast(_('Enabled.'), { type: 'success' });
				else if (st.job === 'failed') M.toast(st.job_message ? _('Failed: %s').format(st.job_message) : _('Not enabled: no tap was seen.'), { type: 'error', timeout: 10000 });
				self.paint(st);
			});
		};
		window.setTimeout(tick, 2000);
	},

	totp: function(btn, op) {
		var self = this;
		M.busy(btn, true);
		return M.callSecurityAct(op, '').then(function(r) {
			if (!self.done(btn, r)) return;
			var uri = String(r.uri || ''), secret = (uri.match(/[?&]secret=([A-Z2-7]+)/) || [])[1] || '';
			var box = document.getElementById('mud-sec-totp-out');
			dom.content(box, [
				E('div', { 'class': 'mud-note' }, [ _('Add this to your authenticator app (Google Authenticator, Microsoft Authenticator, Aegis, 1Password, ...): open the link on the phone, or type the key by hand. Keep it secret: anyone who has it can make the codes.') ]),
				/* the QR from qrencode on the device: an SVG made of rects, put in as an image (never as markup) */
				r.svg ? E('img', { 'id': 'mud-sec-qr', 'alt': 'QR', 'style': 'width:220px;height:220px;background:#fff;padding:6px;border-radius:6px;margin:8px 0',
					'src': 'data:image/svg+xml;base64,' + btoa(unescape(encodeURIComponent(String(r.svg)))) }) : '',
				E('div', { 'style': 'font:600 18px ui-monospace,monospace;letter-spacing:.08em;margin:8px 0;word-break:break-all' }, [ secret.replace(/(.{4})/g, '$1 ').trim() ]),
				E('a', { 'href': uri }, [ _('Open in the authenticator app') ])
			]);
		});
	},

	paint: function(st) {
		var self = this;
		if (st.ok !== 1) {
			dom.content(this.root, [ E('section', { 'class': 'mud-card' }, [ E('h3', {}, _('Login protection')),
				E('div', { 'class': 'mud-note' }, [ _('Unavailable') + (st.error ? ': ' + M.errText(st) : '') ]) ]) ]);
			return;
		}
		var modes = [ [ 'totp', _('Authenticator app (2FA code)') ] ];
		if (st.nfc) modes.unshift([ 'tap', _('NFC tap') ], [ 'code', _('NFC code') ]);

		var card = E('section', { 'class': 'mud-card', 'id': 'mud-sec' }, [ E('h3', {}, _('Login protection')),
			E('div', { 'class': 'mud-note' }, [ _('After the password, a login can also ask for a phone held to the device (NFC tap), for a one-time code the phone reads from the NFC tag, or for the code of an authenticator app. Off by default. The serial console and adb never ask.') ]) ]);
		if (!st.nfc)
			card.appendChild(E('div', { 'class': 'mud-note' }, [ _('This device has no NFC tag: only the authenticator app.') ]));

		var mode = E('select', { 'id': 'mud-sec-mode' }, modes.map(function(m) {
			return E('option', { 'value': m[0], 'selected': st.mode === m[0] ? '' : null }, [ m[1] ]);
		}));
		mode.addEventListener('change', function() { self.set(mode, 'mode', mode.value); });
		var gated = !!st.ssh || st.web !== 'off';
		if (gated) mode.disabled = true;
		card.appendChild(E('div', { 'style': 'margin:10px 0' }, [ E('label', {}, [ _('Method') ]), ' ', mode ]));
		if (gated)
			card.appendChild(E('div', { 'class': 'mud-note' }, [ _('To change the method, turn the SSH and LuCI logins off first.') ]));

		if (st.mode === 'code') {
			var site = E('select', { 'id': 'mud-sec-site' }, [
				E('option', { 'value': 'external', 'selected': st.code_site !== 'local' ? '' : null }, [ _('on the internet (kaandikec.com)') ]),
				E('option', { 'value': 'local', 'selected': st.code_site === 'local' ? '' : null }, [ _('on this device (no internet needed)') ])
			]);
			site.addEventListener('change', function() { self.set(site, 'code_site', site.value); });
			card.appendChild(E('div', { 'style': 'margin:10px 0' }, [ E('label', {}, [ _('The phone shows the code') ]), ' ', site ]));
		}

		if (st.mode === 'totp') {
			var tb = E('button', { 'class': 'mud-btn', 'id': 'mud-sec-totp' }, [ st.totp ? _('Show the 2FA key') : _('Create the 2FA key') ]);
			tb.addEventListener('click', function() { self.totp(tb, st.totp ? 'totp_show' : 'totp_new'); });
			var row = [ tb ];
			if (st.totp) {
				var rb = E('button', { 'class': 'mud-btn warn', 'id': 'mud-sec-totp-renew' }, [ _('New 2FA key') ]);
				rb.addEventListener('click', function() {
					M.confirmBox(_('Make a new 2FA key?'), _('The app then needs the new key; codes of the old one stop working.'), { danger: true })
						.then(function(yes) { if (yes) self.totp(rb, 'totp_renew'); });
				});
				row.push(rb);
			}
			card.appendChild(E('div', { 'style': 'display:flex;gap:8px;flex-wrap:wrap;margin:10px 0' }, row));
			card.appendChild(E('div', { 'id': 'mud-sec-totp-out' }));
		}

		var code = E('input', { 'id': 'mud-sec-code', 'inputmode': 'numeric', 'maxlength': '6', 'placeholder': '123456', 'style': 'width:8ch' });
		var line = function(id, title, on, what) {
			var b = E('button', { 'class': 'mud-btn' + (on ? '' : ' warn'), 'id': 'mud-sec-' + id }, [ on ? _('Turn off') : _('Turn on') ]);
			b.addEventListener('click', function() {
				if (on) return self.act(b, 'disable_' + what);
				if (st.mode === 'totp' && !/^[0-9]{6}$/.test(code.value)) {
					M.toast(_('Type a current code of your authenticator app first.'), { type: 'error', timeout: 6000 });
					return;
				}
				return self.act(b, 'enable_' + what, st.mode === 'totp' ? code.value : '');
			});
			return E('div', { 'style': 'display:flex;gap:8px;align-items:center;margin:6px 0' }, [
				E('strong', { 'style': 'min-width:10em' }, [ title ]), E('span', {}, [ on ? _('on') : _('off') ]), b ]);
		};
		card.appendChild(E('h4', {}, [ _('Where it applies') ]));
		if (st.mode === 'totp' && (!st.ssh || st.web !== 'on'))
			card.appendChild(E('div', { 'style': 'margin:6px 0' }, [ E('label', {}, [ _('Code of the app, to turn on') ]), ' ', code ]));
		card.appendChild(line('ssh', _('SSH logins'), !!st.ssh, 'ssh'));
		card.appendChild(line('web', _('LuCI logins'), st.web !== 'off', 'web'));
		if (st.web === 'not-in-force' || st.web === 'ubus-open')
			card.appendChild(E('div', { 'class': 'mud-note', 'style': 'color:#c33' }, [ _('LuCI logins are on but not in force (a package upgrade replaced LuCI or rpcd files); it is put back within two minutes.') ]));
		if (st.job === 'running')
			card.appendChild(E('div', { 'class': 'mud-note' }, [ _('Hold a phone to the device now (within a minute).') ]));

		var cards = [ card ];
		/* the reset hole (mu300-reset): held 10 s, the settings go back to the release's; pressed 5 times, Android */
		if (st.reset_pin === 'on' || st.reset_pin === 'off') {
			var pinOn = st.reset_pin === 'on';
			var pb = E('button', { 'class': 'mud-btn' + (pinOn ? ' warn' : ''), 'id': 'mud-sec-pin' }, [ pinOn ? _('Turn off') : _('Turn on') ]);
			pb.addEventListener('click', function() { self.set(pb, 'reset_pin', pinOn ? 'off' : 'on'); });
			cards.push(E('section', { 'class': 'mud-card', 'id': 'mud-sec-reset' }, [ E('h3', {}, _('Reset pin')),
				E('div', { 'class': 'mud-note' }, [ _('Held 10 seconds with a pin: the settings go back to the release\'s (network, Wi-Fi, LuCI, the login protection; the password too), then the device restarts. Yours are kept aside: mu300-reset undo brings them back. Pressed 5 times: the device restarts into Android. Files, installed packages and the VPN settings stay.') ]),
				E('div', { 'style': 'display:flex;gap:8px;align-items:center;margin:6px 0' }, [
					E('strong', { 'style': 'min-width:10em' }, [ _('Reset pin') ]), E('span', {}, [ pinOn ? _('on') : _('off') ]), pb ]),
				E('div', { 'class': 'mud-note' }, [ _('Anyone holding the device can use the pin to get past the password and the login protection. Turn it off if that matters more than a way back in.') ])
			]));
		}
		dom.content(this.root, cards);
	},

	handleSaveApply: null, handleSave: null, handleReset: null
});
