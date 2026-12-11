"""Where processed photos are kept. The app talks only to this interface, so the local folder can
later be swapped for Azure Blob (or another store) without changing the authorization code.

Photos reach a store only after process_image() has re-encoded them (EXIF and other metadata
removed, longest side at most 1920 px). A store never decides who may see a photo; every read
goes through the app's checks first, and nothing here is served from a public path.
"""
import os
import re
import shutil
from pathlib import Path

PHOTO_ID = re.compile(r'^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$')  # uid() makes UUIDs


class PhotoStore:
    """Interface: put, get, delete and list photos by their media id."""

    def put(self, media_id, data):
        raise NotImplementedError

    def get(self, media_id):
        """Return the photo bytes, or None if there is no such photo."""
        raise NotImplementedError

    def delete(self, media_id):
        """Remove the photo if it exists; deleting a missing photo is not an error."""
        raise NotImplementedError

    def ids(self):
        """All stored media ids (used to clean up orphaned files)."""
        raise NotImplementedError

    def put_file(self, media_id, source):
        """Store a finished local file (a transcoded video) without reading it into memory.
        The source file is consumed (moved or deleted)."""
        raise NotImplementedError

    def open(self, media_id):
        """(size in bytes, readable binary file) for streaming large files such as videos, or None."""
        raise NotImplementedError


class LocalPhotoStore(PhotoStore):
    """Files as <media id><suffix> (".jpg" for photos, ".mp4" for videos) in a private folder (mode 700)."""

    def __init__(self, folder, suffix='.jpg'):
        self.folder = Path(folder)
        self.suffix = suffix
        self.folder.mkdir(parents=True, exist_ok=True, mode=0o700)

    def _path(self, media_id):
        if not PHOTO_ID.match(media_id or ''):
            raise ValueError('bad media id')
        return self.folder / (media_id + self.suffix)

    def put(self, media_id, data):
        path = self._path(media_id)
        tmp = path.with_suffix('.tmp')
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, 'wb') as f:
            f.write(data)
        os.replace(tmp, path)  # readers never see half a file

    def get(self, media_id):
        path = self._path(media_id)
        return path.read_bytes() if path.is_file() else None

    def delete(self, media_id):
        self._path(media_id).unlink(missing_ok=True)

    def ids(self):
        return [p.stem for p in self.folder.glob('*' + self.suffix) if PHOTO_ID.match(p.stem)]

    def put_file(self, media_id, source):
        path = self._path(media_id)
        tmp = path.with_suffix('.tmp')
        shutil.copyfile(source, tmp)  # works across file systems; the copy is then renamed into place
        os.chmod(tmp, 0o600)
        os.replace(tmp, path)
        Path(source).unlink(missing_ok=True)

    def open(self, media_id):
        path = self._path(media_id)
        try:
            stream = path.open('rb')
        except FileNotFoundError:
            return None
        return os.fstat(stream.fileno()).st_size, stream
