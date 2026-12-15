import * as c from 'traffic-core';
let checks=0;
function check(v,s){if(!v)die('FAIL '+s+'\n');checks++;}
function stamp(y,m,d){return timelocal({year:y,mon:m,mday:d,hour:12,min:0,sec:0,isdst:-1});}
function sample(n){return {rx:n*10,tx:n,boot:'A',ifindex:3,device:'cell0'};}
let start=stamp(2026,1,1),db=c.fresh(start);
c.advance(db,sample(0),start);
for(let d=1;d<=100;d++)c.advance(db,sample(d),stamp(2026,1,1+d));
let kept=sort(keys(db.days));
check(length(kept)==93 && kept[0]=='2026-01-09' && kept[92]=='2026-04-11','93 newest days');
check(db.days['2026-04-11'].rx==10 && db.days['2026-04-11'].tx==1,'newest day intact');
let total=0;for(let m,v in db.months)total+=v.rx;
check(length(keys(db.months))==4 && total==1000,'monthly totals retain pruned days');
db=json(sprintf('%J',db));c.advance(db,sample(101),stamp(2026,4,12));
check(length(keys(db.days))==93 && db.days['2026-04-12'].rx==10,'checkpoint restore after pruning');
db=c.fresh(start);c.advance(db,sample(0),start);
for(let m=1;m<=30;m++)c.advance(db,sample(m),stamp(2026,1+m,1));
kept=sort(keys(db.months));
check(length(kept)==24 && kept[0]=='2026-08' && kept[23]=='2028-07','24 newest months');
let other=c.fresh(start);c.advance(other,sample(0),start);
check(length(keys(other.days))<=1 && length(keys(db.months))==24,'independent SIM ledger');
printf('traffic retention: %d checks passed\n',checks);
