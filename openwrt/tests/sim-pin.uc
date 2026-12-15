import { handle } from 'sim-pin';
let checks=0;
function check(v,s){if(!v)die('FAIL '+s+'\n');checks++;}
let sent=[],replies=[],lock_reply='+CLCK: 1\nOK\n';
function at(cmd){push(sent,cmd);return cmd=='AT+CLCK="SC",2'?lock_reply:shift(replies);}
function run(method,args,responses){sent=[];replies=responses;return handle(method,args,at);}
for(let slot in ['0','1']) {
 let r=run('sim_pin_get',{slot:slot},['+CPIN: SIM PIN\r\nOK\r\n']);
 check(r.ok && r.state=='SIM PIN' && length(sent)==4,'explicit stack '+slot);
}
let counters=run('sim_pin_get',{slot:'0'},['+CPIN: SIM PIN\nOK\n','+CPINR: SIM PIN,2,3\nOK\n','+CPINR: "SIM PUK",10,10\nOK\n']);
check(counters.retries.pin.remaining==2 && counters.retries.pin.total==3,'actual PIN retries');
check(counters.retries.puk.remaining==10 && counters.retries.puk.total==10,'actual PUK retries');
check(sent[2]=='AT+CPINR="SIM PIN"' && sent[3]=='AT+CPINR="SIM PUK"','fixed retry queries');
counters=run('sim_pin_get',{slot:'1'},['+CPIN: SIM PUK\nOK\n','+CPINR: SIM PIN,0,3\nOK\n','+CPINR: SIM PUK,7\nOK\n']);
check(counters.retries.pin.remaining==0 && counters.retries.puk.remaining==7 && counters.retries.puk.total==null,'zero and optional total');
counters=run('sim_pin_get',{slot:'1'},['+CPIN: READY\nOK\n','ERROR\n','+CPINR: OTHER,3,3\nOK\n']);
check(counters.ok && counters.retries.pin==null && counters.retries.puk==null,'unsupported counts remain unknown');
for(let value in ['READY','SIM PUK','SIM PIN2','SIM PUK2'])
 check(run('sim_pin_get',{slot:'0'},['+CPIN: '+value+'\nOK\n']).state==value,'state '+value);
check(!run('sim_pin_get',{slot:'2'},[]).ok && !length(sent),'invalid slot no AT');
check(!run('sim_pin_unlock',{slot:'0',kind:'SIM PIN',pin:'123;AT'},[]).ok && !length(sent),'injection rejected');
for(let pin in ['123','123456789','１２３４','1234\n'])
 check(!run('sim_pin_unlock',{slot:'0',kind:'SIM PIN',pin:pin},[]).ok && !length(sent),'PIN length/ASCII');
check(!run('sim_pin_unlock',{slot:'0',kind:'SIM PUK',pin:'1234567',new_pin:'1234'},[]).ok && !length(sent),'exact PUK length');
check(!run('sim_pin_unlock',{slot:'0',kind:'SIM PUK',pin:'12345678',new_pin:'123'},[]).ok && !length(sent),'new PIN validation');
let args={slot:'0',kind:'SIM PIN',pin:'1234'};
let r=run('sim_pin_unlock',args,['+CPIN: SIM PIN\nOK\n','AT+CPIN="1234"\nOK\n','+CPIN: READY\nOK\n']);
check(r.ok && r.state=='READY' && sent[1]=='AT+CPIN="1234"','PIN success and refreshed state');
check(!match(sprintf('%J',r),/1234/),'no credentials in reply');
r=run('sim_pin_unlock',{slot:'1',kind:'SIM PUK',pin:'12345678',new_pin:'5678'},['+CPIN: SIM PUK\nOK\n','OK\n','+CPIN: READY\nOK\n']);
check(r.ok && sent[1]=='AT+CPIN="12345678","5678"','PUK with new PIN');
r=run('sim_pin_unlock',args,['+CPIN: READY\nOK\n']);
check(!r.ok && length(sent)==1,'stale state never submits code');
r=run('sim_pin_unlock',args,['+CPIN: SIM PIN\nOK\n','AT+CPIN="1234"\n+CME ERROR: 16\n']);
check(!r.ok && r.error=='CME 16' && !match(sprintf('%J',r),/1234/),'wrong PIN redacted, no retry');
r=run('sim_pin_unlock',args,['+CME ERROR: 10\n']);
check(!r.ok && length(sent)==1,'missing SIM no write');
for(let i=0;i<1000;i++)check(run('sim_pin_get',{slot:'1'},['+CPIN: READY\nOK\n']).state=='READY','repeat');
let config={slot:'1',enabled:true,pin:'1234'};
check(run('sim_pin_set',config,['+CPIN: READY\nOK\n','OK\n']).ok && sent[1]=='AT+CLCK="SC",1,"1234"','enable PIN');
config.enabled=false;
check(run('sim_pin_set',config,['+CPIN: READY\nOK\n','OK\n']).ok && sent[1]=='AT+CLCK="SC",0,"1234"','disable PIN');
config.enabled='false';check(!run('sim_pin_set',config,[]).ok && !length(sent),'strict bool');
check(!run('sim_pin_set',{slot:'1',enabled:true,pin:'12;4'},[]).ok && !length(sent),'no PIN injection');
check(!run('sim_pin_change',{slot:'1',pin:'1234',new_pin:'12'},[]).ok && !length(sent),'new PIN validation');
check(!run('sim_pin_change',{slot:'1',pin:'1234',new_pin:'5678'},['+CPIN: SIM PUK\nOK\n']).ok && length(sent)==1,'unlock first');
let changed=run('sim_pin_change',{slot:'1',pin:'1234',new_pin:'5678'},['+CPIN: READY\nOK\n','AT+CPWD="SC","1234","5678"\nOK\n']);
check(changed.ok && sent[1]=='AT+CPWD="SC","1234","5678"' && !match(sprintf('%J',changed),/1234|5678/),'change PIN without echo');
check(!run('sim_pin_set',{slot:'1',enabled:true,pin:'1234'},['+CPIN: READY\nOK\n','+CME ERROR: 16\n']).ok && length(sent)==2,'wrong PIN no retry');
lock_reply='+CLCK: 0\nOK\n';check(run('sim_pin_get',{slot:'0'},['+CPIN: READY\nOK\n']).enabled===false,'disabled facility readback');
lock_reply='ERROR\n';check(run('sim_pin_get',{slot:'0'},['+CPIN: READY\nOK\n']).enabled==null,'unknown facility never guessed');
printf('sim PIN: %d checks passed\n',checks);
