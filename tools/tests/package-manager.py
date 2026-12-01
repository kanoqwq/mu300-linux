"""Execute the stock LuCI shell dispatcher with recording package-manager stubs."""
import json
import os
from pathlib import Path
import runpy
import subprocess
import sys
import tempfile
import unittest

TOP = Path(__file__).resolve().parents[2]
API = runpy.run_path(str(TOP/'tools/stage-package-manager.py'))
STOCK = (Path(__file__).parent/'fixtures/package-manager-call.sh').read_text()


class PackageManager(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.path = self.root/'usr/libexec/package-manager-call'
        self.path.parent.mkdir(parents=True)
        self.path.write_text(STOCK)
        self.path.chmod(0o755)

    def invoke(self, arguments, apk=True, failure=0):
        API['stage'](self.root)
        stubs = self.root/'stubs'; stubs.mkdir(exist_ok=True)
        trace = self.root/'argv.json'
        recorder = ('#!'+sys.executable+'\nimport json,os,sys\n'
                    'open(os.environ["TRACE"],"w").write(json.dumps(sys.argv[1:]))\n'
                    'print("package manager output")\n'
                    'sys.exit(int(os.environ["RESULT"]))\n')
        for name in ('apk', 'opkg'):
            target=stubs/name;target.write_text(recorder);target.chmod(0o755)
        if not apk:
            (stubs/'apk').unlink()
        jshn = self.root/'jshn.sh'
        jshn.write_text('json_init() { :; }\n'
                        'json_add_int() { printf "%s=%s\\n" "$1" "$2"; }\n'
                        'json_add_string() { printf "%s=%s\\n" "$1" "$2"; }\n'
                        'json_dump() { :; }\n')
        text = self.path.read_text().replace('/usr/share/libubox/jshn.sh',str(jshn))
        text = text.replace('/usr/bin/apk',str(stubs/'apk'))
        text = text.replace('/tmp/ipkg.',str(self.root/'ipkg.'))
        script = self.root/'call';script.write_text(text)
        result = subprocess.run(['busybox','ash',str(script),*arguments],text=True,capture_output=True,
            env=dict(os.environ,PATH=str(stubs)+os.pathsep+os.environ['PATH'],
                     TRACE=str(trace),RESULT=str(failure)),check=True)
        return json.loads(trace.read_text()),result.stdout

    def test_stock_script_only_changes_the_apk_install_action(self):
        self.assertTrue(API['stage'](self.root))
        self.assertEqual(self.path.read_text(),STOCK.replace('action="add"','action="add --allow-untrusted"',1))
        self.assertEqual(self.path.stat().st_mode&0o777,0o755)
        self.assertFalse(API['stage'](self.root))
        subprocess.run(['busybox','ash','-n',str(self.path)],check=True)

    def test_repository_and_uploaded_package_installs(self):
        for package in ('luci-app-cloudflared','/tmp/my package.apk'):
            with self.subTest(package=package):
                args,response=self.invoke(['install',package])
                self.assertEqual(args,['add','--allow-untrusted',package])
                self.assertIn('code=0',response)

    def test_existing_options_and_untrusted_request(self):
        args,_=self.invoke(['install','--allow-untrusted','--force-overwrite','example'])
        self.assertEqual(args,['--force-overwrite','add','--allow-untrusted','example'])

    def test_other_apk_actions_retain_stock_arguments(self):
        cases=[(['update'],['update']),(['upgrade','example'],['upgrade','example']),
               (['remove','--force-removal-of-dependent-packages','example'],['-r','del','example']),
               (['list-installed'],['query','--fields','all','--format','json','--installed','--from','system','*']),
               (['list-available'],['query','--fields','all','--format','json','--available','*'])]
        for arguments,want in cases:
            with self.subTest(arguments=arguments):
                self.assertEqual(self.invoke(arguments)[0],want)

    def test_opkg_remains_unchanged(self):
        args,_=self.invoke(['install','example'],apk=False)
        self.assertEqual(args,['install','example'])

    def test_package_manager_failure_is_reported(self):
        args,response=self.invoke(['install','example'],failure=17)
        self.assertEqual(args,['add','--allow-untrusted','example'])
        self.assertIn('code=17',response)
        self.assertIn('stdout=package manager output',response)

    def test_unreviewed_upstream_layout_does_not_modify_the_file(self):
        changed=STOCK.replace('action="add"','action="new-command"')
        self.path.write_text(changed)
        with self.assertRaisesRegex(ValueError,'Unsupported LuCI APK install branch'):
            API['stage'](self.root)
        self.assertEqual(self.path.read_text(),changed)


if __name__ == '__main__':
    unittest.main()
