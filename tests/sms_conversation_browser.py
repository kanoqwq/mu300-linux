"""Production SMS page and RPC declarations; synthetic inbox, no device access.

Run directly with Python + Playwright. Tests are shared with the MU300/Pro ports.
"""
from pathlib import Path
import json
import re
from playwright.sync_api import sync_playwright

TOP = next(p for p in Path(__file__).resolve().parents if (p/'openwrt').is_dir())
E5 = (TOP/'openwrt/luci-app-t551m').is_dir()
RES = TOP/'openwrt'/('luci-app-t551m' if E5 else 'luci-app-mu300')/'htdocs/luci-static/resources'
SOURCE = (RES/'view/mu300/sms.js').read_text(encoding='utf-8')
COMMON = (RES/'mu300/common.js').read_text(encoding='utf-8')
RPC_SOURCE = (RES.parents[2]/'root/usr/libexec/rpcd/mu300dash').read_text(encoding='utf-8')
SCHEMAS = {name: json.loads(re.search(r'"'+name+r'":\s*(\{[^}]+\})',RPC_SOURCE).group(1))
           for name in ('sms_list','sms_delete')}


def evaluate(page, script, *args):
    if not args and ';' in script and not script.lstrip().startswith('() =>'):
        script = '() => {' + script + '}'
    return page.evaluate(script, *args)


def setup(browser, width=1280):
    page = browser.new_page(viewport={'width': width, 'height': 950})
    page.route('https://**/*', lambda route: route.abort())
    page.set_content('<main></main>')
    page.add_style_tag(content='body{font:14px sans-serif;margin:16px}button{font:inherit}main{max-width:1180px;margin:auto}')
    evaluate(page, '''([source, common, e5, schemas]) => {
        window.slot = '0'; window.e5 = e5;
        window.rows = Array.from({length:61}, (_,i)=>({id:String(1000000000+i),card:0,
            sim:'SIM1',peer:'10086',dir:i%2?'mo':'mt',status:'read',
            time:'2026-12-24 12:00:00',preview:'message '+i}));
        rows.push(...Array.from({length:3},(_,i)=>({id:String(2000000000+i),card:1,
            sim:'SIM2',peer:'10086',dir:'mt',status:'read',preview:'other SIM'})));
        rows.push({id:'3000000000',card:0,peer:'10010',dir:'mt',status:'read',preview:'other peer'});
        window.attempts=[];window.deleted=[];window.notices=[];window.dialogs=[];
        window.listPages=[];window.activeDeletes=0;window.maxActive=0;
        window.choice='local';window.holdChoice=false;window.failAfter=null;
        window.badPage=0;window.rejectDelete=false;window.badReply=false;
        window.list = (page, scope) => {
            page=Number(page); let own=e5?rows:rows.filter(m=>String(m.card)===scope);
            return {total:own.length,pages:Math.max(1,Math.ceil(own.length/10)),
                msgs:structuredClone(own.slice((page-1)*10,page*10))};
        };
        window.rpc={declare:opts=>(...args)=>{
            if(schemas[opts.method]) {
                if(JSON.stringify(opts.params)!==JSON.stringify(Object.keys(schemas[opts.method])) ||
                   args.length!==opts.params.length || args.some(v=>typeof v!=='string'))
                    throw Error('RPC argument mismatch');
            }
            if(opts.method==='sms_list') {
                listPages.push(args);return Promise.resolve(Number(args[0])===badPage?
                    {ok:0,error:'list failed'}:list(args[0],args[1]));
            }
            if(opts.method==='sms_delete') {
                attempts.push(args);activeDeletes++;maxActive=Math.max(maxActive,activeDeletes);
                return Promise.resolve().then(()=>{
                    if(rejectDelete)throw Error('transport failed');
                    if(badReply)return {};
                    if(failAfter!==null&&deleted.length===failAfter)return {ok:0,error:'SIM refused'};
                    const idx=rows.findIndex(m=>m.id===args[0]&&(e5||String(m.card)===args[2]));
                    if(idx<0)return {ok:0,error:'not found'};
                    rows.splice(idx,1);deleted.push(args);return {ok:1};
                }).finally(()=>activeDeletes--);
            }
            return Promise.resolve({});
        }};
        const L={env:{lang:'zh'},resource:p=>'https://offline.invalid/'+p,
            resolveDefault:p=>Promise.resolve(p).catch(()=>null),bind:(f,o)=>f.bind(o)};
        const base={extend:x=>x};
        const actual=new Function('rpc','baseclass','L',common)(rpc,base,L);
        window.actualCommon=actual;window.luciEnv=L.env;
        window.M={injectCss:()=>actual.injectCss(),watchSms(){},localize(){},
            translate:s=>s,esc:s=>String(s??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c])),
            selectedSlot:()=>slot,simSelector(){},callSmsJob:()=>Promise.resolve({}),
            callSmsList:p=>Promise.resolve(list(p,slot)),
            callSmsShow:()=>Promise.resolve({ok:1,text:'from: test\\n---\\nbody'}),
            toast:(text,opts)=>notices.push({text,...opts}),busy:(btn,on)=>btn.disabled=on,
            choiceBox:(title,text,options)=>{
                dialogs.push({title,text,options});
                return holdChoice?new Promise(resolve=>window.resolveChoice=resolve):Promise.resolve(choice);
            }};
        const E=(tag,attrs)=>{let el=document.createElement(tag);Object.entries(attrs||{}).forEach(([k,v])=>el.setAttribute(k,v));return el;};
        window.app=new Function('view','poll','M','L','E','rpc',source)(base,{add(){}},M,L,E,rpc);
        if(app.watchJob)app.watchJob=()=>{};
        document.querySelector('main').appendChild(app.render());
    }''', [SOURCE, COMMON, E5, SCHEMAS])
    page.add_style_tag(content=(RES/'view/mu300/sms.css').read_text(encoding='utf-8'))
    page.wait_for_selector('.mud-conv')
    if E5:
        evaluate(page, "document.querySelector('#mud-sms-filter').value='0'; app._sig=null; return app.reload()")
    evaluate(page, "app.open('10086')")
    return page


def entire_history(page):
    evaluate(page, 'app.delConversation()')
    assert evaluate(page, 'deleted.length') == 61, 'must include history beyond the normal 50-message view'
    assert evaluate(page, 'rows.length') == 4
    assert evaluate(page, "deleted.every(a=>a[1]==='0'&&(e5?a.length===2:a[2]==='0'))")
    assert evaluate(page, 'maxActive') == 1
    assert evaluate(page, "listPages.some(a=>Number(a[0])>5)")
    assert evaluate(page, "notices.some(n=>n.type==='success')")
    assert page.locator('#mud-sms-delete-conversation').is_disabled()


def sim_failure_and_retry(page):
    evaluate(page, "choice='sim';failAfter=2;return app.delConversation()")
    assert evaluate(page, 'deleted.length') == 2
    assert evaluate(page, 'attempts.length') == 3, 'stop after the first failed deletion'
    assert evaluate(page, "deleted.every(a=>a[1]==='1')")
    assert evaluate(page, "notices.some(n=>n.type==='error'&&n.text.includes('2/61'))")
    assert page.locator('#mud-sms-delete-conversation').is_enabled()
    evaluate(page, 'failAfter=null;return app.delConversation()')
    assert evaluate(page, 'deleted.length') == 61
    assert evaluate(page, 'rows.length') == 4


def cancel_duplicate_and_new_arrival(page):
    evaluate(page, "choice=null;return app.delConversation()")
    assert evaluate(page, 'attempts.length') == 0
    assert page.locator('#mud-sms-delete-conversation').is_enabled()
    page.locator('#mud-sms-text').fill('keep this draft')
    evaluate(page, 'holdChoice=true;window.pending=app.delConversation();app.delConversation()')
    page.wait_for_function('dialogs.length===2')
    evaluate(page, "rows.push({id:'4000000000',card:0,peer:'10086',dir:'mt',status:'unread',preview:'new arrival'});resolveChoice('local')")
    evaluate(page, 'pending')
    assert evaluate(page, 'deleted.length') == 61
    assert evaluate(page, "rows.some(m=>m.id==='4000000000')"), 'arrivals after the snapshot must survive'
    assert evaluate(page, 'dialogs.length') == 2, 'double click must not open a second confirmation'
    assert page.locator('#mud-sms-text').input_value() == 'keep this draft'


def changed_scope(page):
    evaluate(page, 'holdChoice=true;window.pending=app.delConversation()')
    page.wait_for_function('dialogs.length===1')
    evaluate(page, "if(e5)document.querySelector('#mud-sms-filter').value='1';else slot='1';resolveChoice('sim')")
    evaluate(page, 'pending')
    assert evaluate(page, 'attempts.length') == 0
    assert evaluate(page, "notices.some(n=>n.type==='error')")


def rpc_faults(page):
    evaluate(page, 'badPage=3;return app.delConversation()')
    assert evaluate(page, 'attempts.length') == 0
    assert evaluate(page, 'dialogs.length') == 0
    evaluate(page, 'badPage=0;badReply=true;return app.delConversation()')
    assert evaluate(page, 'deleted.length') == 0
    assert evaluate(page, 'attempts.length') == 1, 'empty reply must never count as success'
    evaluate(page, 'badReply=false;rejectDelete=true;return app.delConversation()')
    assert evaluate(page, 'deleted.length') == 0
    assert page.locator('#mud-sms-delete-conversation').is_enabled()


def alternate_scope(page):
    if E5:
        evaluate(page, "document.querySelector('#mud-sms-filter').value='';app._sig=null;return app.reload()")
        expected = 64
    else:
        evaluate(page, "slot='1';app._sig=null;return app.reload()")
        expected = 3
    evaluate(page, "app.open('10086');return app.delConversation()")
    assert evaluate(page, 'deleted.length') == expected
    assert evaluate(page, "rows.some(m=>m.peer==='10010')")


def scope_changes_between_deletes(page):
    evaluate(page, '''() => {
        const declared=rpc.declare;
        rpc.declare=opts=>{
            const call=declared(opts);
            return (...args)=>call(...args).then(r=>{
                if(opts.method==='sms_delete' && deleted.length===1) {
                    if(e5)document.querySelector('#mud-sms-filter').value='1';else slot='1';
                }
                return r;
            });
        };
        return app.delConversation();
    }''')
    assert evaluate(page, 'deleted.length') == 1
    assert evaluate(page, 'attempts.length') == 1
    assert evaluate(page, "notices.some(n=>n.type==='error'&&n.text.includes('1/61'))")


def actual_confirmation_and_navigation(page):
    evaluate(page, "M.choiceBox=actualCommon.choiceBox;luciEnv.lang='en';window.pending=app.delConversation()")
    page.wait_for_selector('.mud-dlg-wrap')
    assert page.locator('.mud-dlg h4').inner_text() == 'Delete entire conversation'
    assert '61' in page.locator('.mud-dlg-msg').inner_text()
    page.get_by_role('button',name='Cancel',exact=True).click()
    evaluate(page, 'pending')
    assert evaluate(page, 'attempts.length') == 0
    evaluate(page, "luciEnv.lang='tr';window.pending=app.delConversation()")
    page.wait_for_selector('.mud-dlg-wrap')
    assert page.locator('.mud-dlg h4').inner_text() == 'Konuşmanın tamamını sil'
    page.keyboard.press('Escape')
    evaluate(page, 'pending')
    assert evaluate(page, 'attempts.length') == 0
    evaluate(page, "luciEnv.lang='zh';window.pending=app.delConversation()")
    page.wait_for_selector('.mud-dlg-wrap')
    evaluate(page, "document.querySelector('main').remove()")
    page.get_by_role('button',name='仅删本地',exact=True).click()
    evaluate(page, 'pending')
    assert evaluate(page, 'attempts.length') == 0


if __name__ == '__main__':
    tests = [entire_history, sim_failure_and_retry, cancel_duplicate_and_new_arrival,
             changed_scope, rpc_faults, alternate_scope, scope_changes_between_deletes,
             actual_confirmation_and_navigation]
    with sync_playwright() as pw:
        browser = pw.chromium.launch(headless=True)
        for test in tests:
            page = setup(browser)
            test(page)
            page.close()
            print('PASS', test.__name__)
        for width in (390,1280):
            page = setup(browser,width)
            assert evaluate(page, 'document.documentElement.scrollWidth<=innerWidth')
            assert page.locator('#mud-sms-delete-conversation').is_enabled()
            page.close()
            print('PASS layout', width)
        browser.close()
    print('All ten browser scenarios passed:', TOP.name)
