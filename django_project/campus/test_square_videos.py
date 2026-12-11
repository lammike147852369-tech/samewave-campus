"""Square videos: one or more tests for each owner-confirmed rule (2026-12-09)."""
import os
import subprocess
import tempfile
import unittest
from io import StringIO
from pathlib import Path
from unittest.mock import patch
from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.test import Client, TestCase
from . import videos
from .models import Post, SquarePicture, SquareVideo
from .test_api import StudentApiFixture
from .test_matching import POLICY, Student
from .test_square_pictures import other

FFMPEG = videos.tools()
needs_ffmpeg = unittest.skipUnless(FFMPEG, 'ffmpeg and ffprobe are required (scripts/verify.py refuses to run without them)')
_made = {}


def clip(seconds=2, size='640x360', rate=60, rotate=None, private=True, container='mov'):
    """A phone-like clip with sound; by default it carries a place (GPS), a device name and a date."""
    key = (seconds, size, rate, rotate, private, container)
    if key not in _made:
        ffmpeg = FFMPEG[0]
        with tempfile.TemporaryDirectory() as folder:
            raw, out = Path(folder) / ('raw.' + container), Path(folder) / ('out.' + container)
            codec = ['-c:v', 'libvpx-vp9', '-deadline', 'realtime', '-c:a', 'libopus'] if container == 'webm' \
                else ['-c:v', 'libx264', '-preset', 'ultrafast', '-c:a', 'aac']
            subprocess.run([ffmpeg, '-v', 'error', '-f', 'lavfi', '-i', f'testsrc=size={size}:rate={rate}:duration={seconds}',
                            '-f', 'lavfi', '-i', f'sine=frequency=440:duration={seconds}', *codec, '-shortest', str(raw)], check=True)
            command = [ffmpeg, '-v', 'error']
            if rotate:
                command += ['-display_rotation:v:0', str(rotate)]
            command += ['-i', str(raw), '-c', 'copy']
            if private:
                command += ['-metadata', 'location=+02.9440+101.8740/', '-metadata', 'creation_time=2026-12-01T10:00:00Z',
                            '-metadata:s:v:0', 'handler_name=SecretPhone 15']
            subprocess.run(command + [str(out)], check=True)
            _made[key] = out.read_bytes()
    return _made[key]


def facts(data):
    """ffprobe facts about MP4 bytes: codecs, size, frame rate and all metadata tags."""
    with tempfile.NamedTemporaryFile(suffix='.mp4') as f:
        f.write(data)
        f.flush()
        out = subprocess.run([FFMPEG[1], '-v', 'error', '-show_entries',
                              'format=format_name:format_tags:stream=codec_name,codec_type,width,height,avg_frame_rate:stream_tags',
                              '-of', 'json', f.name], capture_output=True, check=True)
    import json
    return json.loads(out.stdout)


class VideoFixture(StudentApiFixture):
    def setUp(self):
        super().setUp()
        env = patch.dict(os.environ, {**POLICY, 'CAMPUS_VIDEO_WORKER': 'service'})
        env.start()
        self.addCleanup(env.stop)
        stub = patch('campus.moderation.get_service', return_value=self.app)
        stub.start()
        self.addCleanup(stub.stop)

    def act(self, student, path, method='POST', data=None):
        with self.captureOnCommitCallbacks(execute=True):
            return student.call(path, method, data)

    def piece(self, student, video_id, offset, raw):
        with self.captureOnCommitCallbacks(execute=True):
            return student.client.generic('POST', f'/api/v1/square/videos/{video_id}/chunk?offset={offset}', raw,
                                          content_type='application/octet-stream', HTTP_X_CSRFTOKEN=student.django_csrf,
                                          HTTP_X_CAMPUS_CSRF=student.csrf, HTTP_ORIGIN='http://testserver')

    def send(self, student, raw, piece=256 * 1024):
        """start -> pieces -> complete; returns the complete response's video view."""
        started = self.act(student, '/square/videos', data={'size': len(raw)})
        self.assertEqual(started.status_code, 200, started.content)
        video_id = started.json()['video']['id']
        for offset in range(0, len(raw), piece):
            response = self.piece(student, video_id, offset, raw[offset:offset + piece])
            self.assertEqual(response.status_code, 200, response.content)
        done = self.act(student, f'/square/videos/{video_id}/complete', data={})
        self.assertEqual(done.status_code, 200, done.content)
        return done.json()['video']

    def ready(self, student, raw=None):
        """A processed, unposted video id."""
        video = self.send(student, raw or clip())
        self.assertEqual(video['status'], 'processing', video)
        with self.captureOnCommitCallbacks(execute=True):
            while videos.process_next(self.app):
                pass
        return video['id']

    def play(self, student, video_id, kind='video', **headers):
        return student.client.get(f'/api/v1/square/videos/{video_id}/file?kind={kind}', **headers)

    def stored(self, video_id):
        return tuple(store.get(video_id) is not None for store in videos.stores(self.app))


@needs_ffmpeg
class UploadInPiecesTest(VideoFixture, TestCase):
    def test_pieces_complete_queue_and_the_worker_makes_it_ready(self):
        a = Student(self, 'a', ['摄影'])
        video = self.send(a, clip())
        self.assertEqual((video['status'], video['width'], video['height'], video['duration']), ('processing', 640, 360, 2.0))
        self.assertEqual(a.call(f'/square/videos/{video["id"]}').json()['video']['status'], 'processing')
        with self.captureOnCommitCallbacks(execute=True):
            self.assertTrue(videos.process_next(self.app))
            self.assertFalse(videos.process_next(self.app))  # queue empty
        shown = a.call(f'/square/videos/{video["id"]}').json()['video']
        self.assertEqual(shown['status'], 'ready')
        self.assertEqual(self.stored(video['id']), (True, True))
        self.assertFalse((self.app.runtime / 'square-video-incoming' / (video['id'] + '.part')).exists())

    def test_at_most_50_mb_and_pieces_of_at_most_4_mb(self):
        a = Student(self, 'a', ['摄影'])
        self.assertEqual(self.act(a, '/square/videos', data={'size': 50 * 1024 * 1024 + 1}).status_code, 413)
        for bad in (0, -1, True, '100', None):
            self.assertEqual(self.act(a, '/square/videos', data={'size': bad}).status_code, 400, bad)
        video_id = self.act(a, '/square/videos', data={'size': 50 * 1024 * 1024}).json()['video']['id']
        self.assertEqual(self.piece(a, video_id, 0, b'x' * (4 * 1024 * 1024 + 1)).status_code, 413)
        self.assertEqual(self.piece(a, video_id, 0, b'x' * (4 * 1024 * 1024)).status_code, 200)

    def test_an_interrupted_upload_continues_from_the_confirmed_position(self):
        a = Student(self, 'a', ['摄影'])
        raw = clip()
        video_id = self.act(a, '/square/videos', data={'size': len(raw)}).json()['video']['id']
        half = len(raw) // 2
        self.assertEqual(self.piece(a, video_id, 0, raw[:half]).status_code, 200)
        self.assertEqual(self.piece(a, video_id, 0, raw[:half]).status_code, 409)  # sent twice: refused
        self.assertEqual(a.call(f'/square/videos/{video_id}').json()['video']['received'], half)
        part = self.app.runtime / 'square-video-incoming' / (video_id + '.part')
        with part.open('ab') as f:  # a piece the server stored but never confirmed (the request failed)
            f.write(b'half-written junk')
        self.assertEqual(self.piece(a, video_id, half, raw[half:]).status_code, 200)
        self.assertEqual(part.read_bytes(), raw)
        self.assertEqual(self.piece(a, video_id, len(raw), b'more').status_code, 400)  # past the declared size
        self.assertEqual(self.act(a, f'/square/videos/{video_id}/complete', data={}).json()['video']['status'], 'processing')

    def test_complete_needs_every_piece_and_only_the_owner_can_send_or_see_them(self):
        a, b = Student(self, 'a', ['摄影']), Student(self, 'b', ['摄影'])
        raw = clip()
        video_id = self.act(a, '/square/videos', data={'size': len(raw)}).json()['video']['id']
        self.piece(a, video_id, 0, raw[:100])
        self.assertEqual(self.act(a, f'/square/videos/{video_id}/complete', data={}).status_code, 409)
        self.assertEqual(self.piece(b, video_id, 100, raw[100:]).status_code, 404)
        self.assertEqual(b.call(f'/square/videos/{video_id}').status_code, 404)
        self.assertEqual(self.piece(a, video_id, 'x', raw[100:]).status_code, 400)

    def test_an_upload_can_be_cancelled(self):
        a = Student(self, 'a', ['摄影'])
        video_id = self.ready(a)
        self.assertEqual(self.act(a, f'/square/videos/{video_id}', 'DELETE').status_code, 200)
        self.assertEqual((SquareVideo.objects.count(), self.stored(video_id)), (0, (False, False)))

    def test_at_most_2_unposted_uploads_5_an_hour_and_15_a_day(self):
        a = Student(self, 'a', ['摄影'])
        for _ in range(2):
            self.assertEqual(self.act(a, '/square/videos', data={'size': 10}).status_code, 200)
        self.assertEqual(self.act(a, '/square/videos', data={'size': 10}).status_code, 409)
        SquareVideo.objects.all().delete()
        for _ in range(3):
            self.act(a, '/square/videos', data={'size': 10})
            SquareVideo.objects.all().delete()
        self.assertEqual(self.act(a, '/square/videos', data={'size': 10}).status_code, 429)  # 6th this hour
        self.clock[0] += 3601
        for _ in range(5):
            self.assertEqual(self.act(a, '/square/videos', data={'size': 10}).status_code, 200)
            SquareVideo.objects.all().delete()
        self.clock[0] += 3601
        for _ in range(5):
            self.act(a, '/square/videos', data={'size': 10})
            SquareVideo.objects.all().delete()
        self.clock[0] += 3601
        self.assertEqual(self.act(a, '/square/videos', data={'size': 10}).status_code, 429)  # 16th today

    def test_only_published_verified_students_can_upload(self):
        draft = Student(self, 'draft', ['摄影'], publish=False)
        self.assertIn(self.act(draft, '/square/videos', data={'size': 10}).status_code, (403, 409))

    def test_without_ffmpeg_the_feature_says_it_is_unavailable(self):
        a = Student(self, 'a', ['摄影'])
        with patch.object(videos, 'tools', return_value=None):
            self.assertEqual(self.act(a, '/square/videos', data={'size': 10}).status_code, 503)


@needs_ffmpeg
class FormatAndProcessingTest(VideoFixture, TestCase):
    def test_at_most_60_seconds(self):
        a = Student(self, 'a', ['摄影'])
        self.assertEqual(self.send(a, clip(seconds=60, size='160x120', rate=10, private=False))['status'], 'processing')
        refused = self.send(a, clip(seconds=62, size='160x120', rate=10, private=False))
        self.assertEqual((refused['status'], refused['error']), ('failed', '视频不能超过 60 秒。'))
        self.assertFalse((self.app.runtime / 'square-video-incoming' / (refused['id'] + '.part')).exists())

    def test_only_real_videos_are_accepted(self):
        a = Student(self, 'a', ['摄影'])
        self.assertEqual(self.send(a, clip(container='webm', private=False))['status'], 'processing')
        for name, raw in {'text named as a video': b'not a video at all' * 50, 'a picture': other('PNG'),
                          'cut-off video': clip()[:3000]}.items():
            with self.subTest(name):
                SquareVideo.objects.filter(owner=a.id).delete()
                video = self.send(a, raw)
                self.assertEqual(video['status'], 'failed')
                self.assertIn('MP4、MOV 或 WebM', video['error'])

    def test_re_encoded_to_h264_mp4_at_most_1280_px_and_30_fps_with_rotation_applied(self):
        a = Student(self, 'a', ['摄影'])
        video_id = self.ready(a, clip(size='1920x1080', rate=60, rotate=90))
        found = facts(videos.stores(self.app)[0].get(video_id))
        streams = {s['codec_type']: s for s in found['streams']}
        self.assertEqual((streams['video']['codec_name'], streams['audio']['codec_name']), ('h264', 'aac'))
        self.assertEqual((streams['video']['width'], streams['video']['height']), (720, 1280))  # portrait, as filmed
        self.assertEqual(streams['video']['avg_frame_rate'], '30/1')
        self.assertIn('mp4', found['format']['format_name'])
        shown = a.call(f'/square/videos/{video_id}').json()['video']
        self.assertEqual((shown['width'], shown['height']), (720, 1280))

    def test_all_metadata_including_the_place_is_removed(self):
        a = Student(self, 'a', ['摄影'])
        raw = clip()
        self.assertIn(b'101.8740', raw)  # the test clip really carries a place and a device name
        self.assertIn(b'SecretPhone', raw)
        video_id = self.ready(a, raw)
        data = videos.stores(self.app)[0].get(video_id)
        for secret in (b'101.8740', b'SecretPhone', b'2026-12-01', b'Lavf'):
            self.assertNotIn(secret, data)
        found = facts(data)
        self.assertNotIn('location', found['format'].get('tags', {}))
        self.assertNotIn('creation_time', found['format'].get('tags', {}))
        poster = videos.stores(self.app)[1].get(video_id)
        self.assertEqual(poster[:3], b'\xff\xd8\xff')
        self.assertNotIn(b'Exif', poster[:200])

    def test_too_high_a_resolution_is_refused(self):
        a = Student(self, 'a', ['摄影'])
        video = self.send(a, clip(seconds=1, size='4100x200', rate=5, private=False))
        self.assertEqual(video['status'], 'failed')
        self.assertIn('4K', video['error'])


@needs_ffmpeg
class WorkerTest(VideoFixture, TestCase):
    def test_running_out_of_time_or_memory_is_retried_once_then_reported(self):
        a = Student(self, 'a', ['摄影'])
        video = self.send(a, clip())
        heavy = videos.Unprocessable('视频太大或太复杂，无法处理，请换一个视频。', retry=True)
        with patch.object(videos, 'transcode', side_effect=heavy):
            videos.process_next(self.app)
            self.assertEqual(SquareVideo.objects.get(pk=video['id']).status, 'processing')  # retried
            videos.process_next(self.app)
        shown = a.call(f'/square/videos/{video["id"]}').json()['video']
        self.assertEqual((shown['status'], shown['error']), ('failed', '视频太大或太复杂，无法处理，请换一个视频。'))

    def test_a_video_cancelled_while_processing_is_discarded(self):
        a = Student(self, 'a', ['摄影'])
        video = self.send(a, clip())
        real = videos.transcode

        def cancel_midway(source, target):
            result = real(source, target)
            SquareVideo.objects.filter(pk=video['id']).delete()
            return result
        with patch.object(videos, 'transcode', side_effect=cancel_midway), self.captureOnCommitCallbacks(execute=True):
            self.assertTrue(videos.process_next(self.app))
        self.assertEqual(self.stored(video['id']), (False, False))
        self.assertEqual(list((self.app.runtime / 'square-video-incoming').glob('work-*')), [])

    def test_the_worker_command_processes_the_queue(self):
        a = Student(self, 'a', ['摄影'])
        video = self.send(a, clip())
        out = StringIO()
        with patch('campus.management.commands.campus_video_worker.get_service', return_value=self.app):
            call_command('campus_video_worker', '--once', stdout=out)
        self.assertEqual(SquareVideo.objects.get(pk=video['id']).status, 'ready')
        self.assertIn('视频处理已启动', out.getvalue())


@needs_ffmpeg
class PostingTest(VideoFixture, TestCase):
    def test_one_video_per_post_visible_at_once_without_text(self):
        a, b = Student(self, 'a', ['摄影']), Student(self, 'b', ['摄影'])
        video_id = self.ready(a)
        created = self.act(a, '/square/posts', data={'video': video_id})
        self.assertEqual(created.status_code, 200, created.content)
        self.assertEqual(created.json()['post']['video']['id'], video_id)
        item = b.call('/square/posts').json()['items'][0]
        self.assertEqual((item['video']['id'], item['video']['status'], item['pictures']), (video_id, 'ready', []))
        self.assertEqual(self.act(a, '/square/posts', data={'video': video_id}).status_code, 409)  # used already
        self.assertIsNone(SquareVideo.objects.get(pk=video_id).expires_at)

    def test_a_post_has_pictures_or_a_video_not_both(self):
        a = Student(self, 'a', ['摄影'])
        video_id = self.ready(a)
        with self.captureOnCommitCallbacks(execute=True):
            picture = a.client.generic('POST', '/api/v1/square/pictures', other('PNG'), content_type='image/png',
                                       HTTP_X_CSRFTOKEN=a.django_csrf, HTTP_X_CAMPUS_CSRF=a.csrf,
                                       HTTP_ORIGIN='http://testserver').json()['picture']['id']
        response = self.act(a, '/square/posts', data={'video': video_id, 'pictures': [picture]})
        self.assertEqual(response.status_code, 400)
        self.assertIn('不能同时', response.json()['error'])

    def test_unfinished_others_and_expired_videos_cannot_be_posted(self):
        a, b = Student(self, 'a', ['摄影']), Student(self, 'b', ['摄影'])
        queued = self.send(a, clip())['id']
        self.assertEqual(self.act(a, '/square/posts', data={'video': queued}).status_code, 409)  # still processing
        theirs = self.ready(b)
        self.assertEqual(self.act(a, '/square/posts', data={'video': theirs}).status_code, 409)
        self.assertEqual(self.act(a, '/square/posts', data={'video': 'short'}).status_code, 400)
        SquareVideo.objects.filter(pk=queued).delete()
        late = self.ready(a)
        self.clock[0] += 3 * 3600
        self.assertEqual(self.act(a, '/square/posts', data={'video': late}).status_code, 409)


@needs_ffmpeg
class ServingTest(VideoFixture, TestCase):
    def test_only_verified_students_who_may_see_the_post(self):
        a, b, c = Student(self, 'a', ['摄影']), Student(self, 'b', ['摄影']), Student(self, 'c', ['摄影'])
        unverified = Student(self, 'draft', ['摄影'], publish=False)
        video_id = self.ready(a)
        self.assertEqual(self.play(b, video_id).status_code, 404)  # not posted yet: owner only
        self.assertEqual(self.play(a, video_id, HTTP_RANGE='bytes=0-').status_code, 206)
        self.act(a, '/square/posts', data={'body': '看', 'video': video_id})
        poster = self.play(b, video_id, 'poster')
        self.assertEqual((poster.status_code, poster['Content-Type']), (200, 'image/jpeg'))
        self.assertEqual(self.play(unverified, video_id).status_code, 403)
        self.assertEqual(Client().get(f'/api/v1/square/videos/{video_id}/file').status_code, 401)
        c.call('/blocks', 'POST', {'target_id': a.id})  # blocked in either direction: hidden
        self.assertEqual(self.play(c, video_id).status_code, 404)
        a.call('/me/profile/pause', 'POST')  # a paused author's video is hidden too
        self.assertEqual(self.play(b, video_id).status_code, 404)
        self.assertEqual(self.play(b, video_id, 'huge').status_code, 404)

    def test_playback_uses_byte_ranges_of_at_most_1_mib(self):
        a, b = Student(self, 'a', ['摄影']), Student(self, 'b', ['摄影'])
        video_id = self.ready(a)
        self.act(a, '/square/posts', data={'video': video_id})
        data = videos.stores(self.app)[0].get(video_id)
        response = self.play(b, video_id, HTTP_RANGE='bytes=0-99')
        self.assertEqual((response.status_code, response['Content-Type'], response['Accept-Ranges']), (206, 'video/mp4', 'bytes'))
        self.assertEqual(response['Content-Range'], f'bytes 0-99/{len(data)}')
        self.assertEqual(response.content, data[:100])
        self.assertEqual(response['Cache-Control'], 'private, max-age=3600')
        with patch.object(videos, 'PLAY_SLICE', 1000):
            response = self.play(b, video_id, HTTP_RANGE='bytes=10-')
            self.assertEqual((response.status_code, response.content), (206, data[10:1010]))
            self.assertEqual(response['Content-Range'], f'bytes 10-1009/{len(data)}')
            self.assertEqual(self.play(b, video_id, HTTP_RANGE='bytes=-50').content, data[-50:])
        whole = self.play(b, video_id)  # no Range header: the whole file, streamed
        self.assertEqual((whole.status_code, b''.join(whole.streaming_content)), (200, data))
        self.assertEqual(self.play(b, video_id, HTTP_RANGE=f'bytes={len(data)}-').status_code, 416)
        self.assertEqual(self.play(b, video_id, HTTP_RANGE='lines=0-5').status_code, 416)
        self.assertIn('no-store', b.call('/square/posts')['Cache-Control'])  # other responses still never cached

    def test_the_range_header_parser(self):
        cases = {'': (0, 99, False), 'bytes=0-': (0, 99, True), 'bytes=0-9': (0, 9, True), 'bytes=90-200': (90, 99, True),
                 'bytes=-10': (90, 99, True), 'bytes=-200': (0, 99, True), 'bytes=100-': None, 'bytes=5-2': None,
                 'bytes=-0': None, 'bytes=0-1,5-6': None, 'items=0-1': None, 'bytes=a-b': None}
        for header, wanted in cases.items():
            with self.subTest(header):
                self.assertEqual(videos.byte_range(header, 100), wanted)
        with patch.object(videos, 'PLAY_SLICE', 10):
            self.assertEqual(videos.byte_range('bytes=0-', 100), (0, 9, True))


@needs_ffmpeg
class DeletionTest(VideoFixture, TestCase):
    def test_deleting_a_post_deletes_its_video(self):
        a = Student(self, 'a', ['摄影'])
        video_id = self.ready(a)
        post = self.act(a, '/square/posts', data={'video': video_id}).json()['post']['id']
        self.act(a, f'/square/posts/{post}', 'DELETE')
        self.assertEqual((SquareVideo.objects.count(), self.stored(video_id)), (0, (False, False)))

    def test_deleted_accounts_lose_their_videos(self):
        a = Student(self, 'a', ['摄影'])
        posted, unposted = self.ready(a), self.ready(a)
        self.act(a, '/square/posts', data={'video': posted})
        self.act(a, '/me', 'DELETE')
        with self.captureOnCommitCallbacks(execute=True):
            self.app.cleanup()
        self.assertEqual(SquareVideo.objects.count(), 0)
        self.assertEqual((self.stored(posted), self.stored(unposted)), ((False, False), (False, False)))

    def test_unposted_uploads_go_after_2_hours_and_orphans_are_swept(self):
        a = Student(self, 'a', ['摄影'])
        kept, stale = self.ready(a), self.ready(a)
        self.act(a, '/square/posts', data={'video': kept})
        abandoned = self.act(a, '/square/videos', data={'size': 10}).json()['video']['id']
        stray = '00000000-0000-4000-8000-000000000000'
        videos.stores(self.app)[0].put(stray, b'orphan')
        (self.app.runtime / 'square-video-incoming' / (stray + '.part')).write_bytes(b'orphan piece')
        self.clock[0] += 2 * 3600 + 1
        with self.captureOnCommitCallbacks(execute=True):
            self.app.cleanup()
        self.assertEqual(list(SquareVideo.objects.values_list('id', flat=True)), [kept])
        self.assertEqual((self.stored(kept), self.stored(stale), self.stored(stray)), ((True, True), (False, False), (False, False)))
        self.assertEqual(list((self.app.runtime / 'square-video-incoming').glob('*.part')), [])
        self.assertFalse(SquareVideo.objects.filter(pk=abandoned).exists())

    def test_videos_use_the_swappable_store_inside_the_backed_up_folder(self):
        video_store, poster_store = videos.stores(self.app)
        self.assertTrue(video_store.folder.is_relative_to(self.app.runtime))
        self.assertEqual((video_store.suffix, poster_store.suffix), ('.mp4', '.jpg'))


@needs_ffmpeg
class ReportAndModerationTest(VideoFixture, TestCase):
    def setUp(self):
        super().setUp()
        users = get_user_model().objects
        self.owner = users.create_superuser(username='owner-test', email='owner@example.test', password='Test-only-8v$93k')
        self.admin = Client(enforce_csrf_checks=True)
        self.admin.force_login(self.owner)

    def decide(self, action, target):
        self.admin.get('/admin/')
        token = self.admin.cookies['csrftoken'].value
        with self.captureOnCommitCallbacks(execute=True):
            return self.admin.post('/admin/moderation/decide/', {'action': action, 'target': target, 'csrfmiddlewaretoken': token})

    def test_a_reported_video_can_be_watched_and_deleted_by_the_owner(self):
        a, b = Student(self, 'a', ['摄影']), Student(self, 'b', ['摄影'])
        video_id = self.ready(a)
        post = self.act(a, '/square/posts', data={'body': '看这个', 'video': video_id}).json()['post']['id']
        self.assertEqual(b.call(f'/square/posts/{post}/report', 'POST', {'category': 'inappropriate_content'}).status_code, 200)
        page = self.admin.get('/admin/moderation/').content.decode()
        self.assertIn(f'/admin/moderation/video/{video_id}/', page)
        self.assertEqual(self.admin.get(f'/admin/moderation/video/{video_id}/?kind=poster').status_code, 200)
        self.assertEqual(self.admin.get(f'/admin/moderation/video/{video_id}/', HTTP_RANGE='bytes=0-').status_code, 206)
        self.assertEqual(b.client.get(f'/admin/moderation/video/{video_id}/').status_code, 302)  # students: login page
        self.assertEqual(self.decide('delete-video', video_id).status_code, 302)
        self.assertEqual((SquareVideo.objects.count(), self.stored(video_id)), (0, (False, False)))
        item = b.call('/square/posts').json()['items'][0]
        self.assertEqual((item['body'], item['video']), ('看这个', None))  # the text stays

    def test_removing_the_post_deletes_the_video(self):
        a, b = Student(self, 'a', ['摄影']), Student(self, 'b', ['摄影'])
        video_id = self.ready(a)
        post = self.act(a, '/square/posts', data={'video': video_id}).json()['post']['id']
        b.call(f'/square/posts/{post}/report', 'POST', {'category': 'harassment'})
        self.decide('remove-post', str(post))
        self.assertTrue(Post.objects.get(pk=post).removed)
        self.assertEqual(self.stored(video_id), (False, False))
        self.assertFalse(SquarePicture.objects.exists())
