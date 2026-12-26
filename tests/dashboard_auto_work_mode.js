// Exercise the lock page's auto-mode component without RPC/modem access.
const fs = require('fs'), path = require('path'), assert = require('assert');
const repo = path.resolve(process.argv[2] || '.');
const family = fs.existsSync(path.join(repo,'openwrt/luci-app-t551m')) ? 't551m' : 'mu300';
const base = path.join(repo,'openwrt/luci-app-'+family,'htdocs/luci-static/resources');
const L = {env:{lang:'zh'}};
const common = new Function('rpc','baseclass','L',fs.readFileSync(path.join(base,'mu300/common.js'),'utf8'))(
    {declare:()=>()=>Promise.resolve({})},{extend:x=>x},L);
const source = fs.readFileSync(path.join(base,'mu300/auto-mode.js'),'utf8');

function element(tag) {
    return {
        tag, children:[], classList:{add(){},remove(){}},
        append(...children) { this.children.push(...children); },
        replaceChildren() { this.children=[]; },
        setAttribute(key,value) { this[key]=value; }
    };
}

(async function() {
    for (const lang of ['zh','en','tr']) for (const def of [undefined,'134','152'])
        for (const value of [undefined,'default','134','152','invalid']) {
            L.env.lang=lang;
            const nodes=[], calls=[];
            const document={createElement(tag) {
                const el=element(tag);nodes.push(el);return el;
            }};
            let respond;
            const settings=new Promise(resolve=>{respond=resolve;});
            const rpc={declare:spec=>(...args)=>{
                calls.push([spec.object,spec.method,...args]);
                return spec.method==='get'?settings:Promise.resolve();
            }};
            const AutoMode=new Function('baseclass','rpc','M','document',source)({extend:x=>x},rpc,common,document);
            const root=element('div');
            let save;
            const control=AutoMode.attach(root,(_,apply)=>{save=apply;});
            const select=nodes.find(n=>n.id==='mud-auto-mode-select');
            const button=nodes.find(n=>n.tag==='button');
            control.update({label:'auto'},false);
            assert(!root.hidden && select.disabled && button.disabled);
            respond({auto_work_mode_default:def,auto_work_mode:value});
            await settings;
            assert(!select.disabled && !button.disabled);
            control.update({label:'auto'},true);
            assert(select.disabled && button.disabled);
            control.update({label:'auto'},false);
            assert(!root.hidden && !select.disabled && !button.disabled);
            assert.deepStrictEqual(select.children.map(o=>o.value),['default','134','152']);
            assert(select.children[0].textContent.includes(def || '152'));
            const expected=['134','152'].includes(value)?value:'default';
            assert.strictEqual(select.value,expected);
            if (lang!=='zh') for (const node of nodes)
                assert(!/[\u3400-\u9fff]/.test(node.textContent || ''),node.textContent);

            const draft={default:'134','134':'152','152':'default'}[expected];
            select.value=draft;
            button.onclick();
            assert.deepStrictEqual(calls,[['uci','get','unisoc_modem','main']]);
            await save();
            assert.deepStrictEqual(calls.slice(1),[
                ['uci','set','unisoc_modem','main',{auto_work_mode:draft}],
                ['uci','commit','unisoc_modem']
            ]);
        }
    console.log('PASS: automatic-mode defaults, overrides, deferred save and three languages ('+family+')');
})().catch(e=>{console.error(e);process.exit(1);});
