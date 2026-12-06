"""Square pictures: one or more tests for each owner-confirmed rule (2026-11-21)."""
import io
import os
from datetime import timedelta
from pathlib import Path
from unittest.mock import patch
from django.conf import settings
from django.contrib.auth import get_user_model
from django.test import Client, TestCase
from PIL import Image
from . import pictures
from .models import Post, RoomMessage, SquarePicture
from .test_api import StudentApiFixture
from .test_matching import POLICY, Student

ROOT = Path(__file__).resolve().parents[2]


def jpeg(width=1200, height=900, gps=True):
    """A camera-like JPEG with EXIF (GPS, camera model, orientation), ICC and XMP metadata."""
    image = Image.new('RGB', (width, height), (30, 120, 200))
    exif = Image.Exif()
    exif[0x0110] = 'TestPhone 15'
    if gps:
        location = exif.get_ifd(0x8825)
        location.update({1: 'N', 2: (2.0, 56.0, 37.68), 3: 'E', 4: (101.0, 52.0, 24.24)})
    out = io.BytesIO()
    image.save(out, 'JPEG', exif=exif, icc_profile=b'not-really-an-icc-profile',
               xmp=b'<x:xmpmeta xmlns:x="adobe:ns:meta/">secret place</x:xmpmeta>')
    return out.getvalue()


def other(fmt, size=(800, 600), **options):
    out = io.BytesIO()
    Image.new('RGBA' if fmt == 'PNG' else 'RGB', size, (200, 80, 40)).save(out, fmt, **options)
    return out.getvalue()


class PictureFixture(StudentApiFixture):
    def setUp(self):
        super().setUp()
        env = patch.dict(os.environ, POLICY)
        env.start()
        self.addCleanup(env.stop)
        for module in ('campus.moderation',):
            stub = patch(module + '.get_service', return_value=self.app)
            stub.start()
            self.addCleanup(stub.stop)

    def upload(self, student, raw, content_type='image/jpeg'):
        with self.captureOnCommitCallbacks(execute=True):
            return student.client.generic('POST', '/api/v1/square/pictures', raw, content_type=content_type,
                                          HTTP_X_CSRFTOKEN=student.django_csrf, HTTP_X_CAMPUS_CSRF=student.csrf,
                                          HTTP_ORIGIN='http://testserver')

    def picture_id(self, student, raw=None):
        response = self.upload(student, raw or other('PNG'))
        self.assertEqual(response.status_code, 200, response.content)
        return response.json()['picture']['id']

    def act(self, student, path, method='POST', data=None):
        with self.captureOnCommitCallbacks(execute=True):
            return student.call(path, method, data)

    def fetch(self, student, picture_id, size='thumb'):
        return student.client.get(f'/api/v1/square/pictures/{picture_id}?size={size}')

    def stored(self, picture_id):
        return tuple(store.get(picture_id) is not None for store in pictures.stores(self.app))


class FormatAndProcessingTest(PictureFixture, TestCase):
    def test_only_real_jpeg_png_or_webp_is_accepted(self):
        a = Student(self, 'a', ['摄影'])
        for raw in (jpeg(gps=False), other('PNG'), other('WEBP')):
            self.assertEqual(self.upload(a, raw).status_code, 200)
        refused = {'gif': other('GIF'), 'svg': b'<svg xmlns="http://www.w3.org/2000/svg"></svg>',
                   'text named as a jpeg': b'just text, not a picture', 'cut-off jpeg': jpeg()[:400], 'empty': b''}
        for name, raw in refused.items():
            with self.subTest(name):
                response = self.upload(a, raw, content_type='image/jpeg')  # the label is ignored; the bytes decide
                self.assertEqual(response.status_code, 400, response.content)
        self.assertEqual(SquarePicture.objects.count(), 3)

    def test_at_most_8_mb(self):
        a = Student(self, 'a', ['摄影'])
        too_big = jpeg(gps=False) + b'\0' * (8 * 1024 * 1024)
        self.assertEqual(self.upload(a, too_big).status_code, 413)
        self.assertEqual(pictures.MAX_UPLOAD_BYTES, 8 * 1024 * 1024)
        with self.assertRaises(pictures.Error) as caught:
            pictures.process(b'x' * (8 * 1024 * 1024 + 1))
        self.assertEqual(caught.exception.status, 413)

    def test_all_metadata_including_gps_is_removed(self):
        raw = jpeg()
        with Image.open(io.BytesIO(raw)) as original:  # the test file really carries the metadata
            self.assertTrue(original.getexif().get_ifd(0x8825))
            self.assertIn('icc_profile', original.info)
        full, thumb, _, _ = pictures.process(raw)
        for data in (full, thumb):
            with Image.open(io.BytesIO(data)) as result:
                self.assertEqual(dict(result.getexif()), {})
                self.assertFalse(result.getexif().get_ifd(0x8825))
                self.assertNotIn('icc_profile', result.info)
                self.assertNotIn('xmp', result.info)
            for trace in (b'Exif', b'GPS', b'TestPhone', b'secret place', b'not-really-an-icc-profile'):
                self.assertNotIn(trace, data)

    def test_re_encoded_and_resized_to_1600_and_400(self):
        full, thumb, width, height = pictures.process(other('PNG', (4000, 3000)))
        with Image.open(io.BytesIO(full)) as f, Image.open(io.BytesIO(thumb)) as t:
            self.assertEqual((f.format, f.size, t.format, t.size), ('JPEG', (1600, 1200), 'JPEG', (400, 300)))
        self.assertEqual((width, height), (1600, 1200))
        small_full, _, w, h = pictures.process(other('PNG', (300, 200)))
        self.assertEqual((w, h), (300, 200))  # never enlarged

    def test_big_phone_photos_are_accepted_but_huge_png_is_refused(self):
        full, _, width, _ = pictures.process(jpeg(7000, 5000, gps=False))  # 35 MP camera JPEG, decoded at reduced size
        self.assertEqual(width, 1600)
        with self.assertRaises(pictures.Error):
            pictures.process(other('PNG', (6000, 4100)))  # 24.6 MP PNG would be decoded at full size

    def test_the_camera_rotation_is_applied_before_the_metadata_is_dropped(self):
        image = Image.new('RGB', (400, 200), 'red')
        exif = Image.Exif()
        exif[0x0112] = 6  # "rotate 90°" as phones record it
        out = io.BytesIO()
        image.save(out, 'JPEG', exif=exif)
        _, _, width, height = pictures.process(out.getvalue())
        self.assertEqual((width, height), (200, 400))


class PostAndRoomTest(PictureFixture, TestCase):
    def test_up_to_4_pictures_on_a_post_and_they_appear_immediately(self):
        a, b = Student(self, 'a', ['摄影']), Student(self, 'b', ['摄影'])
        ids = [self.picture_id(a) for _ in range(5)]
        self.assertEqual(self.act(a, '/square/posts', data={'body': '今天的晚霞', 'pictures': ids}).status_code, 400)
        created = self.act(a, '/square/posts', data={'body': '今天的晚霞', 'pictures': ids[:4]})
        self.assertEqual(created.status_code, 200, created.content)
        self.assertEqual([p['id'] for p in created.json()['post']['pictures']], ids[:4])
        feed = b.call('/square/posts').json()['items']
        self.assertEqual([p['id'] for p in feed[0]['pictures']], ids[:4])  # no review step before others see them
        self.assertEqual(self.fetch(b, ids[0]).status_code, 200)

    def test_a_post_or_message_can_be_pictures_only_and_ids_are_checked(self):
        a, b = Student(self, 'a', ['摄影']), Student(self, 'b', ['摄影'])
        mine, theirs = self.picture_id(a), self.picture_id(b)
        self.assertEqual(self.act(a, '/square/posts', data={'pictures': [theirs]}).status_code, 409)  # not yours
        self.assertEqual(self.act(a, '/square/posts', data={'pictures': [mine]}).status_code, 200)  # no text needed
        self.assertEqual(self.act(a, '/square/posts', data={'pictures': [mine]}).status_code, 409)  # already used
        self.assertEqual(self.act(a, '/square/posts', data={}).status_code, 400)  # neither text nor picture
        late = self.picture_id(a)
        self.clock[0] += 3601
        self.assertEqual(self.act(a, '/square/room', data={'picture': late}).status_code, 409)  # unused for over an hour

    def test_one_picture_on_a_room_message(self):
        a, b = Student(self, 'a', ['摄影']), Student(self, 'b', ['摄影'])
        first, second = self.picture_id(a), self.picture_id(a)
        self.assertEqual(self.act(a, '/square/room', data={'body': 'x', 'picture': [first, second]}).status_code, 400)
        sent = self.act(a, '/square/room', data={'picture': first})
        self.assertEqual(sent.status_code, 200, sent.content)
        self.assertEqual(b.call('/square/room').json()['messages'][-1]['picture']['id'], first)
        self.assertEqual(self.fetch(b, first, 'full').status_code, 200)


class ServingTest(PictureFixture, TestCase):
    def test_only_verified_students_who_may_see_the_post(self):
        a, b, c = Student(self, 'a', ['摄影']), Student(self, 'b', ['摄影']), Student(self, 'c', ['摄影'])
        unverified = Student(self, 'draft', ['摄影'], publish=False)
        picture = self.picture_id(a)
        self.assertEqual(self.fetch(b, picture).status_code, 404)  # not attached yet: owner only
        self.assertEqual(self.fetch(a, picture).status_code, 200)
        self.act(a, '/square/posts', data={'body': '看', 'pictures': [picture]})
        response = self.fetch(b, picture, 'full')
        self.assertEqual((response.status_code, response['Content-Type']), (200, 'image/jpeg'))
        self.assertEqual(response['Cache-Control'], 'private, max-age=3600')
        self.assertEqual(self.fetch(unverified, picture).status_code, 403)
        self.assertEqual(Client().get(f'/api/v1/square/pictures/{picture}').status_code, 401)
        c.call('/blocks', 'POST', {'target_id': a.id})  # blocked in either direction: hidden
        self.assertEqual(self.fetch(c, picture).status_code, 404)
        a.call('/me/profile/pause', 'POST')  # a paused author's pictures are hidden too
        self.assertEqual(self.fetch(b, picture).status_code, 404)
        self.assertEqual(self.fetch(b, picture, 'huge').status_code, 404)
        self.assertEqual(self.fetch(b, 'not-a-picture-id-but-thirty-six-char').status_code, 404)

    def test_other_api_responses_are_still_never_cached(self):
        a = Student(self, 'a', ['摄影'])
        self.assertIn('no-store', a.call('/square/posts')['Cache-Control'])


class DeletionTest(PictureFixture, TestCase):
    def test_deleting_a_post_deletes_its_pictures(self):
        a = Student(self, 'a', ['摄影'])
        picture = self.picture_id(a)
        post = self.act(a, '/square/posts', data={'body': '删', 'pictures': [picture]}).json()['post']['id']
        self.assertEqual(self.stored(picture), (True, True))
        self.act(a, f'/square/posts/{post}', 'DELETE')
        self.assertFalse(SquarePicture.objects.filter(pk=picture).exists())
        self.assertEqual(self.stored(picture), (False, False))

    def test_deleted_accounts_lose_their_pictures(self):
        a = Student(self, 'a', ['摄影'])
        posted, unused = self.picture_id(a), self.picture_id(a)
        self.act(a, '/square/posts', data={'pictures': [posted]})
        self.act(a, '/me', 'DELETE')
        self.assertEqual(SquarePicture.objects.count(), 0)
        self.assertEqual((self.stored(posted), self.stored(unused)), ((False, False), (False, False)))

    def test_room_pictures_go_after_30_days_and_unused_uploads_after_an_hour(self):
        a = Student(self, 'a', ['摄影'])
        old, recent, unused = self.picture_id(a), self.picture_id(a), self.picture_id(a)
        self.act(a, '/square/room', data={'picture': old})
        self.clock[0] += 600  # the room limit allows it; keep the unused upload under an hour old for now
        self.act(a, '/square/room', data={'picture': recent})
        now = pictures._now(self.app)
        RoomMessage.objects.filter(pictures__id=old).update(created_at=now - timedelta(days=31))
        RoomMessage.objects.filter(pictures__id=recent).update(created_at=now - timedelta(days=29))
        with self.captureOnCommitCallbacks(execute=True):
            self.app.cleanup()
        self.assertEqual((self.stored(old), self.stored(recent), self.stored(unused)), ((False, False), (True, True), (True, True)))
        self.clock[0] += 3600
        with self.captureOnCommitCallbacks(execute=True):
            self.app.cleanup()
        self.assertEqual(self.stored(unused), (False, False))
        self.assertTrue(SquarePicture.objects.filter(pk=recent).exists())

    def test_files_without_a_picture_row_are_swept(self):
        a = Student(self, 'a', ['摄影'])
        kept = self.picture_id(a)
        self.act(a, '/square/posts', data={'pictures': [kept]})
        stray = '00000000-0000-4000-8000-000000000000'
        for store in pictures.stores(self.app):
            store.put(stray, b'left behind')
        with self.captureOnCommitCallbacks(execute=True):
            self.app.cleanup()
        self.assertEqual((self.stored(stray), self.stored(kept)), ((False, False), (True, True)))


class RateLimitTest(PictureFixture, TestCase):
    def test_20_pictures_an_hour_and_60_a_day(self):
        a = Student(self, 'a', ['摄影'])
        small = other('PNG', (40, 30))
        self.assertEqual([self.upload(a, small).status_code for _ in range(21)][-2:], [200, 429])
        self.clock[0] += 3601
        # The 21st upload was stopped by the hour limit before the day counter, so 20 count for the day.
        with patch('campus.pictures.PER_DAY', 22):
            self.assertEqual([self.upload(a, small).status_code for _ in range(3)], [200, 200, 429])
        self.assertEqual((pictures.PER_HOUR, pictures.PER_DAY), (20, 60))


class StorageAndBackupTest(PictureFixture, TestCase):
    def test_pictures_use_the_swappable_store_and_live_inside_the_backed_up_folder(self):
        full_store, thumb_store = pictures.stores(self.app)
        self.assertTrue(full_store.folder.is_relative_to(self.app.runtime))
        self.assertEqual((full_store.folder.name, thumb_store.folder.name), ('square', 'square-thumbs'))
        # On the server the app's runtime folder is CAMPUS_RUNTIME_DIR, which backup.sh archives whole.
        backup = (ROOT / 'deploy/self-host/backup.sh').read_text()
        self.assertIn(f'PHOTOS_DIR={Path(settings.CAMPUS_RUNTIME_DIR).name}', backup)

    def test_a_different_store_can_be_plugged_in(self):
        class Memory:
            def __init__(self):
                self.items = {}
            def put(self, k, v): self.items[k] = v
            def get(self, k): return self.items.get(k)
            def delete(self, k): self.items.pop(k, None)
            def ids(self): return list(self.items)
        self.app.picture_stores = (Memory(), Memory())
        a = Student(self, 'a', ['摄影'])
        picture = self.picture_id(a)
        self.assertIn(picture, self.app.picture_stores[0].items)
        self.assertIn(picture, self.app.picture_stores[1].items)


class ReportAndModerationTest(PictureFixture, TestCase):
    def setUp(self):
        super().setUp()
        users = get_user_model().objects
        self.owner = users.create_superuser(username='owner-test', email='owner@example.test', password='Test-only-8v$93k')
        self.admin = Client(enforce_csrf_checks=True)
        self.admin.force_login(self.owner)

    def decide(self, action, target):
        self.admin.get('/admin/')  # the admin home always has a form, so it always sets the CSRF cookie
        token = self.admin.cookies['csrftoken'].value
        with self.captureOnCommitCallbacks(execute=True):
            return self.admin.post('/admin/moderation/decide/', {'action': action, 'target': target, 'csrfmiddlewaretoken': token})

    def test_room_messages_can_be_reported_and_pictures_deleted_by_the_owner(self):
        a, b = Student(self, 'a', ['摄影']), Student(self, 'b', ['摄影'])
        picture = self.picture_id(a)
        message = self.act(a, '/square/room', data={'body': '看这张', 'picture': picture}).json()['message']['id']
        self.assertEqual(b.call(f'/square/room/{message}/report', 'POST', {'category': 'inappropriate_content'}).status_code, 200)
        self.assertEqual(a.call(f'/square/room/{message}/report', 'POST', {'category': 'other'}).status_code, 400)  # not your own
        page = self.admin.get('/admin/moderation/').content.decode()
        self.assertIn(f'#{message}', page)
        self.assertIn(f'/admin/moderation/picture/{picture}/', page)
        self.assertEqual(self.admin.get(f'/admin/moderation/picture/{picture}/?size=full').status_code, 200)
        self.assertEqual(b.client.get(f'/admin/moderation/picture/{picture}/').status_code, 302)  # students: login page
        self.assertEqual(self.decide('delete-picture', picture).status_code, 302)
        self.assertEqual((SquarePicture.objects.count(), self.stored(picture)), (0, (False, False)))
        self.assertEqual(b.call('/square/room').json()['messages'][-1]['picture'], None)  # the text stays

    def test_reported_post_pictures_show_and_removing_the_post_deletes_them(self):
        a, b = Student(self, 'a', ['摄影']), Student(self, 'b', ['摄影'])
        picture = self.picture_id(a)
        post = self.act(a, '/square/posts', data={'body': '帖', 'pictures': [picture]}).json()['post']['id']
        b.call(f'/square/posts/{post}/report', 'POST', {'category': 'harassment'})
        self.assertIn(f'/admin/moderation/picture/{picture}/', self.admin.get('/admin/moderation/').content.decode())
        self.decide('remove-post', str(post))
        self.assertTrue(Post.objects.get(pk=post).removed)
        self.assertEqual(self.stored(picture), (False, False))

    def test_removing_a_room_message_deletes_it_and_its_picture(self):
        a = Student(self, 'a', ['摄影'])
        picture = self.picture_id(a)
        message = self.act(a, '/square/room', data={'picture': picture}).json()['message']['id']
        self.decide('remove-room-message', str(message))
        self.assertFalse(RoomMessage.objects.filter(pk=message).exists())
        self.assertEqual(self.stored(picture), (False, False))
