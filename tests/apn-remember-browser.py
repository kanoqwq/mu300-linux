"""Real APN dialogs: remembered checkboxes remain editable and occupy a new row."""
from pathlib import Path
import os
from playwright.sync_api import sync_playwright
repo=next(p for p in Path(__file__).resolve().parents if (p/'openwrt').is_dir())
app='luci-app-t551m' if (repo/'openwrt/luci-app-t551m').exists() else 'luci-app-mu300'
src=repo/'openwrt'/app/'htdocs/luci-static/resources'
common=(src/'mu300/common.js').read_text(encoding='utf-8')
apn=(src/'view/mu300/apn.js').read_text(encoding='utf-8')
with sync_playwright() as p:
    chrome=Path('C:/Program Files/Google/Chrome/Application/chrome.exe')
    browser=p.chromium.launch(**({'executable_path':str(chrome)} if chrome.exists() else {}))
    page=browser.new_page();errors=[];page.on('pageerror',lambda e:errors.append(str(e)))
    for width in (390,1100):
        page.set_viewport_size(dict(width=width,height=760))
        for remembered in (False,True):
            page.set_content('<html><body></body></html>')
            page.evaluate("""async ({common,apn,remembered})=>{
              window.L={env:{lang:'zh'},bind:(f,c)=>f.bind(c)};window._=s=>s;window.N_=(a,b,n)=>n===1?a:b;
              window.calls=[];
              const state={ok:1,remembered,identity_ready:true,data_sim:0,current:{apn:'old',pdptype:'IPV4V6'},profiles:[{id:'carrier',name:'Carrier',apn:'internet',pdptype:'IPV4V6',current:false}]};
              const rpc={declare:spec=>async(...args)=>{
                if(spec.method==='apn_get')return state;
                if(spec.method==='sim_get')return {slots:2,actual_sim:0};
                if(spec.method==='apn_set'){calls.push(args);return {ok:1};}return {};
              }};
              const M=new Function('rpc','baseclass',common)(rpc,{extend:x=>x});
              const view=new Function('view','rpc','M',apn)({extend:x=>x},rpc,M);
              document.body.append(view.render(await view.load()));
            }""",dict(common=common,apn=apn,remembered=remembered))
            page.locator('.apn-item button').first.click()
            check=page.locator('.mud-apn-remember input')
            assert check.is_enabled() and check.is_checked()
            assert page.locator('.mud-apn-remember').evaluate("e=>{let r=document.createRange();r.selectNodeContents(e.parentNode.firstChild);let rs=[...r.getClientRects()];return e.getBoundingClientRect().top>=rs.at(-1).bottom+8}")
            check.uncheck();assert not check.is_checked();check.check();check.uncheck()
            page.locator('.mud-dlg [data-r="0"]').click();assert page.evaluate('calls.length')==0
            page.locator('.apn-item button').first.click();check.uncheck()
            page.locator('.mud-dlg [data-r="1"]').click()
            page.wait_for_function('calls.length===1')
            assert page.evaluate('JSON.parse(calls[0][1]).remember===false')
    assert not errors,errors
    browser.close()
print('PASS APN scope checkbox: desktop/mobile, remembered/unremembered, new row, cancel, toggle and submitted false')
