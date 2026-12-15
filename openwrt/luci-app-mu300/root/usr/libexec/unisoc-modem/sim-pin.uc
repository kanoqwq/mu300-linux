// SIM PIN/PUK commands use the existing scoped AT owner, never AT history.
function digits(s, min, max) {
    return type(s)=='string' && length(s)>=min && length(s)<=max && !match(s,/[^0-9]/);
}
function state(reply) {
    let m=match(reply || '', /\+CPIN: *([^\r\n]+)/);
    let value=m?trim(m[1]):'UNKNOWN';
    return value in ['READY','SIM PIN','SIM PUK','SIM PIN2','SIM PUK2']?value:'UNKNOWN';
}
function good(reply) { return !!match(reply || '', /(^|[\r\n])OK([\r\n]|$)/) && !match(reply || '', /ERROR/); }
function failure(reply) {
    let m=match(reply || '', /\+CME ERROR: *([0-9]+)/);
    // Do not return an echoed command or user-supplied credentials.
    return {ok:0,error:m?'CME '+m[1]:'SIM PIN 操作失败，请检查卡槽状态后重试'};
}
function retries(at, name) {
    let reply=at('AT+CPINR="'+name+'"');
    if (!good(reply)) return null;
    for (let line in split(reply || '', '\n')) {
        let m=match(trim(line), /^\+CPINR: *"?([^",]+)"?, *([0-9]+)(, *([0-9]+))? *$/);
        if (m && trim(m[1])==name)
            return {remaining:int(m[2]),total:m[4]!=null?int(m[4]):null};
    }
    return null;
}
function snapshot(at, reply) {
    if (!good(reply)) return failure(reply);
    let enabled=null,lock=at('AT+CLCK="SC",2');
    if (good(lock)) for (let line in split(lock || '', '\n')) {
        let m=match(trim(line),/^\+CLCK: *([01]) *(,.*)?$/);
        if (m) enabled=m[1]=='1';
    }
    return {ok:1,state:state(reply),enabled:enabled,retries:{
        pin:retries(at,'SIM PIN'),puk:retries(at,'SIM PUK')
    }};
}
export function handle(method, args, at) {
    if (!(args.slot in ['0','1'])) return {ok:0,error:'SIM 卡槽无效'};
    if (method=='sim_pin_get') {
        let reply=at('AT+CPIN?');
        return snapshot(at,reply);
    }
    if (method in ['sim_pin_set','sim_pin_change']) {
        if (!digits(args.pin,4,8) ||
            (method=='sim_pin_set' && type(args.enabled)!='bool') ||
            (method=='sim_pin_change' && !digits(args.new_pin,4,8)))
            return {ok:0,error:'PIN 应为 4–8 位数字'};
        let before=at('AT+CPIN?');
        if (!good(before)) return failure(before);
        if (state(before)!='READY') return {ok:0,error:'请先解锁 SIM，再修改 PIN 设置'};
        let command=method=='sim_pin_set'?
            'AT+CLCK="SC",'+(args.enabled?'1':'0')+',"'+args.pin+'"':
            'AT+CPWD="SC","'+args.pin+'","'+args.new_pin+'"';
        let reply=at(command);
        return good(reply)?{ok:1}:failure(reply);
    }
    if (method!='sim_pin_unlock') return {ok:0,error:'未知操作'};
    if (!(args.kind in ['SIM PIN','SIM PUK']) || !digits(args.pin,args.kind=='SIM PUK'?8:4,8) ||
        (args.kind=='SIM PUK' && !digits(args.new_pin,4,8))) return {ok:0,error:'PIN 应为 4–8 位数字，PUK 应为 8 位数字'};
    let before=at('AT+CPIN?');
    if (!good(before)) return failure(before);
    if (state(before)!=args.kind) return {ok:0,error:'SIM 锁定状态已变化，请重新检查'};
    let reply=at('AT+CPIN="'+args.pin+'"'+(args.kind=='SIM PUK'?',"'+args.new_pin+'"':''));
    if (!good(reply)) return failure(reply);
    // The UI reads counters and facility state in a separate bounded request.
    return {ok:1,state:state(at('AT+CPIN?'))};
};
