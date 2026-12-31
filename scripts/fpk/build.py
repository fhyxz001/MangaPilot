"""使用官方 fnpack 和仓库图标生成独立飞牛应用包。"""

import argparse
import json
import shutil
import subprocess
import tempfile
from pathlib import Path

from PIL import Image

HERE = Path(__file__).resolve().parent
LOGO = HERE.parents[1] / 'frontend/public/logo.png'


def stage(root: Path) -> None:
    """只复制包模板，统一 Windows 换行并生成飞牛规定的回调和图标。"""
    template = HERE / 'package'
    for source in template.rglob('*'):
        if source.is_file():
            path = root / source.relative_to(template)
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(source.read_text(encoding='utf-8').rstrip().encode() + b'\n')

    cmd = root / 'cmd'
    for action in ('install', 'upgrade', 'config', 'uninstall'):
        (cmd / f'{action}_init').write_bytes(b'#!/bin/bash\nexit 0\n')
    (cmd / 'uninstall_callback').write_bytes(b'#!/bin/bash\nexit 0\n')
    for action in ('upgrade', 'config'):
        shutil.copyfile(cmd / 'install_callback', cmd / f'{action}_callback')
    for executable in [*cmd.iterdir(), root / 'app/prepare.sh']:
        executable.chmod(0o755)
    shutil.copyfile(root / 'wizard/install', root / 'wizard/config')
    for file in ('wizard/install', 'config/privilege', 'config/resource', 'app/ui/config'):
        json.loads((root / file).read_bytes())

    # 安装回调运行前供应用中心校验的基础编排，仅包含应用私有目录。
    docker = root / 'app/docker'
    shutil.copyfile(docker / 'base.yaml', docker / 'docker-compose.yaml')
    images = root / 'app/ui/images'
    images.mkdir()
    with Image.open(LOGO) as logo:
        for size, filename in [(64, 'ICON.PNG'), (256, 'ICON_256.PNG')]:
            logo.convert('RGBA').resize((size, size), Image.Resampling.LANCZOS).save(root / filename)
            shutil.copyfile(root / filename, images / f'icon_{size}.png')


def main() -> None:
    """在临时目录打包；签名模式仅使用 fnpack 已导入的证书。"""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--fnpack', default='fnpack', help='官方 fnpack 1.3.4 可执行文件')
    parser.add_argument('--signed', action='store_true', help='使用 fnpack 本地证书正式签名')
    parser.add_argument('--output', type=Path, default=HERE / 'dist')
    args = parser.parse_args()
    tool = shutil.which(args.fnpack)
    if not tool:
        parser.error('未找到 fnpack，请用 --fnpack 指定官方工具路径')
    with tempfile.TemporaryDirectory(prefix='mangapilot-fpk-') as temp:
        root = Path(temp)
        stage(root)
        command = [str(Path(tool).resolve()), 'build']
        if not args.signed:
            command.append('--nosign')
        subprocess.run(command, cwd=root, check=True)
        args.output.mkdir(parents=True, exist_ok=True)
        target = args.output / ('mangapilot.fpk' if args.signed else 'mangapilot-debug.fpk')
        shutil.copyfile(root / 'mangapilot.fpk', target)
        print(target.resolve())


if __name__ == '__main__':
    main()
