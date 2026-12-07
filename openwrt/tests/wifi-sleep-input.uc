import * as fs from 'fs';
import * as uloop from 'uloop';
import * as input from '/policy/wifi-sleep-input.uc';
uloop.init();
const root='/tmp/input-fixture';
let presses=0;
const listener=input.attach({listener:()=>({})},()=>presses++,root);
if(!listener.ready())die('power-key input was not registered\n');
let event='';for(let i=0;i<16;i++)event+='\x00';event+='\x01\x00\x74\x00\x01\x00\x00\x00';
let writer=fs.open(root+'/dev/input/event0','w');
const write=uloop.timer(20,()=>{writer.write(event);writer.flush();});
const again=uloop.timer(60,()=>{writer.write(event);writer.flush();});
const finish=uloop.timer(120,()=>{
    print('presses ',presses,' inputs ',keys(listener.inputs),'\n');if(presses!=2)die('real epoll / nonblocking input press not dispatched\n');
    print('PASS real evdev-style FIFO descriptor readiness without grabbing or polling\n');
    uloop.end();
});
uloop.run();
