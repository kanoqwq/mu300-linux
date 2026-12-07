import * as p from '/policy/wifi-sleep.uc';
import * as input from '/policy/wifi-sleep-input.uc';
function check(ok,message){if(!ok)die(message+'\n');}
check(p.minutes(null)==10 && p.minutes('')==10,'upgrade default');
for(let n in [0,5,10,30,60,120])check(p.minutes(''+n)==n,'supported choice');
for(let n in [-1,1,7,'5;reboot','abc',' 5',true,[],{}])check(p.minutes(n)==null,'reject invalid input');
let r=[{name:'radio0'}],aps=[{name:'ap',device:'radio0',mode:'ap'}];
let runtime={radio0:{up:true,pending:false,interfaces:[{section:'ap',ifname:'wlan0'}]}};
function inspect(counts){return p.inspect(r,aps,runtime,counts);}
check(inspect({wlan0:0}).reason=='idle','known zero');
check(inspect({wlan0:1}).reason=='clients','connected idle client stays awake');
check(inspect({}).reason=='unknown','unknown is not zero');
push(aps,{name:'guest',device:'radio0',mode:'ap'});
push(runtime.radio0.interfaces,{section:'guest',ifname:'wlan0-1'});
check(inspect({wlan0:0,'wlan0-1':1}).reason=='clients','guest client protects entire radio');
check(inspect({wlan0:0}).reason=='unknown','all BSS must be known');
push(aps,{name:'sta',device:'radio0',mode:'sta'});
check(inspect({wlan0:0,'wlan0-1':0}).reason=='relay','unassociated uplink protects radio');
aps[2].disabled='1';check(inspect({wlan0:0,'wlan0-1':0}).reason=='idle','disabled relay does not block');
runtime.radio0.pending=true;check(inspect({wlan0:0,'wlan0-1':0}).reason=='pending','netifd apply blocks sleep');
r[0].disabled='1';check(inspect({wlan0:0}).reason=='off','manual radio-off');
let idle={reason:'idle'},client={reason:'clients'};
check(p.deadline(null,idle,1000,10)==1600,'monotonic initial deadline');
check(p.deadline(1600,idle,1100,10)==1600,'unrelated events do not prolong idle');
check(p.deadline(1600,client,1100,10)==null,'client clears deadline');
check(p.deadline(1600,idle,1100,0)==null,'never sleeps when disabled');
for(let status in ['Charging','Full','Not charging'])
    check(p.external_power([{type:'USB',online:'1',status}],false),'external input stays awake at '+status);
check(!p.external_power([{type:'USB',online:'0',status:'Charging'}],false),'stale charging text is not input power');
check(!p.external_power([{type:'Battery',online:'1'}],false),'battery is not a charger');
check(!p.external_power([{type:'USB',online:'1',usb_type:'[ACA]'}],false),'OTG supply is not external input');
check(!p.external_power([{type:'USB',online:'1'}],true),'Type-C source is not a charger');
check(p.deadline(1600,{reason:'power'},1100,10)==null,'power cancels idle deadline');
for(let n=0;n<50000;n++) {
    let s=n%3?client:idle;
    check(p.deadline(null,s,n,5)==(s==idle?n+300:null),'sustained independent client transitions');
    check(p.external_power([{type:'Mains',online:n%2?'1':'0'}],false)==!!(n%2),'sustained charging transitions');
}
// All devices have a 64-bit input_event ABI. E5 accepts only a real power press.
let header='';for(let i=0;i<16;i++)header+='\x00';
check(input.key_press(header+'\x01\x00\x74\x00\x01\x00\x00\x00'),'power press');
check(!input.key_press(header+'\x01\x00\x72\x00\x01\x00\x00\x00'),'volume does not wake E5');
check(!input.key_press(header+'\x01\x00\x74\x00\x00\x00\x00\x00'),'release');
check(!input.key_press(header+'\x01\x00\x74\x00\x02\x00\x00\x00'),'repeat');
print('PASS pure Wi-Fi sleep choices, all BSS / relay / manual-off rules, 50000 transitions and power-only decoding\n');
