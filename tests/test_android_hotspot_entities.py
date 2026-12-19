"""Execute the actual Android SSID/PSK extraction assignments offline."""
import html
import shlex
from helpers import TOP, ShellTest

class AndroidHotspotEntities(ShellTest):
    def test_ssid_and_password_decode_xml_once(self):
        samples=["Plain WiFi", "Kano's & <WiFi>", 'A "quoted" name', 'literal &quot; and &amp;', '中文热点', 'bare & unquoted']
        for shell in self.each_shell():
            for name in samples:
                psk="key'&<literal>&quot;1234"
                encode=lambda s:html.escape(s,quote=False).replace('"','&quot;').replace("'",'&apos;')
                xml=self.tmp/'wifi.xml'
                wrapped=encode(name) if name.startswith('bare ') else '&quot;'+encode(name)+'&quot;'
                xml.write_text('<string name="WifiSsid">'+wrapped+'</string>\n'+
                               '<string name="Passphrase">'+encode(psk)+'</string>\n')
                for relative,variables in (('tools/android-install.sh',('ssid','psk')),('desktop/android-image.sh',('SSID','WIFI_KEY'))):
                    text=(TOP/relative).read_text()
                    assignments=[line.strip() for line in text.splitlines() if line.lstrip().startswith(variables) and 'sed -n' in line]
                    body='X='+shlex.quote(str(xml))+'\n'+'\n'.join(assignments)+'\nprintf "%s\n%s\n" "$'+variables[0]+'" "$'+variables[1]+'"\n'
                    result=self.sh(shell,body)
                    self.assertEqual((result.returncode,result.stdout),(0,name+'\n'+psk+'\n'),(relative,result.stderr))

if __name__=='__main__':
    import unittest
    unittest.main()
