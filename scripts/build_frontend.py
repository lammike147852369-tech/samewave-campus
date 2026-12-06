"""Build the Next.js static client using the available Node runtime."""
import os
import shutil
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def main():
    node = os.environ.get('NODE_BINARY') or shutil.which('node')
    bundled = Path.home() / '.cache/codex-runtimes/codex-primary-runtime/dependencies/node/bin/node'
    if not node and bundled.is_file():
        node = str(bundled)
    cli = ROOT / 'frontend/node_modules/next/dist/bin/next'
    if not node or not cli.is_file():
        raise SystemExit('请先安装 Node.js，并在 frontend 目录运行 pnpm install --frozen-lockfile。')
    env = dict(os.environ, NEXT_TELEMETRY_DISABLED='1')
    env['PATH'] = str(Path(node).parent) + os.pathsep + env.get('PATH', '')
    subprocess.run([node, str(cli), 'build', '--webpack'], cwd=ROOT / 'frontend', env=env, check=True)


if __name__ == '__main__':
    main()
