/* PR #211: emit only a finite verdict, never any service response content. */
'use strict';
import * as fs from 'fs';
// Whole-subject match. From libucode 2026.07.09 a pattern without the s flag is multi-line: ^ and $ also
// anchor at line breaks, so a match must cover the entire value for the value to be valid.
function whole(s, re) { let m = match(s, re); return m && m[0] === '' + s ? m : null; }
let rule = getenv('MU300_FORWARD_EXPECT') || '';
let valid = whole(rule, /^[A-Za-z_][A-Za-z0-9_]{0,63}=(-?[0-9]{1,16}|[a-z]{1,16})$/);
let verdict = 'none';
try {
    let raw = fs.readfile(ARGV[0]);
    if (valid && raw != null && length(raw) <= 4096) {
        let data = json(raw);
        let sep = index(rule, '=');
        let key = substr(rule, 0, sep), wanted = substr(rule, sep + 1);
        if (type(data) == 'object' && key in data) {
            let value = data[key];
            if (type(value) in ['string', 'int', 'double', 'bool'] || value == null)
                verdict = (type(value) == 'string' ? value : sprintf('%J', value)) == wanted ? 'ok' : 'differs';
        }
    }
} catch (e) {}
print(verdict, '\n');
