// mu300.util -- the small helpers shared by the on-device ucode daemons.
// mu300-modemd and mu300-sysd used to carry byte-identical copies of these;
// one canonical copy here, imported by both.
'use strict';

import * as uloop from 'uloop';
import { lstat } from 'fs';

function env(name, dflt) { let v = getenv(name); return (v != null && v != '') ? v : dflt; }
function exists(path) { return lstat(path) != null; }
function shq(s) { return "'" + replace('' + s, "'", "'\\''") + "'"; }
// a cancelled-or-new timer: uloop.timer objects are one-shot here; replace() cancels the old one first
function retimer(old, ms, cb) {
	if (old)
		old.cancel();
	return uloop.timer(ms, cb);
}

export { env, exists, shq, retimer };
