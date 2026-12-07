'use strict';
'require baseclass';
'require mu300.traffic-alert as TrafficAlert';

// LuCI's official preload hook covers every authenticated view, for any theme.
if (L.loaded) TrafficAlert.start();
else document.addEventListener('luci-loaded', function() { TrafficAlert.start(); }, { once:true });

return baseclass.extend({});
