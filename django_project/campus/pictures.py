"""Pictures on Square posts (up to 4) and live-room messages (1). Owner-confirmed 2026-11-21.

Rules, each covered by tests (test_square_pictures.py):
- The real format is read from the file itself: JPEG, PNG or WebP only. At most 8 MiB per upload.
- Every picture is decoded and re-encoded from a fresh pixel buffer, so all metadata (EXIF with
  GPS, XMP, ICC, text chunks) is dropped. Two sizes are kept: a full view (longest side 1600 px)
  and a thumbnail for lists (longest side 400 px), both JPEG.
- Memory stays small on the 1 GiB server: JPEGs are decoded at reduced size (draft mode), and
  PNG/WebP are limited to 24 megapixels.
- Files go through the swappable PhotoStore interface, in two folders under the app's runtime
  folder (django-campus/square and django-campus/square-thumbs), which the daily backup includes.
- Pictures are served only to verified students who may see the post or message (the same hiding
  rules as the text); an unattached upload is visible to its owner only.
- Pictures are deleted with their post, with deleted accounts, with live-room messages (30 days),
  by a moderator, and when an upload is never used (1 hour). Orphaned files are swept hourly.
- Per person: at most 20 pictures an hour and 60 a day.
"""
import io
import warnings
from datetime import datetime, timedelta, timezone
from django.db import transaction
from PIL import Image, ImageOps, UnidentifiedImageError
from .services import Error, uid

MAX_UPLOAD_BYTES = 8 * 1024 * 1024
FULL_SIZE, THUMB_SIZE = 1600, 400
FULL_QUALITY, THUMB_QUALITY = 82, 75
MAX_PIXELS_UNSCALED = 24_000_000  # PNG and WebP are decoded at full size, so keep them modest
FORMATS = {'JPEG', 'PNG', 'WEBP'}
PER_HOUR, PER_DAY = 20, 60
UNUSED_LIFETIME = timedelta(hours=1)
MAX_PER_POST, MAX_PER_MESSAGE = 4, 1


# ---- Processing -------------------------------------------------------------------------------

def process(raw):
    """Check the real format, then re-encode without metadata. Returns (full_jpeg, thumb_jpeg, width, height)."""
    if not raw:
        raise Error(400, '请选择一张图片。')
    if len(raw) > MAX_UPLOAD_BYTES:
        raise Error(413, '图片不能超过 8 MB。')
    try:
        with warnings.catch_warnings():
            warnings.simplefilter('error', Image.DecompressionBombWarning)
            with Image.open(io.BytesIO(raw)) as probe:
                if probe.format not in FORMATS:
                    raise Error(400, '只支持 JPG、PNG 或 WebP 图片。')
                if probe.format != 'JPEG' and probe.width * probe.height > MAX_PIXELS_UNSCALED:
                    raise Error(400, '图片像素太多，请换一张较小的图片。')
                probe.verify()
            with Image.open(io.BytesIO(raw)) as source:
                if source.format == 'JPEG':
                    source.draft('RGB', (FULL_SIZE, FULL_SIZE))  # decode at 1/2, 1/4 or 1/8 scale when possible
                source.seek(0)  # animated files keep their first frame only
                image = ImageOps.exif_transpose(source)  # apply the camera's rotation before dropping EXIF
                image.thumbnail((FULL_SIZE, FULL_SIZE))
                clean = Image.new('RGB', image.size, 'white')  # fresh buffer: no EXIF, GPS, XMP, ICC or text
                if image.mode in ('RGBA', 'LA', 'PA') or 'transparency' in image.info:
                    rgba = image.convert('RGBA')
                    clean.paste(rgba, mask=rgba.getchannel('A'))
                else:
                    clean.paste(image.convert('RGB'))
    except Error:
        raise
    except (UnidentifiedImageError, OSError, ValueError, SyntaxError, EOFError,
            Image.DecompressionBombError, Image.DecompressionBombWarning):
        raise Error(400, '无法读取这张图片，请选择有效的 JPG、PNG 或 WebP。') from None
    full = io.BytesIO()
    clean.save(full, 'JPEG', quality=FULL_QUALITY, optimize=True, progressive=True)
    thumb_image = clean.copy()
    thumb_image.thumbnail((THUMB_SIZE, THUMB_SIZE))
    thumb = io.BytesIO()
    thumb_image.save(thumb, 'JPEG', quality=THUMB_QUALITY, optimize=True)
    return full.getvalue(), thumb.getvalue(), clean.width, clean.height


# ---- Storage ----------------------------------------------------------------------------------

def stores(app):
    """(full store, thumbnail store). Swappable: set app.picture_stores to two PhotoStore objects."""
    if getattr(app, 'picture_stores', None) is None:
        from server.photo_store import LocalPhotoStore  # services.py already put the project folder on sys.path
        app.picture_stores = (LocalPhotoStore(app.runtime / 'square'), LocalPhotoStore(app.runtime / 'square-thumbs'))
    return app.picture_stores


def _remove_files(app, picture_ids):
    """Delete both files once the database change is committed (never before)."""
    picture_ids = list(picture_ids)
    if not picture_ids:
        return

    def remove():
        for store in stores(app):
            for picture_id in picture_ids:
                store.delete(picture_id)
    transaction.on_commit(remove)


def delete(app, queryset):
    """Delete these SquarePicture rows and their files."""
    ids = list(queryset.values_list('id', flat=True))
    queryset.delete()
    _remove_files(app, ids)
    return ids


# ---- Upload, attach, serve --------------------------------------------------------------------

def _now(app):
    return datetime.fromtimestamp(app.clock(), timezone.utc)


def upload(app, db, me, payload):
    from .models import SquarePicture
    from .square import _require_published
    _require_published(db, me)
    app.rate(db, 'picture-hour:' + me, PER_HOUR, 3600)
    app.rate(db, 'picture-day:' + me, PER_DAY, 86400)
    full, thumb, width, height = process(payload.get('_raw', b''))
    picture = SquarePicture.objects.create(id=uid(), owner=me, width=width, height=height,
                                           expires_at=_now(app) + UNUSED_LIFETIME)
    full_store, thumb_store = stores(app)

    def write():  # only after the row is committed, so the hourly sweep never mistakes these for orphans
        full_store.put(picture.id, full)
        thumb_store.put(picture.id, thumb)
    transaction.on_commit(write)
    return {'picture': view(picture)}


def take(app, me, value, limit):
    """Validate picture ids sent with a new post or message: the sender's own, unused, unexpired uploads."""
    from .models import SquarePicture
    if value is None:
        return []
    if not isinstance(value, list) or len(value) > limit or len(set(map(str, value))) != len(value) \
            or any(not isinstance(v, str) or len(v) != 36 for v in value):
        raise Error(400, f'最多附带 {limit} 张图片。')
    found = {p.id: p for p in SquarePicture.objects.select_for_update().filter(
        pk__in=value, owner=me, post__isnull=True, room_message__isnull=True, expires_at__gt=_now(app))}
    if len(found) != len(value):
        raise Error(409, '图片已过期或无法使用，请重新选择。')
    return [found[v] for v in value]


def attach(pictures, post=None, message=None):
    for position, picture in enumerate(pictures):
        picture.post, picture.room_message, picture.position, picture.expires_at = post, message, position, None
        picture.save(update_fields=['post', 'room_message', 'position', 'expires_at'])


def view(picture):
    return {'id': picture.id, 'width': picture.width, 'height': picture.height}


def views_for(field, rows):
    """{post or message id: [picture views in order]} for a page of posts or messages, in one query."""
    from .models import SquarePicture
    grouped = {}
    for picture in SquarePicture.objects.filter(**{field + '__in': rows}).order_by('position'):
        grouped.setdefault(getattr(picture, field + '_id'), []).append(view(picture))
    return grouped


def serve(app, db, me, picture_id, payload):
    """The picture bytes, only if this verified student may see what it belongs to."""
    from .models import SquarePicture
    size = payload.get('size', 'thumb')
    if size not in ('thumb', 'full') or len(picture_id) != 36:
        raise Error(404, '图片不存在或不可见。')
    picture = SquarePicture.objects.select_related('post', 'room_message').filter(pk=picture_id).first()
    if picture is None:
        raise Error(404, '图片不存在或不可见。')
    if picture.post_id:
        author, gone = picture.post.author, picture.post.removed
    elif picture.room_message_id:
        author, gone = picture.room_message.author, False
    else:
        author, gone = picture.owner, picture.owner != me  # an unused upload: its owner only
    if gone or not (author == me or app.visible(db, me, author)):
        raise Error(404, '图片不存在或不可见。')
    data = stores(app)[0 if size == 'full' else 1].get(picture.id)
    if data is None:
        raise Error(404, '图片不存在或不可见。')
    return {'_image': data, '_cache': 'private, max-age=3600'}


# ---- Housekeeping -----------------------------------------------------------------------------

def cleanup(app):
    """Hourly: delete unused uploads after an hour, then any file without a picture row."""
    from .models import SquarePicture
    delete(app, SquarePicture.objects.filter(expires_at__lte=_now(app)))
    # List the files first: files are written only after their row is committed, so every file
    # listed here already has a visible row unless that row was deleted.
    on_disk = [(store, list(store.ids())) for store in stores(app)]
    known = set(SquarePicture.objects.values_list('id', flat=True))
    for store, picture_ids in on_disk:
        for picture_id in picture_ids:
            if picture_id not in known:
                store.delete(picture_id)
