"""Compare all changed literal checks and captures under a real interpreter."""
import argparse
import json
import re
import subprocess
import test_ucode_whole_match as scan


def main():
    p=argparse.ArgumentParser();p.add_argument('--ucode',required=True);a=p.parse_args()
    patterns=[]
    for name,text in scan.ucode_sources():
        if name.endswith('.patch'):continue
        for m in re.finditer(r'(?<![\w.$])whole\(',text):
            args=scan.call_args(text,m.end()-1)
            if len(args)>1 and scan.ANCHORED.match(args[1].strip()):patterns.append(args[1].strip())
    values=['','0','1','10','123','-1','1.5','sim1','wan','wlan0','phy0','cpu0','state0','CN','70','120','23:59',
            '2026-12-09','867530012345678','8986001234567890123','sipa_eth0','/dev/stty_nr1','/run/mu300-at',
            '+CPIN: READY','AT+SPACTCARD=1;+CPIN?','AT+SPACTCARD=0;+CEREG?','+ECIND: 3,1,25',
            '+CEREG: 1,"a","b",11','psk2+ccmp','aa:bb:cc:dd:ee:ff','a:1','A=1']
    code='function whole'+scan.BODY+'\nlet patterns=['+','.join(patterns)+'];let values='+json.dumps(values)+';\n'
    code+=r'''
let checked=0;
for(let round=0;round<50;round++)for(let re in patterns)for(let value in values) {
 let original=match(value,re), result=whole(value,re);
 if(sprintf('%J',original)!=sprintf('%J',result))die('ordinary input changed');
 checked++;
 for(let bad in [value+'\nAT+CFUN=0','junk\n'+value,value+'\n',value+'\r\nother']) {
  let raw=match(bad,re), full=whole(bad,re);
  if((full!=null)!=(raw!=null && raw[0]===bad))die('partial match accepted');
  checked++;
 }
}
printf('patterns=%d comparisons=%d plain_multiline=%J\n',length(patterns),checked,match("123\nAT+CFUN=0",/^[0-9]+$/));
'''
    result=subprocess.run([a.ucode,'-g','1000','-e',code],text=True,capture_output=True,timeout=90)
    print(result.stdout,end='')
    if result.returncode:raise RuntimeError(result.stderr)


if __name__=='__main__':main()
