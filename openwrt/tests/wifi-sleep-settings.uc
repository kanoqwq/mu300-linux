// Execute E5's actual shared settings factory and choice/save contract.
import * as fs from 'fs';
let source=replace(fs.readfile('/screen/settings.uc'),'/usr/share/e5-infoscreen/updates.uc','/screen/updates.uc');
let current=10, calls=[];
const ctx={
    uci:()=>({get:()=>null}),
    run:()=>1,
    sh_json:cmd=>{
        push(calls,cmd);
        let m=match(cmd,/wifi-sleep set (0|5|10|30|60|120)$/);
        if(m)current=int(m[1]);
        return {ok:true,supported:true,minutes:current};
    }
};
let factory=loadstring(source), categories=factory()(ctx);
let category=filter(categories,c=>c.id=='wifi_sleep')[0];
if(!category || category.label.zh!='Wi-Fi 休眠')die('missing screen settings entry');
let item=category.items()[0];
if(item.type!='choice' || item.value!='10' || length(item.options)!=6)die('invalid default/options');
if(index(item.note.zh,'电源键')<0)die('missing E5 power-key-only hint');
for(let n in ['5','10','30','60','120','0']) {
    if(category.set('minutes',n)!=null || category.items()[0].value!=n)die('screen shared set/readback failed');
}
let before=length(calls);
if(!category.set('minutes','5;reboot') || length(calls)!=before)die('invalid screen choice executed');
print('PASS E5 actual settings factory, six choices, shared backend readback and injection rejection\n');
