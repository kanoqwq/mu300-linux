'use strict';
'require rpc';
'require baseclass';
'require mu300.common as M';
var get=rpc.declare({object:'mu300dash',method:'sim_pin_get',params:['slot'],nobatch:true,expect:{'':{}}});
var unlock=rpc.declare({object:'mu300dash',method:'sim_pin_unlock',params:['slot','kind','pin','new_pin'],nobatch:true,expect:{'':{}}});
var setPin=rpc.declare({object:'mu300dash',method:'sim_pin_set',params:['slot','enabled','pin'],nobatch:true,expect:{'':{}}});
var changePin=rpc.declare({object:'mu300dash',method:'sim_pin_change',params:['slot','pin','new_pin'],nobatch:true,expect:{'':{}}});
function node(tag,text,cls){var n=document.createElement(tag);if(text!=null)n.textContent=M.translate(text);if(cls)n.className=cls;return n;}
function count(value){
    if(!value||!Number.isInteger(value.remaining))return M.translate('设备未提供');
    var n=value.remaining+(Number.isInteger(value.total)?' / '+value.total:'');
    return M.translate('%s 次').replace('%s',n);
}
var CSS=`
.mud-pin{padding:20px;min-width:0}
.mud-pin .mud-pin-head{display:flex;align-items:center;justify-content:space-between;gap:12px;flex-wrap:wrap;margin-bottom:14px}
.mud-pin .mud-pin-head h3{margin:0;padding:0;border:0;font-size:1rem}
.mud-pin .mud-pin-head button{margin:0}
.mud-pin .mud-pin-grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,260px),1fr));gap:14px}
.mud-pin .mud-pin-slot{padding:16px;border:1px solid var(--hairline,#ffffff18);border-radius:12px;min-width:0;background:var(--surface-alt,rgba(127,127,127,.04))}
.mud-pin .mud-pin-title{display:flex;justify-content:space-between;align-items:center;gap:10px;margin-bottom:14px}
.mud-pin .mud-pin-state{font-size:.8rem;color:var(--text-muted,#888)}
.mud-pin .mud-pin-state.is-locked{color:#d18b24}
.mud-pin .mud-pin-counts{display:grid;grid-template-columns:1fr 1fr;gap:10px}
.mud-pin .mud-pin-count{display:grid;gap:5px;background:rgba(127,127,127,.08);border-radius:8px;padding:10px 12px;min-width:0}
.mud-pin .mud-pin-count span{font-size:.75rem;color:var(--text-muted,#888)}
.mud-pin .mud-pin-count strong{font-size:.95rem;font-variant-numeric:tabular-nums}
.mud-pin .mud-pin-fields{display:grid;gap:12px;margin-top:16px}
.mud-pin .mud-pin-field{display:grid;gap:7px;font-size:.85rem}
.mud-pin .mud-pin-field input{width:100%;box-sizing:border-box;margin:0;min-width:0}
.mud-pin .mud-pin-fields button{margin:0;justify-self:start}
.mud-pin .mud-pin-admin{display:flex;align-items:center;justify-content:space-between;gap:12px;flex-wrap:wrap;margin-top:16px;padding-top:14px;border-top:1px solid var(--hairline,#ffffff18)}
.mud-pin .mud-pin-toggle{display:flex;align-items:center;gap:8px;margin:0;font-size:.85rem}
.mud-pin .mud-pin-toggle input{width:18px;height:18px;min-height:0;margin:0;accent-color:var(--brand,#00a59c)}
.mud-pin .mud-pin-admin button{margin:0}
.mud-pin .mud-pin-editor{display:grid;gap:12px;margin-top:14px}
.mud-pin .mud-pin-actions{display:flex;gap:8px;flex-wrap:wrap}
.mud-pin .mud-pin-actions button{margin:0}
.mud-pin .mud-pin-note{margin:12px 0 0;font-size:.8rem;line-height:1.6;color:var(--text-muted,#888)}
@media(max-width:480px){.mud-pin{padding:16px}.mud-pin .mud-pin-slot{padding:14px}}
`;
return baseclass.extend({
    attach:function(host,slots,options){
        options=options||{};var sourceInfo;
        function sourceName(slot){return options.slotName?options.slotName(slot,sourceInfo):'SIM '+(slot+1);}
        var box=node('section',null,'mud-card mud-pin'),rows=[],disposed=false,inflight=false;
        box.style.marginTop='16px';host.appendChild(box);box.appendChild(node('style',CSS));
        var head=node('div',null,'mud-pin-head'),check=node('button','刷新状态','mud-btn');check.type='button';
        head.append(node('h3','SIM 安全与解锁'),check);box.appendChild(head);
        var grid=node('div',null,'mud-pin-grid');box.appendChild(grid);
        for(var slot=0;slot<slots;slot++)(function(slot){
            var row=node('div',null,'mud-pin-slot'),title=node('div',null,'mud-pin-title'),state=node('span','读取中…','mud-pin-state');
            var heading=node('strong','IMEI'+(slot+1)+'（'+sourceName(slot)+'）');title.append(heading,state);row.appendChild(title);
            var counters=node('div',null,'mud-pin-counts');
            function counter(label){var wrap=node('div',null,'mud-pin-count'),v=node('strong','读取中…');wrap.append(node('span',label),v);counters.appendChild(wrap);return v;}
            var pinCount=counter('PIN 剩余次数'),pukCount=counter('PUK 剩余次数');row.appendChild(counters);
            var fields=node('div',null,'mud-pin-fields'),pinLabel=node('span','PIN（4–8 位数字）'),nextLabel=node('span','新 PIN（4–8 位数字）');
            var pin=node('input'),next=node('input'),button=node('button','解锁 SIM','mud-btn'),kind='',retries={};
            [pin,next].forEach(function(n){n.type='password';n.inputMode='numeric';n.autocomplete='off';n.maxLength=8;});
            var pinField=node('label',null,'mud-pin-field'),nextField=node('label',null,'mud-pin-field');
            pinField.append(pinLabel,pin);nextField.append(nextLabel,next);button.type='button';fields.append(pinField,nextField,button);fields.style.display='none';
            row.appendChild(fields);var note=node('p','剩余次数由 SIM 卡实际返回。','mud-pin-note');row.appendChild(note);grid.appendChild(row);
            var admin=node('div',null,'mud-pin-admin'),toggleLabel=node('label',null,'mud-pin-toggle'),toggle=node('input'),enabledLabel=node('span','读取中…'),change=node('button','修改 PIN','mud-btn');
            toggle.type='checkbox';toggle.disabled=true;toggleLabel.append(toggle,node('span','PIN 验证'),enabledLabel);change.type='button';admin.append(toggleLabel,change);admin.style.display='none';row.appendChild(admin);
            var editor=node('div',null,'mud-pin-editor'),editorTitle=node('strong'),mode='',desired=false,enabled=null;
            editor.appendChild(editorTitle);
            function secret(label){var wrap=node('label',null,'mud-pin-field'),input=node('input');input.type='password';input.inputMode='numeric';input.autocomplete='off';input.maxLength=8;wrap.append(node('span',label),input);editor.appendChild(wrap);return {wrap:wrap,input:input};}
            var current=secret('当前 PIN'),newPin=secret('新 PIN'),repeat=secret('再次输入新 PIN');
            var actions=node('div',null,'mud-pin-actions'),save=node('button','保存','mud-btn primary'),cancel=node('button','取消','mud-btn');save.type=cancel.type='button';actions.append(save,cancel);editor.appendChild(actions);editor.style.display='none';row.appendChild(editor);
            function clearEditor(){current.input.value='';newPin.input.value='';repeat.input.value='';}
            function edit(which,wanted){
                if(inflight||disposed||kind!='READY')return;
                mode=which;desired=wanted;clearEditor();
                editorTitle.textContent=M.translate(which=='change'?'修改 PIN':wanted?'开启 PIN 验证':'关闭 PIN 验证');
                newPin.wrap.style.display=repeat.wrap.style.display=which=='change'?'grid':'none';editor.style.display='grid';current.input.focus();
            }
            toggle.onchange=function(){var wanted=toggle.checked;toggle.checked=enabled===true;edit('set',wanted);};
            change.onclick=function(){edit('change');};cancel.onclick=function(){if(inflight)return;clearEditor();editor.style.display='none';};
            save.onclick=function(){
                if(inflight||disposed)return;
                var old=current.input.value,nextValue=newPin.input.value;
                if(!/^[0-9]{4,8}$/.test(old)||(mode=='change'&&!/^[0-9]{4,8}$/.test(nextValue))){M.toast('PIN 应为 4–8 位数字',{type:'error'});return;}
                if(mode=='change'&&nextValue!==repeat.input.value){M.toast('两次输入的新 PIN 不一致',{type:'error'});return;}
                inflight=true;save.disabled=cancel.disabled=check.disabled=true;var accepted=false,readback=false;
                var toast=M.toast('正在保存 PIN 设置…',{type:'busy',timeout:0});
                (mode=='change'?changePin(String(slot),old,nextValue):setPin(String(slot),desired,old)).then(function(r){
                    if(!r.ok)throw new Error(r.error||'PIN 设置失败');accepted=true;if(disposed)return null;
                    return get(String(slot));
                }).then(function(r){
                    if(disposed)return;
                    if(!r.ok)throw new Error('设置已提交，但状态读取失败，请刷新确认。');
                    readback=true;paint(r);
                    if(mode=='set'&&r.enabled!==desired)throw new Error('开关状态尚未确认，请刷新检查。');
                    M.toast(mode=='change'?'PIN 已修改':desired?'PIN 验证已开启':'PIN 验证已关闭',{type:'success'});
                }).catch(function(e){
                    if(disposed)return;
                    if(accepted&&!readback){paint({ok:0,error:'设置已提交，但状态刷新失败，请点击“刷新状态”确认。'});M.toast('设置已提交，但状态刷新失败，请刷新确认。',{type:'warning'});}
                    else M.toast(e.message=='CME 16'?'当前 PIN 不正确，请核对剩余次数后再试。':e.message,{type:accepted?'warning':'error'});
                    if(!accepted)return get(String(slot)).then(function(r){if(!disposed)paint(r);},function(){});
                }).finally(function(){clearEditor();if(accepted)editor.style.display='none';toast.close();inflight=false;save.disabled=cancel.disabled=check.disabled=false;});
            };

            function paint(r){
                var previousKind=kind;kind=r.ok?r.state:'';retries=r.retries||{};
                if(kind!==previousKind){pin.value='';next.value='';}
                enabled=typeof r.enabled=='boolean'?r.enabled:null;toggle.checked=enabled===true;toggle.disabled=enabled===null||kind!='READY';
                enabledLabel.textContent=M.translate(enabled===true?'已开启':enabled===false?'已关闭':'状态未知');
                admin.style.display=kind=='READY'?'flex':'none';change.disabled=kind!='READY';if(kind!='READY'){clearEditor();editor.style.display='none';}
                var locked=kind=='SIM PIN'||kind=='SIM PUK';
                state.textContent=M.translate(!r.ok?'读取失败':kind=='READY'?'已就绪':kind=='SIM PIN'?'需要 PIN':kind=='SIM PUK'?'需要 PUK':kind||'状态未知');
                state.className='mud-pin-state'+(locked?' is-locked':'');
                pinCount.textContent=count(retries.pin);pukCount.textContent=count(retries.puk);
                fields.style.display=locked?'grid':'none';nextField.style.display=kind=='SIM PUK'?'grid':'none';
                pinLabel.textContent=M.translate(kind=='SIM PUK'?'PUK（8 位数字）':'PIN（4–8 位数字）');
                pin.placeholder=kind=='SIM PUK'?'PUK':'PIN';next.placeholder=M.translate('设置新的 PIN');
                button.textContent=M.translate(kind=='SIM PUK'?'使用 PUK 解锁':'解锁 SIM');
                var remaining=kind=='SIM PUK'?retries.puk:retries.pin;
                button.disabled=!!(remaining&&remaining.remaining===0);
                note.textContent=M.translate(!r.ok?(r.error||'无法检查锁定状态'):kind=='SIM PUK'?'请向运营商获取 PUK，并设置新的 PIN；不要猜测 PUK。':kind=='SIM PIN'?'输入当前 PIN 解锁；输错次数有限。':'剩余次数由 SIM 卡实际返回。');
                if(locked&&remaining&&remaining.remaining===0)note.textContent=M.translate(kind=='SIM PUK'?'PUK 次数已用尽，请联系运营商。':'PIN 次数已用尽，请刷新检查 PUK 状态。');
            }
            rows.push({slot:String(slot),paint:paint,heading:heading,clear:function(){pin.value='';next.value='';clearEditor();editor.style.display='none';}});
            button.onclick=function(){
                if(inflight||disposed||button.disabled)return;
                var a=pin.value,b=next.value;
                if(!(kind=='SIM PUK'?/^[0-9]{8}$/:/^[0-9]{4,8}$/).test(a)||(kind=='SIM PUK'&&!/^[0-9]{4,8}$/.test(b))){M.toast('PIN 应为 4–8 位数字，PUK 应为 8 位数字',{type:'error'});return;}
                inflight=true;button.disabled=true;check.disabled=true;
                var accepted=false;var toast=M.toast('正在解锁…',{type:'busy',timeout:0});
                unlock(String(slot),kind,a,kind=='SIM PUK'?b:'').then(function(r){
                    if(disposed)return;
                    if(!r.ok)throw new Error(r.error||'解锁失败');accepted=true;
                    return get(String(slot)).then(function(fresh){if(disposed)return;if(!fresh.ok)throw new Error('解锁已提交，但状态刷新失败');paint(fresh);M.toast('解锁指令已接受',{type:'success'});});
                }).catch(function(e){
                    if(disposed)return;
                    if(accepted){paint({ok:0,error:'解锁已提交，但状态刷新失败，请点击“刷新状态”确认。'});M.toast('解锁已提交，但状态刷新失败，请刷新确认。',{type:'warning'});return;}
                    M.toast(e.message=='CME 16'?'PIN／PUK 不正确，请核对剩余次数后再试。':e.message,{type:'error'});
                    return get(String(slot)).then(function(r){if(!disposed)paint(r);},function(){});
                }).finally(function(){
                    pin.value='';next.value='';toast.close();inflight=false;check.disabled=false;
                    var remaining=kind=='SIM PUK'?retries.puk:retries.pin;
                    button.disabled=!!(remaining&&remaining.remaining===0);
                });
            };
        })(slot);
        function refresh(){
            if(inflight||disposed)return Promise.resolve();inflight=true;check.disabled=true;
            return rows.reduce(function(p,r){return p.then(function(){if(disposed)return;return get(r.slot).then(function(s){if(!disposed)r.paint(s);},function(){if(!disposed)r.paint({ok:0,error:'无法检查锁定状态'});});});},Promise.resolve())
              .finally(function(){inflight=false;check.disabled=false;});
        }
        check.onclick=refresh;refresh();
        return {updateSources:function(info){if(info)sourceInfo=info;rows.forEach(function(r){var title='IMEI'+(Number(r.slot)+1)+'（'+sourceName(Number(r.slot))+'）';if(r.heading.textContent!==title)r.clear();r.heading.textContent=title;});},dispose:function(){disposed=true;rows.forEach(function(r){r.clear();});}};
    },
    explain:function(slot,label){
        return get(String(slot)).then(function(r){
            var target=label||('SIM '+(Number(slot)+1));
            if(r.ok&&(r.state=='SIM PIN'||r.state=='SIM PUK')){
                var kind=r.state=='SIM PUK'?'PUK':'PIN',remaining=r.retries&&(kind=='PUK'?r.retries.puk:r.retries.pin);
                return target+' '+M.translate('需要 %s 解锁后才能使用').replace('%s',kind)
                    +(remaining?M.translate('，剩余 %s').replace('%s',count(remaining)):'')
                    +M.translate('。请在下方“SIM 安全与解锁”中完成解锁。');
            }
            if(r.error=='CME 10')return target+'：'+M.translate('无法读取 SIM，请检查卡是否插好，以及该卡射频是否已开启。');
            if(r.error=='CME 14')return target+'：'+M.translate('SIM 正在忙，请稍后重试。');
            return null;
        }).catch(function(){return null;});
    },
    notice:function(options){
        var disposed=false,lastKey='',version=0,notified={};
        return {
            observe:function(slot,status){
                slot=String(slot);status=status||'unknown';
                if(disposed||!options.active()||!['0','1'].includes(slot))return Promise.resolve();
                var key=slot+':'+status;if(key==lastKey)return Promise.resolve();lastKey=key;
                var current=++version;
                if(status=='ready'||status=='absent'){delete notified[slot];return Promise.resolve();}
                return get(slot).then(function(r){
                    if(disposed||current!==version||!options.active()||String(options.selected())!==slot||!r.ok)return;
                    if(r.state!='SIM PIN'&&r.state!='SIM PUK')return;
                    if(notified[slot]===r.state)return;notified[slot]=r.state;
                    var kind=r.state=='SIM PUK'?'PUK':'PIN',remaining=r.retries&&(kind=='PUK'?r.retries.puk:r.retries.pin);
                    var message='SIM '+(Number(slot)+1)+' '+M.translate('需要输入 %s 解锁后才能使用。').replace('%s',kind);
                    if(remaining)message+=' '+kind+' '+M.translate('剩余 %s。').replace('%s',count(remaining));
                    return M.confirmBox('SIM 卡需要解锁',message,{okText:'确定',cancelText:'关闭'}).then(function(yes){
                        if(yes&&!disposed&&current===version&&options.active()&&String(options.selected())===slot)options.navigate();
                    });
                }).catch(function(){});
            },
            dispose:function(){disposed=true;version++;}
        };
    }
});
