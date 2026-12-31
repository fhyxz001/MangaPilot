"""在隔离目录运行飞牛回调，不启动 Docker，不读取实际书库。"""

import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path

import yaml
from PIL import Image

from build import stage


class FpkTests(unittest.TestCase):
    """验证应用中心元数据及授权变更后的真实编排文件。"""

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(dir=Path(__file__).parent)
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        stage(self.root)
        self.compose = self.root / 'app/docker/docker-compose.yaml'
        self.bash = os.environ.get('BASH_EXE', 'bash')
        self.home = subprocess.check_output([self.bash, '-c', 'pwd -P'], cwd=self.root, encoding='utf-8').strip()
        # 测试卷放在临时目录，无需在宿主机根目录创建 /vol1。只替换卷根位置。
        script = self.root / 'app/prepare.sh'
        body = script.read_text(encoding='utf-8')
        self.assertIn('^/vol[0-9]+/', body)
        script.write_bytes(body.replace('^/vol[0-9]+/', '^"$PWD"/vol[0-9]+/').encode())

    def run_hook(self, grants='', hook='install_callback', *, success=True, **wizard):
        """按飞牛环境运行回调并读取 Docker Compose。"""
        env = dict(os.environ, TRIM_APPDEST=self.home + '/app', TRIM_PKGVAR=self.home + '/var',
                   TRIM_DATA_ACCESSIBLE_PATHS=grants, TRIM_TEMP_LOGFILE=self.home + '/error', **wizard)
        result = subprocess.run([self.bash, 'cmd/' + hook, 'start'], cwd=self.root, env=env)
        self.assertEqual(result.returncode, 0 if success else 1)
        if not success:
            self.assertTrue((self.root / 'error').read_bytes())
        return yaml.safe_load(self.compose.read_bytes())['services']['mangapilot']

    def test_install(self):
        meta = dict(line.split('=', 1) for line in (self.root / 'manifest').read_text(encoding='utf-8').splitlines())
        entry = json.loads((self.root / 'app/ui/config').read_bytes())['.url'][meta['desktop_applaunchname']]
        self.assertEqual(meta['service_port'], entry['port'])
        self.assertEqual(meta['platform'], 'x86')
        for size in (64, 256):
            with Image.open(self.root / 'app/ui' / entry['icon'].format(size)) as image:
                self.assertEqual(image.size, (size, size))
        service = self.run_hook()
        self.assertEqual(service['ports'], ['${TRIM_SERVICE_PORT:?}:3000'])
        self.assertEqual(service['image'], 'ghcr.io/fhyxz001/mangapilot:latest')
        self.assertIn('${TRIM_PKGVAR:?}/doujin:/doujin:ro', service['volumes'])
        for name in ['config', 'doujin', 'data/library', 'data/staging', 'data/downloads', 'data/quarantine']:
            self.assertTrue((self.root / 'var' / name).is_dir())

    def test_update_and_revoke(self):
        names = ['漫画 1', 'Doujinshi', "115's $HOME"]
        for name in names:
            (self.root / 'vol1' / name).mkdir(parents=True)
        grants = ':'.join(self.home + '/vol1/' + name for name in names)
        service = self.run_hook(grants, hook='config_callback', wizard_library='漫画 1', wizard_library_mode='rw')
        library, doujin, remote = service['volumes'][2:]
        self.assertEqual(library['target'], '/data/library')
        self.assertIs(library['read_only'], False)
        self.assertEqual(doujin['target'], '/doujin')
        self.assertIs(doujin['read_only'], True)
        self.assertEqual(remote['source'], self.home + "/vol1/115's $$HOME")
        self.assertEqual(remote['source'], remote['target'])
        self.assertIs(remote['read_only'], True)
        for volume in (library, doujin, remote):
            self.assertEqual(volume['bind'], {'propagation': 'rslave', 'create_host_path': False})
        updated = self.run_hook(grants, hook='upgrade_callback', wizard_library='漫画 1')
        self.assertIs(updated['volumes'][2]['read_only'], True)
        self.assertEqual(len(self.run_hook(hook='main')['volumes']), 3)
        self.assertNotIn('/vol1/', self.compose.read_text(encoding='utf-8'))

    def test_invalid_grants_do_not_publish_partial_mounts(self):
        base = self.home + '/vol1'
        for name in ('Manga/child', 'other/Manga'):
            (self.root / 'vol1' / name).mkdir(parents=True)
        self.run_hook()
        initial = self.compose.read_bytes()
        for invalid in ('/etc', base + '/missing', base + '/Manga/../other', base + '/Manga\nextra',
                        base + '/Manga:' + base + '/other/Manga', base + '/Manga:' + base + '/Manga/child'):
            self.run_hook(invalid, success=False)
            self.assertEqual(initial, self.compose.read_bytes())
        self.run_hook(success=False, wizard_library='Doujinshi')
        self.run_hook(success=False, wizard_library_mode='unexpected')


if __name__ == '__main__':
    unittest.main()
