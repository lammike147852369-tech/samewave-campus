"""Background video worker: re-encodes queued Square videos one at a time (see campus/videos.py).

In production it runs as the samewave-video systemd service, with its own memory and CPU limits,
so a heavy video can never slow down or stop the website. Logs carry no names or file contents.
"""
import logging
import time
from django.core.management.base import BaseCommand
from django.db import close_old_connections
from campus import videos
from campus.services import get_service

logger = logging.getLogger(__name__)


class Command(BaseCommand):
    help = '广场视频后台处理：逐个转码排队中的视频'

    def add_arguments(self, parser):
        parser.add_argument('--once', action='store_true', help='处理完当前队列后退出')
        parser.add_argument('--idle', type=float, default=3.0, help='队列为空时的等待秒数')

    def handle(self, *args, **options):
        if not videos.tools():
            self.stderr.write('找不到 ffmpeg 或 ffprobe，视频处理无法运行。')
            raise SystemExit(1)
        app = get_service()
        self.stdout.write('视频处理已启动')
        while True:
            close_old_connections()
            try:
                busy = videos.process_next(app)
            except Exception as exc:  # keep running; the video stays queued and is retried
                logger.error('Video worker error: %s', type(exc).__name__)
                busy = False
                time.sleep(10)
            if not busy:
                if options['once']:
                    return
                time.sleep(options['idle'])
