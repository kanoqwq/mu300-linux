"""Real preload/module/common CSS; only RPC and native SSE transport are fixtures."""
import argparse
import json
from pathlib import Path
from playwright.sync_api import sync_playwright

def main():
    p=argparse.ArgumentParser()
    p.add_argument('--repository',type=Path,default=Path(__file__).resolve().parents[2])
    p.add_argument('--output',type=Path)
    a=p.parse_args()
    app='luci-app-t551m' if (a.repository/'openwrt/luci-app-t551m').exists() else 'luci-app-mu300'
    res=a.repository/'openwrt'/app/'htdocs/luci-static/resources'
    sources=[(res/n).read_text(encoding='utf8') for n in ['mu300/common.js','mu300/traffic-alert.js','preload/unisoc-traffic-alert.js']]
    with sync_playwright() as pw:
        browser=pw.chromium.launch(executable_path='C:/Program Files/Google/Chrome/Application/chrome.exe',headless=True)
        for lang in ('zh','en','tr'):
            for width in (390,1440):
                page=browser.new_page(viewport={'width':width,'height':900})
                errors=[];page.on('pageerror',lambda e: errors.append(str(e)))
                page.route('http://fixture/**',lambda r:r.fulfill(body='<html><body><main><h2>System / CPU</h2><button id="prior">Settings</button></main></body></html>',content_type='text/html'))
                page.goto('http://fixture/admin/system/cpu')
                page.evaluate('''([common,source,preload,lang])=>{
                    window.fetches=0;window.reads=0;window.rpcWrites=0;window.hiddenTest=false;
                    Object.defineProperty(document,'hidden',{get:()=>hiddenTest});
                    window.frames=[];window.pending=[];
                    window.packet=(kind='notice',slot=1,key='one',revision=1)=>({available:true,boot:'boot',event_id:'process',revision,slot,
                      notice:{kind,slot,key,daily:false,used:110e9,limit:100e9,cutoff_enabled:false}});
                    window.state=packet();
                    const base={extend:o=>o},cache={preload:['preload.existing']};
                    window.session={getLocalData:k=>cache[k],setLocalData:(k,v)=>cache[k]=v};
                    window.rpc={getSessionID:()=> '012345',getBaseURL:()=>'/ubus/',declare:o=>()=>{
                      if(o.object==='unisoc.traffic-alerts'&&o.method==='get'){reads++;return Promise.resolve(state);}rpcWrites++;return Promise.resolve({});
                    }};
                    window.L={env:{lang},loaded:false,url:(...p)=>'/cgi-bin/luci/'+p.join('/'),require:()=>Promise.resolve()};
                    window.M=new Function('rpc','baseclass','L',common)(rpc,base,L);
                    window.fetch=async (url,opt)=>{
                      fetches++;if(opt.headers.Authorization!=='Bearer 012345')throw Error('Missing auth');
                      return {ok:true,status:200,headers:{get:()=> 'text/event-stream'},body:{getReader:()=>({read:()=>new Promise(resolve=>{
                        pending.push(resolve);opt.signal.addEventListener('abort',()=>{pending=pending.filter(p=>p!==resolve);resolve({done:true});},{once:true});
                      })})}};
                    };
                    window.emit=p=>{state=p;pending.shift()({value:new TextEncoder().encode('data: '+JSON.stringify(p)+'\\n\\n'),done:false});};
                    window.alerts=new Function('baseclass','rpc','session','M',source)(base,rpc,session,M);
                    new Function('baseclass','TrafficAlert','L',preload)(base,alerts,L);
                    document.dispatchEvent(new Event('luci-loaded'));
                }''',sources+[lang])
                page.wait_for_selector('.mud-traffic-alert')
                assert page.locator('.mud-traffic-alert button').count()==2
                assert page.evaluate("session.getLocalData('preload').includes('preload.unisoc-traffic-alert')")
                assert page.evaluate('fetches===1&&reads===1&&rpcWrites===0')
                assert page.locator('.mud-dlg').evaluate('(e)=>e.getBoundingClientRect().width<=innerWidth-20')
                assert page.locator('.mud-dlg').evaluate('(e)=>e.scrollWidth<=e.clientWidth+1')
                if a.output and lang=='zh':
                    a.output.mkdir(parents=True,exist_ok=True)
                    page.screenshot(path=str(a.output/f'{a.repository.name}-{width}.png'))
                # Stale replies cannot resurrect an old SIM, nor recreate the modal on each sample.
                page.evaluate("document.querySelector('.mud-traffic-alert').dataset.instance='original';emit({...packet(),revision:2})")
                page.wait_for_timeout(60)
                assert page.locator('.mud-traffic-alert').get_attribute('data-instance')=='original'
                page.evaluate("emit({available:false,boot:'boot',event_id:'process',revision:3})")
                page.wait_for_selector('.mud-traffic-alert',state='detached')
                page.evaluate("emit(packet('cutoff',0,'stale',1))")
                page.wait_for_timeout(60);assert page.locator('.mud-traffic-alert').count()==0
                # A higher-priority settings dialog delays, rather than loses, a valid warning.
                page.evaluate("document.body.insertAdjacentHTML('beforeend','<div id=other class=mud-dlg-wrap><section class=mud-dlg>Settings</section></div>');emit(packet('pending',0,'fresh',4))")
                page.wait_for_timeout(60);assert page.locator('.mud-traffic-alert').count()==0
                page.evaluate("document.querySelector('#other').remove()")
                page.wait_for_selector('.mud-traffic-alert')
                page.keyboard.press('Escape');page.wait_for_selector('.mud-traffic-alert',state='detached')
                page.evaluate("emit(packet('pending',0,'fresh',5))")
                page.wait_for_timeout(60);assert page.locator('.mud-traffic-alert').count()==0
                assert page.evaluate('rpcWrites===0')
                page.evaluate("hiddenTest=true;document.dispatchEvent(new Event('visibilitychange'))")
                assert page.evaluate('alerts.state===null')
                before=page.evaluate('fetches');page.wait_for_timeout(100)
                assert page.evaluate('fetches')==before
                page.evaluate("hiddenTest=false;document.dispatchEvent(new Event('visibilitychange'));window.dispatchEvent(new Event('pageshow'))")
                page.wait_for_function('pending.length===1')
                assert page.evaluate('fetches')==before+1
                # Closed-loop confirmation changes identity; malicious plan names remain inert.
                page.evaluate("emit({...packet('cutoff',0,'confirmed',6),notice:{...packet('cutoff',0,'confirmed',6).notice,plan:'<img src=x onerror=alert(1)>'}})")
                page.wait_for_selector('.mud-traffic-alert')
                assert page.locator('.mud-traffic-alert img').count()==0
                page.locator('.mud-ta-details').click();page.wait_for_url('**/admin/modem/traffic')
                assert page.evaluate("sessionStorage.getItem('modem-view-slot')==='0'||sessionStorage.getItem('mu300-view-choice')==='0'")
                assert not errors,errors
                page.close()
        # Visibility resumes once; an auth denial must not become an RPC/retry storm.
        page=browser.new_page()
        page.route('http://fixture/**',lambda r:r.fulfill(body='<html><body></body></html>',content_type='text/html'))
        page.goto('http://fixture/')
        page.evaluate('''source=>{
          window.calls=0;window.L={loaded:true};
          const rpc={getSessionID:()=> 'abcdef',getBaseURL:()=>'/ubus/',declare:()=>()=>Promise.resolve({})};
          const session={getLocalData:()=>[],setLocalData:()=>{}},M={injectCss(){},uiLanguage:()=> 'zh'};
          window.fetch=async()=>{calls++;return {status:403,ok:false};};
          window.a=new Function('baseclass','rpc','session','M',source)({extend:o=>o},rpc,session,M);a.start();a.start();
        }''',sources[1])
        page.wait_for_function('a.denied===true');page.wait_for_timeout(1100)
        assert page.evaluate('calls===1')
        browser.close()
    print('PASS real global preload: CPU page, 3 languages, desktop/mobile, SSE, stale slots, priority, dismissal, details and no network writes')

if __name__=='__main__': main()
