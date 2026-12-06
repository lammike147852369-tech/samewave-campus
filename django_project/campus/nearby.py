"""Nearby: see classmates who are close to you on campus, if both of you turned it on.

Privacy rules (owner-approved Step 4b rules, 2026-11-21), in order of importance:
- Off by default. A student must switch it on, and can switch it off at any time; switching off
  deletes the stored position at once.
- Exact coordinates are never stored. A position is moved by a random shift (0-199 m on each
  axis, drawn when sharing is switched on and kept for that session, so repeated queries cannot
  average it away) and then snapped to a cell about 200 m wide. Only the cell is kept.
- Others never see a distance, a cell or a map pin, only one band: within 500 m, 1 km or 2 km.
  Nobody further than 2 km is shown.
- A position older than 30 minutes is stale and not shown. The page updates it only while the
  Nearby tab is open, at most every 5 minutes; the server refuses faster updates.
- You only see people while you are sharing too, and it only works inside the campus area.
- Light on the server: one indexed query, capped at 50 people.
"""
import hashlib
import math
import secrets
from datetime import datetime, timedelta, timezone
from django.conf import settings
from django.db.models import F
from .services import Error

CELL_DEGREES = 0.0018  # about 200 m of latitude (and of longitude near the equator)
CELL_METRES = 200
STALE_AFTER = timedelta(minutes=30)
MIN_UPDATE_SECONDS = 300  # at most one position update every 5 minutes
MAX_ACCURACY_METRES = 1500
RADIUS_METRES = 2000
BANDS = ((500, 'within_500m'), (1000, 'within_1km'), (RADIUS_METRES, 'within_2km'))
LIMIT = 50


def _now(app):
    return datetime.fromtimestamp(app.clock(), timezone.utc)


def _kilometres(lat1, lng1, lat2, lng2):
    """Great-circle distance; accurate enough for a campus-sized check."""
    p1, p2 = math.radians(lat1), math.radians(lat2)
    a = math.sin((p2 - p1) / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(math.radians(lng2 - lng1) / 2) ** 2
    return 6371 * 2 * math.asin(math.sqrt(a))


def _number(value, low, high):
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) or not low <= value <= high:
        raise Error(400, '位置信息无效。')
    return float(value)


def _cell(degrees, shift_metres):
    """Shift by the session's random offset, then snap to a ~200 m cell."""
    return math.floor((degrees + shift_metres / 111_000) / CELL_DEGREES)


def band(cells_apart_squared):
    """The only thing others learn: which of the three bands, or None beyond 2 km."""
    metres = CELL_METRES * math.sqrt(cells_apart_squared)
    for limit, name in BANDS:
        if metres <= limit:
            return name
    return None


def _status(presence, now):
    active = bool(presence and presence.expires_at > now)
    return {'enabled': active, 'expires_at': int(presence.expires_at.timestamp()) if active else None}


def share(app, db, me, payload):
    from . import matching
    from .models import Presence
    if not matching._own(db, me)[1]:
        raise Error(409, '请先发布自己的资料，再开启附近。')
    lat, lng = _number(payload.get('lat'), -90, 90), _number(payload.get('lng'), -180, 180)
    accuracy = payload.get('accuracy')
    if accuracy is not None and _number(accuracy, 0, 1e7) > MAX_ACCURACY_METRES:
        raise Error(409, '定位不够准确，请到室外或打开手机定位后再试。')
    centre_lat, centre_lng = settings.CAMPUS_CENTER
    if _kilometres(lat, lng, centre_lat, centre_lng) > settings.CAMPUS_RADIUS_KM:
        # Outside campus nothing is stored, and any earlier presence is removed. This is a normal
        # answer, not an error, so that the removal is committed.
        Presence.objects.filter(user=me).delete()
        return {'status': {'enabled': False, 'expires_at': None}, 'items': [], 'outside_campus': True}
    app.rate(db, 'nearby:' + me, 1, MIN_UPDATE_SECONDS)
    now = _now(app)
    current = Presence.objects.filter(user=me).first()
    if current and current.expires_at > now:
        shift_lat, shift_lng = current.shift_lat, current.shift_lng  # same session: keep the shift
    else:
        shift_lat, shift_lng = secrets.randbelow(CELL_METRES), secrets.randbelow(CELL_METRES)  # new session
    Presence.objects.update_or_create(user=me, defaults={
        'cell_lat': _cell(lat, shift_lat), 'cell_lng': _cell(lng, shift_lng),
        'shift_lat': shift_lat, 'shift_lng': shift_lng, 'expires_at': now + STALE_AFTER})
    return listing(app, db, me)


def stop(app, db, me):
    from .models import Presence
    Presence.objects.filter(user=me).delete()
    return {'status': {'enabled': False, 'expires_at': None}, 'items': []}


def neighbours(mine, visible, now):
    """One indexed query: fresh presences of visible people in the 2 km box around my cell,
    nearest first, at most LIMIT rows. Returns (user, cells_apart_squared) pairs."""
    from .models import Presence
    reach = math.ceil(RADIUS_METRES / CELL_METRES)
    dlat, dlng = F('cell_lat') - mine.cell_lat, F('cell_lng') - mine.cell_lng
    rows = (Presence.objects
            .filter(cell_lat__range=(mine.cell_lat - reach, mine.cell_lat + reach),
                    cell_lng__range=(mine.cell_lng - reach, mine.cell_lng + reach),
                    expires_at__gt=now, user__in=visible)
            .exclude(user=mine.user)
            .annotate(apart=dlat * dlat + dlng * dlng)
            .filter(apart__lte=reach * reach)
            .order_by('apart', 'user')
            .values_list('user', 'apart')[:LIMIT])
    return list(rows)


def listing(app, db, me):
    from . import matching, square
    from .models import Like, Presence
    now = _now(app)
    mine = Presence.objects.filter(user=me).first()
    status = _status(mine, now)
    if not status['enabled']:
        return {'status': status, 'items': []}  # you only see others while you are sharing too
    order = {name: i for i, (_, name) in enumerate(BANDS)}
    rows = []
    for user_id, apart in neighbours(mine, square._visible_authors(app, db, me) - {me}, now):
        name = band(apart)
        if name:
            # Within a band the order is fixed per viewer, never by actual distance.
            rows.append((order[name], hashlib.sha256((me + ':' + user_id).encode()).hexdigest(), user_id, name))
    if not rows:
        return {'status': status, 'items': []}
    own_interests = matching._own(db, me)[0]
    liked = set(Like.objects.filter(from_user=me).values_list('to_user', flat=True))
    items = []
    for _, _, user_id, name in sorted(rows):
        profile = app.public_profile(db, user_id)
        items.append({**profile, 'distance': name, 'shared_interests': matching._shared(profile.get('interests', []), own_interests),
                      'liked': user_id in liked})
    return {'status': status, 'items': items}


def forget(user_ids):
    from .models import Presence
    Presence.objects.filter(user__in=user_ids).delete()


def expire(now):
    from .models import Presence
    Presence.objects.filter(expires_at__lte=datetime.fromtimestamp(now, timezone.utc)).delete()


def dispatch(app, db, me, method, path, payload):
    if not app.eligible(db, me):
        raise Error(403, '请先完成在校核验。')
    if path == '/nearby' and method == 'GET':
        return listing(app, db, me)
    if path == '/nearby/presence' and method == 'POST':
        return share(app, db, me, payload or {})
    if path == '/nearby/presence' and method == 'DELETE':
        return stop(app, db, me)
    raise Error(404, '接口不存在。')
