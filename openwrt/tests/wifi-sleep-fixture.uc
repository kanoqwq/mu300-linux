import * as fs from 'fs';
import * as uloop from 'uloop';
import { connect } from 'ubus';
uloop.init();
const bus=connect();
let clients={},up=true,pending=false,fail='',calls=[],bss,status_calls=0,client_reads=0;
function add_bss() {
    bss=bus.publish('hostapd.wlan0',{get_clients:{call:()=>{client_reads++;return {clients};}}});
}
add_bss();
const radio=bus.publish('network.wireless',{
    status:{call:()=>{status_calls++;return {radio0:{up,pending,interfaces:up?[{section:'ap',ifname:'wlan0'}]:[]}};}},
    down:{args:{device:''},call:req=>{push(calls,'down:'+req.args.device);if(fail=='down')req.error(1);else{up=false;bss.remove();bss=null;}return {};}},
    up:{args:{device:''},call:req=>{push(calls,'up:'+req.args.device);if(fail=='up')req.error(1);else{up=true;if(!bss)add_bss();}return {};}}
});
const control=bus.publish('fixture',{
    get:{call:()=>({clients,up,pending,calls,status_calls,client_reads})},
    set:{args:{clients:0,pending:false,fail:'',bss:true},call:req=>{
        let args=req.args;
        if(args.clients!=null){clients={};for(let n=0;n<args.clients;n++)clients['02:00:00:00:00:'+n]={};}
        if(args.pending!=null)pending=args.pending;
        if(args.fail!=null)fail=args.fail;
        if(args.bss===false && bss){bss.remove();bss=null;}
        if(args.bss===true && !bss)add_bss();
        bss?.notify(length(clients)?'assoc':'disassoc',{});
        return {ok:true};
    }}
});
uloop.run();
