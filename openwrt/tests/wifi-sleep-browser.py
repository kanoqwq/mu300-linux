"""Actual LuCI component in Chromium: support gates, saves, layout and disposal."""
import argparse
from pathlib import Path
from playwright.sync_api import sync_playwright


def main():
    p=argparse.ArgumentParser()
    p.add_argument('--repository',type=Path,default=Path(__file__).resolve().parents[2])
    a=p.parse_args();repo=a.repository
    app='luci-app-t551m' if (repo/'openwrt/luci-app-t551m').exists() else 'luci-app-mu300'
    source=(repo/'openwrt'/app/'htdocs/luci-static/resources/mu300/wifi-sleep.js').read_text(encoding='utf8')
    with sync_playwright() as pw:
        browser=pw.chromium.launch(executable_path='C:/Program Files/Google/Chrome/Application/chrome.exe',headless=True)
        for lang in ('zh','en','tr'):
            for width in (360,960):
                page=browser.new_page(viewport={'width':width,'height':1000})
                page.set_content('''<style>body{margin:16px;background:#0b1018;color:#fff;font:14px sans-serif}
                    .mud-card{padding:20px;background:#171d28;border-radius:16px}.mud-device-field{display:flex;flex-direction:column;gap:8px}
                    select{max-width:100%;padding:10px}.mud-device-actions{display:flex;gap:8px;margin-top:16px}.mud-btn{padding:10px}
                    [hidden]{display:none!important}</style><div id="root"></div>''')
                page.evaluate('''([source,lang])=>{
                    window.current={ok:true,supported:true,minutes:10,state:'idle'};
                    window.calls=[];window.toasts=[];window.deferred=null;window.block=false;window.writable=true;
                    const rpc={declare:spec=>(...args)=>{
                        calls.push({method:spec.method,args});
                        if(block)return new Promise(resolve=>deferred=resolve);
                        if(spec.method==='wifi_sleep_set')current={...current,minutes:Number(args[0])};
                        return Promise.resolve({...current});
                    }};
                    const M={uiLanguage:()=>lang,toast:(...args)=>toasts.push(args)};
                    const L={hasViewPermission:()=>writable};
                    window.api=new Function('baseclass','rpc','M','L',source)({extend:x=>x},rpc,M,L);
                    window.instance=api.mount(document.querySelector('#root'));
                }''',[source,lang])
                page.wait_for_function('document.querySelector("select").disabled===false')
                assert page.locator('option').count()==6
                assert page.locator('select').input_value()=='10'
                assert page.evaluate('document.documentElement.scrollWidth<=innerWidth')
                page.locator('select').select_option('30')
                page.locator('button').first.click()
                page.wait_for_function('toasts.length===1')
                assert page.evaluate('calls.at(-1).args[0]')=='30'
                assert page.locator('select').input_value()=='30'
                # A pending read/save must neither double-submit nor outlive its view.
                page.evaluate('block=true')
                page.locator('button').last.click()
                assert page.locator('select').is_disabled()
                assert page.locator('button').first.is_disabled()
                assert page.locator('button').last.is_disabled()
                page.evaluate('instance.dispose();deferred({ok:true,supported:true,minutes:0,state:"off"})')
                page.wait_for_timeout(40)
                assert page.locator('.mud-wifi-sleep').count()==0
                # USB-only products do not expose the card or set the policy.
                page.evaluate('block=false;current={ok:true,supported:false};instance=api.mount(document.querySelector("#root"))')
                page.wait_for_timeout(60)
                assert page.locator('.mud-wifi-sleep').is_hidden()
                page.evaluate('instance.dispose();current={ok:true,supported:true,minutes:10,state:"relay"};writable=false;instance=api.mount(document.querySelector("#root"))')
                page.wait_for_timeout(60)
                assert page.locator('select').is_disabled()
                assert page.locator('button').first.is_disabled()
                assert page.locator('button').last.is_enabled()
                assert page.locator('.mud-note').last.inner_text()
                page.evaluate('instance.dispose();current={ok:true,supported:true,minutes:10,state:"power"};instance=api.mount(document.querySelector("#root"))')
                page.wait_for_timeout(60)
                assert page.locator('.mud-note').last.inner_text() == {
                    'zh':'已接外部电源，暂停自动休眠',
                    'en':'External power connected; auto sleep paused',
                    'tr':'Harici güç bağlı; otomatik uyku duraklatıldı'}[lang]
                # A hardware warning must not pretend the saved preference is unreadable.
                page.evaluate('instance.dispose();writable=true;current={ok:true,supported:true,minutes:30,state:"sleeping",sleeping:true,error:"wake_failed"};instance=api.mount(document.querySelector("#root"))')
                page.wait_for_function('document.querySelector("select").disabled===false')
                assert page.locator('select').input_value()=='30'
                assert page.locator('.mud-note').last.inner_text()
                page.locator('select').select_option('0')
                page.locator('button').first.click()
                page.wait_for_function('toasts.length===2')
                assert page.locator('select').input_value()=='0'
                page.close()
        browser.close()
    print('PASS real LuCI component: six choices, support/read-only gates, save RPC, concurrency, disposal, 3 languages / mobile+desktop')


if __name__=='__main__':main()
