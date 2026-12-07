'use strict';
'require baseclass';
'require rpc';
'require session';
'require mu300.common as M';

var getState=rpc.declare({object:'unisoc.traffic-alerts',method:'get',expect:{'':{}},nobatch:true});
var CSS=`
body.mud-traffic-alert-open{overflow:hidden}
.mud-traffic-alert{backdrop-filter:blur(3px);background:rgba(0,0,0,.57)}
.mud-traffic-alert .mud-dlg{box-sizing:border-box;max-width:520px;padding:26px 28px 24px;border-radius:20px;max-height:calc(100dvh - 40px);overflow:auto}
.mud-ta-head{display:flex;gap:14px;align-items:center;margin-bottom:24px}.mud-ta-icon{display:grid;place-items:center;flex:none;width:44px;height:44px;border-radius:14px;background:color-mix(in srgb,var(--mud-ta-color) 12%,transparent);color:var(--mud-ta-color)}
.mud-ta-icon svg{width:24px;height:24px}.mud-ta-head h4{font-size:19px;line-height:1.4;margin:0 0 5px}.mud-ta-meta{font-size:12px;line-height:1.5;color:var(--text-muted,#888);overflow-wrap:anywhere}
.mud-ta-overview{padding:19px 20px 17px;background:var(--surface-sunken,rgba(127,127,127,.08));border:1px solid var(--hairline,#8883);border-radius:12px}
.mud-ta-row{display:flex;justify-content:space-between;align-items:baseline;gap:20px}.mud-ta-caption{color:var(--text-muted,#888);font-size:12px}.mud-ta-number{font-size:32px;line-height:1.5;letter-spacing:-1px;font-weight:700;font-variant-numeric:tabular-nums;color:var(--mud-ta-color);white-space:nowrap}
.mud-ta-number small{font-size:15px;letter-spacing:0;font-weight:400;margin-left:4px;color:var(--text-muted,#888)}.mud-ta-plan{text-align:right;font-size:12px;color:var(--text-muted,#888)}.mud-ta-plan b{display:block;margin-top:6px;color:var(--text,#222);font-weight:500;font-size:15px;white-space:nowrap}
.mud-ta-progress{height:5px;background:var(--hairline,#8883);border-radius:5px;overflow:hidden;margin-top:15px}.mud-ta-progress i{display:block;height:100%;width:100%;background:var(--mud-ta-color);border-radius:inherit}
.mud-ta-state{display:flex;gap:9px;align-items:flex-start;font-size:13px;line-height:1.7;margin-top:18px;color:var(--text,#222)}.mud-ta-state i{flex:none;display:block;width:6px;height:6px;margin-top:8px;border-radius:50%;background:var(--mud-ta-color)}.mud-ta-note{font-size:12px;line-height:1.6;color:var(--text-muted,#888);margin:7px 0 0 15px}
.mud-traffic-alert .mud-dlg-btns{margin-top:25px;gap:10px}.mud-traffic-alert .mud-btn{min-height:38px;padding:8px 18px;min-width:82px;line-height:1.4;font-family:inherit}.mud-traffic-alert .mud-btn.on{gap:8px}.mud-traffic-alert .mud-btn svg{width:14px;height:14px}
@media(max-width:600px){.mud-traffic-alert .mud-dlg{padding:23px 22px 22px;border-radius:18px}.mud-traffic-alert .mud-dlg-btns{display:grid;grid-template-columns:1fr 1fr;gap:10px}.mud-traffic-alert .mud-dlg-btns button{width:100%;margin:0}.mud-ta-number{font-size:29px}.mud-ta-head{margin-bottom:21px}.mud-ta-overview{padding:17px 16px}.mud-ta-plan{font-size:11px}}
`;
var TEXT={
 '流量提醒':['Traffic alert','Veri kullanımı uyarısı'], '当前上网卡':['Active data SIM','Etkin veri SIM'],
 '本周期已用':['Used this cycle','Bu dönem kullanılan'], '今日已用':['Used today','Bugün kullanılan'],
 '套餐额度':['Plan allowance','Paket kotası'], '每日参考额度':['Daily allowance','Günlük kota'], '断网线':['Cutoff limit','Kesme sınırı'],
 '已达断网线，蜂窝上网已暂停。':['Cutoff limit reached. Cellular internet is paused.','Kesme sınırına ulaşıldı. Hücresel internet duraklatıldı.'],
 '已达断网线，正在确认断网状态。':['Cutoff limit reached. Checking the connection status.','Kesme sınırına ulaşıldı. Bağlantı durumu denetleniyor.'],
 '已达到套餐额度，请留意流量使用。':['Plan allowance reached. Please check your usage.','Paket kotasına ulaşıldı. Kullanımınızı kontrol edin.'],
 '已达到每日参考额度，请留意流量使用。':['Daily allowance reached. Please check your usage.','Günlük kotaya ulaşıldı. Kullanımınızı kontrol edin.'],
 '关闭提醒不会恢复上网。':['Closing this alert will not resume internet access.','Uyarıyı kapatmak internet erişimini sürdürmez.'],
 '当前仅提醒，不会自动断网。':['Notification only. Internet will not be disconnected.','Yalnızca bildirim. İnternet bağlantısı kesilmez.'],
 '请在流量管理中查看断网状态。':['See Traffic management for the cutoff status.','Kesme durumu için Veri yönetimine bakın.'],
 '达到 %s 后将暂停蜂窝上网。':['Cellular internet will pause at %s.','Hücresel internet %s sınırında duraklatılacak.'],
 '查看详情':['View details','Ayrıntıları görüntüle'], '关闭':['Close','Kapat']
};
function T(s){var lang=M.uiLanguage(),i=lang==='en'?0:lang==='tr'?1:-1;return i>=0&&TEXT[s]?TEXT[s][i]:s;}
function size(n){var unit=n>=1e9?'GB':n>=1e6?'MB':n>=1e3?'KB':'B',scale={GB:1e9,MB:1e6,KB:1e3,B:1}[unit];return {value:(n/scale).toFixed(unit==='GB'?2:unit==='MB'?1:0),unit:unit};}
function validNotice(n,slot){return n&&n.slot===slot&&['notice','pending','cutoff'].indexOf(n.kind)>=0&&typeof n.key==='string'&&n.key.length<=256&&Number.isFinite(n.used)&&Number.isFinite(n.limit)&&n.limit>0&&n.used>=n.limit;}

return baseclass.extend({
 start:function(){
  if(this.started || !rpc.getSessionID() || /^0+$/.test(rpc.getSessionID()))return;
  this.started=true;this.epoch=0;this.backoff=1000;this.acks=[];
  this.storageKey='unisoc-traffic-alert:'+rpc.getSessionID();
  try{this.acks=JSON.parse(sessionStorage.getItem(this.storageKey)||'[]');if(!Array.isArray(this.acks))this.acks=[];}catch(e){}
  M.injectCss();
  if(!document.getElementById('mud-traffic-alert-style')){var st=document.createElement('style');st.id='mud-traffic-alert-style';st.textContent=CSS;document.head.appendChild(st);}
  // Populate the official per-login preload cache after a live update too.
  var list=session.getLocalData('preload');
  if(Array.isArray(list)&&list.indexOf('preload.unisoc-traffic-alert')<0)session.setLocalData('preload',list.concat(['preload.unisoc-traffic-alert']));
  this.visibility=this.resume.bind(this);document.addEventListener('visibilitychange',this.visibility);
  window.addEventListener('pagehide',this.pause.bind(this));
  window.addEventListener('pageshow',this.visibility);
  this.observer=new MutationObserver(this.tryShow.bind(this));
  this.observer.observe(document.body,{childList:true,subtree:true,attributes:true,attributeFilter:['class','style']});
  this.resume();
 },
 pause:function(){
  this.epoch++;if(this.abort)this.abort.abort();this.abort=null;
  if(this.retry)clearTimeout(this.retry);this.retry=null;this.state=null;this.hide();
 },
 resume:function(){
  if(document.hidden){this.pause();return;}
  if(!this.abort&&!this.denied)this.open();
 },
 receive:function(packet){
  if(!packet||typeof packet.boot!=='string'||typeof packet.event_id!=='string'||!Number.isFinite(packet.revision))return;
  if(packet.event_id!==this.eventId){this.eventId=packet.event_id;this.revision=-1;}
  if(typeof packet.revision==='number'&&packet.revision<this.revision)return;
  this.revision=packet.revision;
  var n=packet.available===true&&validNotice(packet.notice,packet.slot)?packet.notice:null;
  this.state=n?Object.assign({},n,{identity:packet.boot+':'+n.key}):null;
  if(!this.state||(this.dialog&&this.dialog.dataset.key!==this.state.identity))this.hide();
  if(this.dialog&&this.state){var used=size(this.state.used);this.dialog.querySelector('.mud-ta-number span').textContent=used.value;this.dialog.querySelector('.mud-ta-number small').textContent=used.unit;}
  this.tryShow();
 },
 open:async function(){
  if(document.hidden||this.abort||this.denied)return;
  var controller=new AbortController(),epoch=this.epoch,received=false;this.abort=controller;
  try{
   var response=await fetch(rpc.getBaseURL().replace(/\/$/,'')+'/subscribe/unisoc.traffic-alerts',{
    headers:{Authorization:'Bearer '+rpc.getSessionID()},credentials:'same-origin',cache:'no-store',signal:controller.signal});
   if(response.status===401||response.status===403){this.denied=true;this.state=null;this.hide();return;}
   if(!response.ok)throw new Error('Traffic alert stream: '+response.status);
   if((response.headers.get('Content-Type')||'').indexOf('text/event-stream')<0){
    var failure=await response.json();if(failure.code===-13||failure.code===6)this.denied=true;
    throw new Error('Traffic alert subscription unavailable');
   }
   this.backoff=1000;
   getState().then(function(p){if(epoch===this.epoch&&!controller.signal.aborted)this.receive(p);}.bind(this)).catch(function(){});
   var reader=response.body.getReader(),decoder=new TextDecoder(),buffer='';
   while(true){
    var chunk=await reader.read();if(chunk.done)break;
    buffer+=decoder.decode(chunk.value,{stream:true});if(buffer.length>65536)throw new Error('Oversize traffic alert frame');
    var frames=buffer.replace(/\r\n/g,'\n').split('\n\n');buffer=frames.pop();
    frames.forEach(function(frame){
     var data=frame.split('\n').filter(function(l){return l.indexOf('data:')===0;}).map(function(l){return l.slice(5).trimStart();}).join('\n');
     if(data&&epoch===this.epoch&&!controller.signal.aborted){this.receive(JSON.parse(data));received=true;}
    },this);
   }
  }catch(e){if(!controller.signal.aborted){this.state=null;this.hide();}}
  finally{
   var aborted=controller.signal.aborted;controller.abort();
   if(this.abort!==controller)return;this.abort=null;
   if(!aborted&&!this.denied&&!document.hidden){
    this.retry=setTimeout(function(){this.retry=null;this.open();}.bind(this),received?0:this.backoff);
    this.backoff=Math.min(this.backoff*2,15000);
   }
  }
 },
 blocking:function(){
  return Array.prototype.some.call(document.querySelectorAll('.mud-dlg-wrap,[role="dialog"][aria-modal="true"],body.modal-overlay-active'),function(n){
   return n!==this.dialog&&!n.closest('.mud-traffic-alert')&&n.getBoundingClientRect().width>0;
  },this);
 },
 tryShow:function(){
  if(!this.state||document.hidden||this.acks.indexOf(this.state.identity)>=0)return;
  if(this.blocking()){this.hide(false);return;}
  if(!this.dialog)this.show();
 },
 acknowledge:function(){
  if(this.state){this.acks=this.acks.filter(function(k){return k!==this.state.identity;},this).concat([this.state.identity]).slice(-16);try{sessionStorage.setItem(this.storageKey,JSON.stringify(this.acks));}catch(e){}}
  this.hide();
 },
 hide:function(restore){
  if(!this.dialog)return;
  this.dialog.remove();this.dialog=null;document.removeEventListener('keydown',this.keys,true);
  document.body.classList.remove('mud-traffic-alert-open');
  if(restore!==false&&this.focus&&this.focus.isConnected)this.focus.focus();
 },
 show:function(){
  var state=this.state,wrap=document.createElement('div'),used=size(state.used);
  wrap.className='mud-dlg-wrap mud-traffic-alert';wrap.dataset.key=state.identity;
  wrap.style.setProperty('--mud-ta-color',state.kind==='cutoff'?'var(--danger,#f17070)':'var(--warning,#f0ba59)');
  wrap.innerHTML='<section class="mud-dlg" role="dialog" aria-modal="true" aria-labelledby="mud-ta-title"><div class="mud-ta-head"><div class="mud-ta-icon"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" aria-hidden="true"><path d="M12 3 2.5 20h19L12 3Z" stroke-linejoin="round"/><path d="M12 9v5" stroke-linecap="round"/><circle cx="12" cy="17" r=".9" fill="currentColor" stroke="none"/></svg></div><div><h4 id="mud-ta-title"></h4><div class="mud-ta-meta"></div></div></div><div class="mud-ta-overview"><div class="mud-ta-row"><div><div class="mud-ta-caption"></div><div class="mud-ta-number"><span></span><small></small></div></div><div class="mud-ta-plan"><span></span><b></b></div></div><div class="mud-ta-progress"><i></i></div></div><div class="mud-ta-state"><i></i><span></span></div><p class="mud-ta-note"></p><div class="mud-dlg-btns"><button type="button" class="mud-btn mud-ta-close"></button><button type="button" class="mud-btn on mud-ta-details"></button></div></section>';
  var set=function(selector,text){wrap.querySelector(selector).textContent=text;};
  set('h4',T('流量提醒'));set('.mud-ta-meta','SIM '+(state.slot+1)+' · '+T('当前上网卡'));
  set('.mud-ta-caption',T(state.daily?'今日已用':'本周期已用'));set('.mud-ta-number span',used.value);set('.mud-ta-number small',used.unit);
  set('.mud-ta-plan span',T(state.kind!=='notice'?'断网线':state.daily?'每日参考额度':'套餐额度'));set('.mud-ta-plan b',M.fmtTrafficBytes(state.limit));
  set('.mud-ta-state span',T(state.kind==='cutoff'?'已达断网线，蜂窝上网已暂停。':state.kind==='pending'?'已达断网线，正在确认断网状态。':state.daily?'已达到每日参考额度，请留意流量使用。':'已达到套餐额度，请留意流量使用。'));
  set('.mud-ta-note',state.kind==='notice'&&state.cutoff_enabled&&state.cutoff_limit>0
   ?T('达到 %s 后将暂停蜂窝上网。').replace('%s',M.fmtTrafficBytes(state.cutoff_limit))
   :T(state.kind==='cutoff'?'关闭提醒不会恢复上网。':state.kind==='pending'?'请在流量管理中查看断网状态。':'当前仅提醒，不会自动断网。'));
  set('.mud-ta-close',T('关闭'));set('.mud-ta-details',T('查看详情'));
  wrap.querySelector('.mud-ta-close').onclick=this.acknowledge.bind(this);
  wrap.querySelector('.mud-ta-details').onclick=function(){
   this.acknowledge();
   if(typeof M.selectViewedSlot==='function')M.selectViewedSlot(String(state.slot));
   else sessionStorage.setItem('modem-view-slot',String(state.slot));
   window.location.assign(L.url('admin','modem','traffic'));
  }.bind(this);
  this.keys=function(ev){
   if(ev.key==='Escape'){ev.preventDefault();ev.stopImmediatePropagation();this.acknowledge();}
   else if(ev.key==='Tab'){
    var buttons=wrap.querySelectorAll('button'),first=buttons[0],last=buttons[buttons.length-1];
    if(ev.shiftKey&&document.activeElement===first){ev.preventDefault();last.focus();}
    else if(!ev.shiftKey&&document.activeElement===last){ev.preventDefault();first.focus();}
   }
  }.bind(this);
  this.focus=document.activeElement;
  document.body.classList.add('mud-traffic-alert-open');this.dialog=wrap;document.body.appendChild(wrap);
  document.addEventListener('keydown',this.keys,true);wrap.querySelector('.mud-ta-close').focus();
 }
});
