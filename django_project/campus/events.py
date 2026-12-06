"""Campus events and meetups: board games, meals, small gatherings.

Any verified student with a published profile can host an open event; others join until
it is full. Members get a group chat. No payments. Events of hosts who are blocked,
paused, unverified or banned are hidden, like everything else they publish.
"""
from datetime import datetime, timedelta, timezone
from .services import Error

KINDS = ('boardgame', 'meal', 'meetup', 'sport', 'study', 'other')
TITLE_LENGTH, PLACE_LENGTH, DESCRIPTION_LENGTH, MESSAGE_LENGTH = 60, 100, 500, 300
MIN_CAPACITY, MAX_CAPACITY = 2, 50
MAX_TAGS, TAG_LENGTH = 3, 30
MAX_DAYS_AHEAD = 90
VISIBLE_AFTER_START = timedelta(hours=3)
EVENTS_PER_DAY, MESSAGES_PER_MINUTE = 5, 20
PAGE = 50


def _now(app):
    return datetime.fromtimestamp(app.clock(), timezone.utc)


def _authors(app, db, me):
    from . import square
    return square._visible_authors(app, db, me)


def _require_published(db, me):
    from . import matching
    if not matching._own(db, me)[1]:
        raise Error(409, '请先发布自己的资料，再发起或参加活动。')


def _text(value, limit, required=True):
    if value is None and not required:
        return ''
    if not isinstance(value, str) or len(value.strip()) > limit or (required and not value.strip()):
        raise Error(400, f'请填写内容，且不超过 {limit} 字。')
    return value.strip()


def _person(app, db, user_id, cache):
    if user_id not in cache:
        profile = app.public_profile(db, user_id)
        cache[user_id] = {k: profile.get(k) for k in ('id', 'nickname', 'photos')}
    return cache[user_id]


def _stamp(moment):
    return int(moment.timestamp())


def _upcoming(app, db, me):
    from .models import Event
    return Event.objects.filter(cancelled=False, host__in=_authors(app, db, me), starts_at__gt=_now(app) - VISIBLE_AFTER_START)


def _get(app, db, me, event_id):
    try:
        event = _upcoming(app, db, me).filter(pk=int(event_id)).first()
    except (TypeError, ValueError):
        event = None
    if not event:
        raise Error(404, '活动不存在、已结束或不可见。')
    return event


def _context(app, db, me):
    """What the viewer brings to every event card: own interests, and visible mutual matches."""
    from . import matching
    return {'interests': matching._own(db, me)[0], 'matches': matching.mutual_ids(me) & _authors(app, db, me)}


def brief(event):
    """The few public facts shown on an invitation card."""
    return {'id': event.id, 'title': event.title, 'kind': event.kind, 'place': event.place, 'starts_at': _stamp(event.starts_at)}


def visible_event(app, db, viewer, event_id):
    """The upcoming event if `viewer` may see it, else None."""
    try:
        return _upcoming(app, db, viewer).filter(pk=int(event_id)).first()
    except (TypeError, ValueError):
        return None


def _view(app, db, event, me, cache, members=None):
    from . import matching
    from .models import EventMember
    going = EventMember.objects.filter(event=event).count()
    if '_context' not in cache:
        cache['_context'] = _context(app, db, me)
    mine = cache['_context']
    friends = EventMember.objects.filter(event=event, user__in=mine['matches']).values_list('user', flat=True)
    view = {'id': event.id, 'title': event.title, 'kind': event.kind, 'description': event.description, 'place': event.place,
            'starts_at': _stamp(event.starts_at), 'capacity': event.capacity, 'going': going, 'full': going >= event.capacity,
            'joined': EventMember.objects.filter(event=event, user=me).exists(), 'mine': event.host == me,
            'host': _person(app, db, event.host, cache), 'tags': event.tags,
            # Why this event may suit the viewer: a shared interest, or someone they matched with is going.
            'shared_tags': [t for t in event.tags if matching.norm(t) in mine['interests']],
            'matches_going': [_person(app, db, user, cache) for user in friends]}
    if members is not None:
        view['members'] = members
    return view


def listing(app, db, me):
    cache = {}
    return {'items': [_view(app, db, e, me, cache) for e in _upcoming(app, db, me).order_by('starts_at', 'id')[:PAGE]]}


def detail(app, db, me, event_id):
    from .models import EventMember
    event = _get(app, db, me, event_id)
    authors, cache = _authors(app, db, me), {}
    # People hidden from the viewer still take a seat (counted in `going`) but are not named.
    members = [_person(app, db, m.user, cache) for m in EventMember.objects.filter(event=event, user__in=authors).order_by('id')]
    return {'event': _view(app, db, event, me, cache, members)}


def create(app, db, me, payload):
    from .models import Event, EventMember
    _require_published(db, me)
    title = _text(payload.get('title'), TITLE_LENGTH)
    place = _text(payload.get('place'), PLACE_LENGTH)
    description = _text(payload.get('description'), DESCRIPTION_LENGTH, required=False)
    kind, capacity, starts = payload.get('kind'), payload.get('capacity'), payload.get('starts_at')
    if kind not in KINDS:
        raise Error(400, '请选择活动类型。')
    tags = payload.get('tags', [])
    if not isinstance(tags, list) or len(tags) > MAX_TAGS or any(not isinstance(t, str) or not t.strip() or len(t.strip()) > TAG_LENGTH for t in tags):
        raise Error(400, f'最多添加 {MAX_TAGS} 个兴趣标签，每个不超过 {TAG_LENGTH} 字。')
    if type(capacity) is not int or not MIN_CAPACITY <= capacity <= MAX_CAPACITY:
        raise Error(400, f'人数需在 {MIN_CAPACITY} 到 {MAX_CAPACITY} 之间（含发起人）。')
    if type(starts) is not int:
        raise Error(400, '请选择活动时间。')
    try:
        starts_at = datetime.fromtimestamp(starts, timezone.utc)
    except (OverflowError, OSError, ValueError):
        raise Error(400, '请选择活动时间。') from None
    if not _now(app) < starts_at <= _now(app) + timedelta(days=MAX_DAYS_AHEAD):
        raise Error(400, f'活动时间需在现在之后、{MAX_DAYS_AHEAD} 天之内。')
    app.rate(db, 'event:' + me, EVENTS_PER_DAY, 86400)
    event = Event.objects.create(host=me, title=title, kind=kind, description=description, place=place, starts_at=starts_at, capacity=capacity,
                                 tags=[' '.join(t.split()) for t in tags])
    EventMember.objects.create(event=event, user=me)
    app.audit(db, me, 'event.created', str(event.id))
    return {'event': _view(app, db, event, me, {})}


def join(app, db, me, event_id, payload):
    from .models import Event, EventMember
    wanted = payload.get('join')
    if not isinstance(wanted, bool):
        raise Error(400, '参数无效。')
    event = _get(app, db, me, event_id)
    if wanted:
        _require_published(db, me)
        if event.starts_at <= _now(app):
            raise Error(409, '活动已经开始，不能再加入。')
        # Lock the event row so two people cannot take the last seat at the same time.
        Event.objects.select_for_update().get(pk=event.pk)
        if not EventMember.objects.filter(event=event, user=me).exists():
            if EventMember.objects.filter(event=event).count() >= event.capacity:
                raise Error(409, '活动人数已满。')
            EventMember.objects.create(event=event, user=me)
    else:
        if event.host == me:
            raise Error(409, '发起人不能退出自己的活动，可以取消活动。')
        EventMember.objects.filter(event=event, user=me).delete()
    return {'event': _view(app, db, event, me, {})}


def cancel(app, db, me, event_id):
    from .models import Event
    try:
        changed = Event.objects.filter(pk=int(event_id), host=me, cancelled=False).update(cancelled=True)
    except (TypeError, ValueError):
        changed = 0
    if changed != 1:
        raise Error(404, '活动不存在，或不是你发起的。')
    app.audit(db, me, 'event.cancelled', str(event_id))
    return {'cancelled': True}


def _member_event(app, db, me, event_id):
    from .models import EventMember
    event = _get(app, db, me, event_id)
    if not EventMember.objects.filter(event=event, user=me).exists():
        raise Error(403, '加入活动后才能查看和发送群聊消息。')
    return event


def messages(app, db, me, event_id, payload):
    from .models import EventMessage
    event = _member_event(app, db, me, event_id)
    try:
        after = max(int(payload.get('after') or 0), 0)
    except (TypeError, ValueError):
        raise Error(400, '参数无效。') from None
    query = EventMessage.objects.filter(event=event, author__in=_authors(app, db, me))
    rows = list(query.filter(id__gt=after).order_by('id')[:PAGE]) if after else list(reversed(query.order_by('-id')[:PAGE]))
    cache = {}
    return {'messages': [{'id': m.id, 'author': _person(app, db, m.author, cache), 'body': m.body,
                          'created_at': _stamp(m.created_at), 'mine': m.author == me} for m in rows]}


def say(app, db, me, event_id, payload):
    from .models import EventMessage
    event = _member_event(app, db, me, event_id)
    _require_published(db, me)
    body = _text(payload.get('body'), MESSAGE_LENGTH)
    app.rate(db, 'eventmsg:' + me, MESSAGES_PER_MINUTE, 60)
    message = EventMessage.objects.create(event=event, author=me, body=body)
    return {'message': {'id': message.id, 'author': _person(app, db, me, {}), 'body': body,
                        'created_at': _stamp(message.created_at), 'mine': True}}


def forget(user_ids):
    """Account deletion: hosted events go (with their members and chat); so do memberships and messages elsewhere."""
    from .models import Event, EventMember, EventMessage
    Event.objects.filter(host__in=user_ids).delete()
    EventMember.objects.filter(user__in=user_ids).delete()
    EventMessage.objects.filter(author__in=user_ids).delete()


def trim(keep_days, now):
    """Housekeeping: drop events (and their group chats) long after they took place."""
    from .models import Event
    Event.objects.filter(starts_at__lt=datetime.fromtimestamp(now, timezone.utc) - timedelta(days=keep_days)).delete()


def dispatch(app, db, me, method, path, payload):
    if not app.eligible(db, me):
        raise Error(403, '请先完成在校核验。')
    parts = path.split('/')[2:]  # after /events
    payload = payload or {}
    if len(parts) > 2 or any(len(p) > 20 for p in parts):
        raise Error(404, '接口不存在。')
    if not parts:
        if method == 'GET':
            return listing(app, db, me)
        if method == 'POST':
            return create(app, db, me, payload)
    if len(parts) == 1:
        if method == 'GET':
            return detail(app, db, me, parts[0])
        if method == 'DELETE':
            return cancel(app, db, me, parts[0])
    if len(parts) == 2 and parts[1] == 'join' and method == 'POST':
        return join(app, db, me, parts[0], payload)
    if len(parts) == 2 and parts[1] == 'messages':
        if method == 'GET':
            return messages(app, db, me, parts[0], payload)
        if method == 'POST':
            return say(app, db, me, parts[0], payload)
    raise Error(404, '接口不存在。')
