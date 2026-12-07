'use strict';
'require baseclass';
'require rpc';
'require mu300.common as M';
var get=rpc.declare({object:'mu300dash',method:'wifi_sleep_get',nobatch:true,expect:{'':{}}});
var set=rpc.declare({object:'mu300dash',method:'wifi_sleep_set',params:['minutes'],nobatch:true,expect:{'':{}}});
var words={
 '热点休眠未完成，请重试':['Hotspot sleep did not complete; retry','Erişim noktası uykuya geçemedi; tekrar deneyin'],
 '热点唤醒失败，请按键重试':['Unable to wake the hotspot; press a button to retry','Erişim noktası uyanamadı; tekrar denemek için tuşa basın'],
 '无法记录休眠状态，热点保持开启':['Unable to record sleep state; hotspot stays on','Uyku durumu kaydedilemedi; erişim noktası açık kalır'],
 'Wi-Fi 自动休眠':['Wi-Fi auto sleep','Wi-Fi otomatik uyku'],
 '使用电池且没有设备连接时，自动关闭热点。按任意实体按键唤醒；手动关闭的热点不会自动开启。':['Turns off the hotspot on battery power when no clients are connected. Press any physical button to wake it. Manually disabled hotspots stay off.','Pil kullanırken istemci bağlı değilse erişim noktasını kapatır. Uyandırmak için bir fiziksel tuşa basın. Elle kapatılan erişim noktası kapalı kalır.'],
 '5 分钟':['5 minutes','5 dakika'],'10 分钟（默认）':['10 minutes (default)','10 dakika (varsayılan)'],
 '30 分钟':['30 minutes','30 dakika'],'1 小时':['1 hour','1 saat'],'2 小时':['2 hours','2 saat'],'不休眠':['Never','Asla'],
 '已休眠，按任意实体按键唤醒':['Sleeping; press a physical button to wake','Uykuda; uyandırmak için fiziksel tuşa basın'],
 '已接外部电源，暂停自动休眠':['External power connected; auto sleep paused','Harici güç bağlı; otomatik uyku duraklatıldı'],
 'Wi-Fi 中继已启用，暂停自动休眠':['Wi-Fi relay enabled; auto sleep paused','Wi-Fi tekrarlayıcı açık; otomatik uyku duraklatıldı'],
 '热点未开启':['Hotspot is off','Erişim noktası kapalı'],'有设备连接，不休眠':['Clients connected; staying awake','Bağlı istemciler var; uyumaz'],
 '无人连接，正在等待休眠':['No clients; waiting to sleep','İstemci yok; uyku bekleniyor'],
 '正在确认无线状态':['Checking wireless state','Kablosuz durumu kontrol ediliyor'],
 '已设为不休眠':['Auto sleep disabled','Otomatik uyku kapalı'],
 '保存设置':['Save settings','Ayarları kaydet'],'刷新状态':['Refresh status','Durumu yenile'],
 '设置已保存':['Settings saved','Ayarlar kaydedildi'],'读取休眠设置失败，请重试':['Unable to read sleep settings; retry','Uyku ayarları okunamadı; tekrar deneyin'],
 '休眠设置保存失败':['Unable to save sleep settings','Uyku ayarları kaydedilemedi']
};
function t(s){var l=M.uiLanguage();return l==='zh'?s:(words[s]||[s,s])[l==='tr'?1:0];}
function node(tag,text,cls){var n=document.createElement(tag);if(text)n.textContent=t(text);if(cls)n.className=cls;return n;}
return baseclass.extend({mount:function(root){
 var card=node('section',null,'mud-card mud-wifi-sleep');card.hidden=true;card.style.marginTop='14px';
 var select=node('select'),label=node('label','Wi-Fi 自动休眠'),field=node('div',null,'mud-device-field');
 select.id='mud-wifi-sleep-time';label.htmlFor=select.id;
 [[5,'5 分钟'],[10,'10 分钟（默认）'],[30,'30 分钟'],[60,'1 小时'],[120,'2 小时'],[0,'不休眠']].forEach(function(o){var opt=node('option',o[1]);opt.value=o[0];select.append(opt);});
 field.append(label,select);
 var state=node('p',null,'mud-note'),actions=node('div',null,'mud-device-actions'),save=node('button','保存设置','mud-btn'),refresh=node('button','刷新状态','mud-btn');
 var disposed=false,busy=false,epoch=0,writable=typeof L.hasViewPermission!=='function'||L.hasViewPermission();
 card.append(node('h3','Wi-Fi 自动休眠'),node('p','使用电池且没有设备连接时，自动关闭热点。按任意实体按键唤醒；手动关闭的热点不会自动开启。','mud-note'),field,state,actions);
 actions.append(save,refresh);root.append(card);
 function paint(r){
  if(r.supported===false){card.hidden=true;return;}
  card.hidden=false;
  if(r.ok===false)throw Error(t('读取休眠设置失败，请重试'));
  select.value=String(r.minutes);
  var errors={sleep_failed:'热点休眠未完成，请重试',wake_failed:'热点唤醒失败，请按键重试',state_write_failed:'无法记录休眠状态，热点保持开启'};
  if(errors[r.error]){state.textContent=t(errors[r.error]);return;}
  state.textContent=t(r.sleeping?'已休眠，按任意实体按键唤醒':r.state==='power'?'已接外部电源，暂停自动休眠':r.state==='relay'?'Wi-Fi 中继已启用，暂停自动休眠':r.state==='off'?'热点未开启':!r.minutes?'已设为不休眠':r.state==='clients'?'有设备连接，不休眠':r.state==='idle'?'无人连接，正在等待休眠':'正在确认无线状态');
 }
 function update(writing){
  if(busy||disposed)return;
  busy=true;var ticket=++epoch;save.disabled=true;refresh.disabled=true;select.disabled=true;
  return (writing?set(select.value):get()).then(function(r){
   if(disposed||ticket!==epoch)return;
   paint(r);if(writing)M.toast('设置已保存',{type:'success'});
  }).catch(function(){if(!disposed){card.hidden=false;state.textContent=t(writing?'休眠设置保存失败':'读取休眠设置失败，请重试');}}).finally(function(){
   if(!disposed&&ticket===epoch){busy=false;save.disabled=!writable;refresh.disabled=false;select.disabled=!writable;}
  });
 }
 save.addEventListener('click',function(){if(writable)update(true);});refresh.addEventListener('click',function(){update(false);});
 update(false);
 return {dispose:function(){disposed=true;++epoch;card.remove();}};
}});
