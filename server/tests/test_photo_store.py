"""Photos go through a swappable store; the local store keeps them private and whole."""
import io
import os
import stat
import sys
import tempfile
import unittest
import uuid
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from core import Campus, Error  # noqa: E402
from photo_store import LocalPhotoStore, PhotoStore  # noqa: E402
from PIL import Image  # noqa: E402


class MemoryPhotoStore(PhotoStore):
    """Stands in for a future remote store (for example Azure Blob)."""

    def __init__(self):
        self.items = {}

    def put(self, media_id, data):
        self.items[media_id] = data

    def get(self, media_id):
        return self.items.get(media_id)

    def delete(self, media_id):
        self.items.pop(media_id, None)

    def ids(self):
        return list(self.items)


class LocalPhotoStoreTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.store = LocalPhotoStore(Path(self.tmp.name) / 'media')

    def test_put_get_delete_and_list(self):
        media_id = str(uuid.uuid4())
        self.assertIsNone(self.store.get(media_id))
        self.store.put(media_id, b'jpeg-bytes')
        self.assertEqual(self.store.get(media_id), b'jpeg-bytes')
        self.assertEqual(self.store.ids(), [media_id])
        self.store.delete(media_id)
        self.store.delete(media_id)  # deleting twice is fine
        self.assertIsNone(self.store.get(media_id))
        self.assertEqual(self.store.ids(), [])

    def test_files_and_folder_are_private(self):
        media_id = str(uuid.uuid4())
        self.store.put(media_id, b'x')
        self.assertEqual(stat.S_IMODE(os.stat(self.store.folder).st_mode), 0o700)
        self.assertEqual(stat.S_IMODE(os.stat(self.store.folder / (media_id + '.jpg')).st_mode), 0o600)
        self.assertEqual(list(self.store.folder.glob('*.tmp')), [])

    def test_ids_cannot_escape_the_folder(self):
        for bad in ('../../etc/passwd', '', 'a' * 36, str(uuid.uuid4()) + '/x', None):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                self.store.put(bad, b'x')


class CampusUsesTheStoreTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        env = patch.dict(os.environ, {'APP_ENV': 'development', 'MINIMUM_AGE': '18', 'VERIFICATION_POLICY': 'TEST_ONLY_MANUAL_REVIEW'})
        env.start()
        self.addCleanup(env.stop)
        self.codes, self.store = {}, MemoryPhotoStore()
        self.app = Campus(self.tmp.name, mailer=lambda e, c: self.codes.update({e: c}), photo_store=self.store)

    def account(self, name):
        email = name + '@example.test'
        self.app.dispatch('POST', '/auth/email-code', {'email': email}, ip=name)
        login = self.app.dispatch('POST', '/auth/verify', {'email': email, 'code': self.codes[email]}, ip=name)
        return {'token': login['_session'], 'csrf': login['csrf']}

    def call(self, a, method, path, data=None):
        return self.app.dispatch(method, path, data, a['token'], a['csrf'])

    def test_upload_view_delete_and_cleanup_go_through_the_store(self):
        a = self.account('alice')
        raw = io.BytesIO()
        Image.new('RGB', (3000, 1500), 'blue').save(raw, 'PNG')
        media = self.call(a, 'POST', '/media/upload-intents', {'kind': 'photo'})['id']
        self.call(a, 'POST', '/media/' + media + '/complete', {'_raw': raw.getvalue()})
        stored = Image.open(io.BytesIO(self.store.get(media)))
        self.assertEqual((stored.format, max(stored.size)), ('JPEG', 1920))  # resized and re-encoded
        self.assertEqual(self.call(a, 'GET', '/media/' + media)['_image'], self.store.get(media))
        self.assertEqual(list((Path(self.tmp.name) / 'media').glob('*')), [])  # nothing on local disk
        self.call(a, 'DELETE', '/media/' + media)
        self.assertIsNone(self.store.get(media))
        with self.assertRaises(Error):
            self.call(a, 'GET', '/media/' + media)
        orphan = str(uuid.uuid4())
        self.store.put(orphan, b'left over from an interrupted upload')
        self.app.cleanup()
        self.assertNotIn(orphan, self.store.ids())


if __name__ == '__main__':
    unittest.main()
