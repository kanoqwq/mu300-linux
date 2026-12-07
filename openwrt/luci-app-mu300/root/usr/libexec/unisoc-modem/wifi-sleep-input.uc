// E5's compositor does not publish key events. Read a separate, non-grabbing
// evdev client; MU300/Pro publish from their existing input owners instead.
import * as fs from 'fs';
import * as uloop from 'uloop';
export function key_press(event) {
    if (length(event)!=24) return false; // native arm64 struct input_event
    let word=at=>ord(substr(event,at,1))+256*ord(substr(event,at+1,1));
    return word(16)==1 && word(18)==116 &&
        substr(event,20,4)=='\x01\x00\x00\x00';
};
export function attach(bus,wake,root) {
    if (trim(fs.readfile(root+'/usr/share/unisoc-wifi-sleep/keys') || '')!='evdev') return null;
    let inputs={};
    function scan() {
        for (let path in fs.glob(root+'/dev/input/event*') || []) {
            if (inputs[path]) continue;
            let name=fs.basename(path);
            let bitmap=split(trim(fs.readfile(root+'/sys/class/input/'+name+'/device/capabilities/key') || ''),/\s+/);
            let word=bitmap[-2] || '', nibble=substr(word,length(word)-14,1);
            if(length(word)<14 || !(int(nibble,16)&1)) continue; // KEY_POWER 116, native 64-bit bitmap
            let file=fs.open(path,'re');
            if (!file) continue;
            // uloop registers the descriptor in nonblocking mode. Drain the
            // stdio buffer on each readiness event; never grab or remap keys.
            let pending='';
            let handle=uloop.handle(file.fileno(),()=>{
                // A fresh stream clears musl stdio's retained EAGAIN flag. The
                // registered descriptor remains open and unbuffered by us.
                let reader=fs.open('/dev/null','r'), data;
                if(!reader)return;
                if(fs.dup2(file.fileno(),reader.fileno())===null){reader.close();return;}
                while ((data=reader.read(24))!=null && length(data)) {
                    pending+=data;
                    while (length(pending)>=24) {
                        if (key_press(substr(pending,0,24))) wake();
                        pending=substr(pending,24);
                    }
                }
                reader.close();
                if (data==='') {inputs[path].handle.delete();file.close();delete inputs[path];}
            },uloop.ULOOP_READ);
            if(handle)inputs[path]={file,handle};else file.close();
        }
    }
    scan();
    return {inputs,ready:()=>length(keys(inputs))>0,listener:bus.listener('unisoc.wifi-input',scan)};
};
