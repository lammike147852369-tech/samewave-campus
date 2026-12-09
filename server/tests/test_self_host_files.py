"""The example self-host files keep the video worker separate from the web app, with limits."""
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def read(name):
    return (ROOT / name).read_text()


class VideoWorkerFilesTest(unittest.TestCase):
    def test_video_worker_runs_alone_with_limits_as_the_app_user(self):
        service, unit = read('deploy/self-host/samewave-video.service'), read('deploy/self-host/samewave.service')
        self.assertIn('ExecStart=/srv/samewave/venv/bin/python manage.py campus_video_worker', service)
        for line in ('MemoryMax=450M', 'MemorySwapMax=0', 'CPUQuota=80%', 'Nice=15', 'Restart=always'):
            self.assertIn(line, service)
        for line in ('User=samewave', 'Group=samewave', 'ReadWritePaths=/srv/samewave/shared/runtime',
                     'ProtectSystem=strict', 'NoNewPrivileges=true'):
            self.assertIn(line, service)
            self.assertIn(line, unit)

    def test_setup_release_and_backup_know_about_videos(self):
        setup, release = read('deploy/self-host/setup.sh'), read('deploy/self-host/release.sh')
        self.assertIn(' ffmpeg ', setup)
        self.assertIn('samewave-video.service', setup)
        self.assertIn('systemctl restart samewave-video', release)
        self.assertIn('samewave-video service is missing', release)  # refuses to deploy without it
        self.assertIn('--exclude="$PHOTOS_DIR/square-video-incoming"', read('deploy/self-host/backup.sh'))
        self.assertNotIn('square/videos', read('deploy/self-host/Caddyfile'))  # 4 MiB pieces fit the normal limit

    def test_readme_and_env_example_describe_videos(self):
        self.assertIn('ffmpeg', read('README.md'))
        self.assertIn('campus_video_worker', read('README.md'))
        self.assertIn('CAMPUS_VIDEO_WORKER', read('.env.example'))


if __name__ == '__main__':
    unittest.main()
