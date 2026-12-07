// Production projection, including independent warning/cutoff thresholds.
import * as a from '/policy/traffic-alert.uc';
let count=0;
function check(v) { assert(v);count++; }
let s={slot:0,clock_ok:true,cycle_used:11e9,monthly_limit:10e9,today_used:2e9,
    daily_limit:3e9,cycle_start:'2026-12-01',cycle_end:'2027-01-01'};
const now=1796601600;
let p=a.project(s,{}, {},{},0,now);
check(p.available && p.notice.kind=='notice' && p.notice.cutoff_enabled===false);
p=a.project(s,{enabled:true,limit_gb:12},{},{},0,now);
check(p.notice.kind=='notice' && p.notice.cutoff_enabled && p.notice.cutoff_limit==12e9);
check(p.notice.key!=a.project(s,{}, {},{},0,now).notice.key);
let q={enabled:true,limit_gb:10}, r={active_slot:0,blocked:true}, w={up:false,pending:false,autostart:false};
check(a.project(s,q,r,w,0,now).notice.kind=='cutoff');
for(let bad in [{up:true,pending:false,autostart:false},{up:false,pending:true,autostart:false},{up:false,pending:false,autostart:true},{}])
    check(a.project(s,q,r,bad,0,now).notice.kind=='pending');
check(a.project(s,q,{active_slot:1,blocked:true},w,0,now).notice.kind=='pending');
check(a.project(s,q,{active_slot:0,blocked:true,error:'failed'},w,0,now).notice.kind=='pending');
check(!a.project(s,q,r,w,1,now).available);
s.slot=1;
check(a.project(s,q,{active_slot:1,blocked:true},w,1,now).notice.slot===1);
s.clock_ok=false;check(!a.project(s,q,r,w,1,now).available);s.clock_ok=true;
s.cycle_used=0;s.today_used=3e9;
check(a.project(s,{}, {},{},1,now).notice.daily);
let day=a.project(s,{}, {},{},1,now).notice.key;
check(day!=a.project(s,{}, {},{},1,now+86400).notice.key);
s.today_used=0;check(a.project(s,{}, {},{},1,now).notice===null);
s.mapping_error='ambiguous';check(!a.project(s,{}, {},{},1,now).available);delete s.mapping_error;
for(let v in [-1,'200000',null]) {s.cycle_used=v;check(!a.project(s,{}, {},{},1,now).available);}
s.cycle_used=11e9;s.today_used=1e9;
let stable=a.project(s,{}, {},{},1,now).notice.key;
for(let i=0;i<12000;i++) {
    s.cycle_used=11e9+i;
    check(a.project(s,{}, {},{},1,now).notice.key==stable);
}
printf('PASS %d projection/threshold/slot/fault/endurance assertions\n',count);
