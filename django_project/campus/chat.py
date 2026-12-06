"""Private chat between two students who like each other.

A conversation exists only while the match does: both likes present and each profile
visible to the other. Message text is encrypted at rest with the profile key.
WhatsApp and Instagram are never shown automatically; each person chooses, per
match and per channel, whether to share their own.
"""
from django.db.models import Q
from . import events
from .services import Error

MAX_LENGTH = 1000
PAGE = 50
MESSAGES_PER_MINUTE = 30
CHANNELS = ('whatsapp', 'instagram')


def _pair(a, b):
    return (a, b) if a < b else (b, a)


def _is_match(app, db, me, peer):
    from .models import Like
    return (isinstance(peer, str) and peer != me
            and Like.objects.filter(from_user=me, to_user=peer).exists()
            and Like.objects.filter(from_user=peer, to_user=me).exists()
            and app.visible(db, me, peer))


def _require_match(app, db, me, peer):
    if not _is_match(app, db, me, peer):
        raise Error(404, '对话不存在。只有互相喜欢且资料可见时才能聊天。')


def _thread(me, peer):
    from .models import Message
    a, b = _pair(me, peer)
    return Message.objects.filter(user_a=a, user_b=b)


def _view(app, message, me):
    view = {'id': message.id, 'mine': message.sender == me, 'body': app.unseal(message.body),
            'created_at': int(message.created_at.timestamp())}
    if message.event_id:
        # An invitation. `event` is None once the event has been cancelled or removed.
        from .models import Event
        event = Event.objects.filter(pk=message.event_id, cancelled=False).first()
        view['invite'] = True
        view['event'] = events.brief(event) if event else None
    return view


def _unread(me, peer):
    from .models import ChatRead
    seen = ChatRead.objects.filter(user=me, peer=peer).values_list('last_read', flat=True).first() or 0
    return _thread(me, peer).filter(id__gt=seen).exclude(sender=me).count()


def conversations(app, db, me):
    from . import matching
    items = []
    for person in matching.matches(app, db, me)['items']:
        last = _thread(me, person['id']).order_by('-id').first()
        items.append({'peer': {k: person[k] for k in ('id', 'nickname', 'photos')},
                      'last_message': _view(app, last, me) if last else None, 'unread': _unread(me, person['id'])})
    # Conversations with the newest message first; matches without messages keep match order after them.
    items.sort(key=lambda c: -(c['last_message']['id'] if c['last_message'] else 0))
    return {'items': items}


def thread(app, db, me, peer, payload):
    from .models import ChatRead, ContactShare
    _require_match(app, db, me, peer)
    try:
        after = int(payload.get('after') or 0)
    except (TypeError, ValueError):
        raise Error(400, '参数无效。') from None
    query = _thread(me, peer)
    if after > 0:
        rows = list(query.filter(id__gt=after).order_by('id')[:PAGE])
    else:
        rows = list(reversed(query.order_by('-id')[:PAGE]))
    if rows:
        ChatRead.objects.update_or_create(user=me, peer=peer, defaults={'last_read': rows[-1].id})
    shared_with_me = set(ContactShare.objects.filter(from_user=peer, to_user=me).values_list('channel', flat=True))
    peer_private = app.me(db, peer)['private'] if shared_with_me else {}
    from . import matching
    profile = app.public_profile(db, peer)
    return {'peer': {k: v for k, v in profile.items() if k in ('id', 'nickname', 'photos')},
            'shared_interests': matching._shared(profile.get('interests', []), matching._own(db, me)[0]),
            'messages': [_view(app, m, me) for m in rows],
            'peer_contacts': {c: peer_private[c] for c in CHANNELS if c in shared_with_me and peer_private.get(c)},
            'my_shared': sorted(ContactShare.objects.filter(from_user=me, to_user=peer).values_list('channel', flat=True))}


def send(app, db, me, peer, payload):
    from .models import ChatRead, Message
    _require_match(app, db, me, peer)
    event_id = None
    if 'event_id' in payload:
        # Invite the match to an event. Both people must be able to see it.
        event = events.visible_event(app, db, me, payload['event_id'])
        if not event or not events.visible_event(app, db, peer, event.id):
            raise Error(404, '活动不存在、已结束，或对方无法看到。')
        event_id, body = event.id, ''
    else:
        body = payload.get('body')
        if not isinstance(body, str) or not body.strip() or len(body.strip()) > MAX_LENGTH:
            raise Error(400, f'消息不能为空，且不超过 {MAX_LENGTH} 字。')
    app.rate(db, 'msg:' + me, MESSAGES_PER_MINUTE, 60)
    a, b = _pair(me, peer)
    message = Message.objects.create(user_a=a, user_b=b, sender=me, body=app.seal(body.strip()), event_id=event_id)
    ChatRead.objects.update_or_create(user=me, peer=peer, defaults={'last_read': message.id})
    return {'message': _view(app, message, me)}


def share_contact(app, db, me, peer, payload):
    from .models import ContactShare
    _require_match(app, db, me, peer)
    channel, share = payload.get('channel'), payload.get('share')
    if channel not in CHANNELS or not isinstance(share, bool):
        raise Error(400, '请选择要共享的联系方式。')
    if share:
        if not app.me(db, me)['private'].get(channel):
            raise Error(409, '你还没有填写这项联系方式。')
        _, created = ContactShare.objects.get_or_create(from_user=me, to_user=peer, channel=channel)
        if created:
            app.audit(db, me, 'contact.shared.' + channel, peer)
    else:
        ContactShare.objects.filter(from_user=me, to_user=peer, channel=channel).delete()
    return {'my_shared': sorted(ContactShare.objects.filter(from_user=me, to_user=peer).values_list('channel', flat=True))}


def unshare_pair(a, b):
    """The match ended (unlike or block): withdraw contact sharing in both directions."""
    from .models import ChatRead, ContactShare
    ContactShare.objects.filter(Q(from_user=a, to_user=b) | Q(from_user=b, to_user=a)).delete()
    ChatRead.objects.filter(Q(user=a, peer=b) | Q(user=b, peer=a)).delete()


def forget(user_ids):
    """Account deletion: remove every conversation these accounts took part in."""
    from .models import ChatRead, ContactShare, Message
    Message.objects.filter(Q(user_a__in=user_ids) | Q(user_b__in=user_ids)).delete()
    ContactShare.objects.filter(Q(from_user__in=user_ids) | Q(to_user__in=user_ids)).delete()
    ChatRead.objects.filter(Q(user__in=user_ids) | Q(peer__in=user_ids)).delete()


def dispatch(app, db, me, method, path, payload):
    if not app.eligible(db, me):
        raise Error(403, '请先完成在校核验。')
    parts = path.split('/')[1:]  # ['chats'] | ['chats', peer] | ['chats', peer, action]
    if len(parts) > 3 or any(len(p) > 64 for p in parts):
        raise Error(404, '接口不存在。')
    if method == 'GET' and len(parts) == 1:
        return conversations(app, db, me)
    if method == 'GET' and len(parts) == 2:
        return thread(app, db, me, parts[1], payload or {})
    if method == 'POST' and len(parts) == 3 and parts[2] == 'messages':
        return send(app, db, me, parts[1], payload or {})
    if method == 'POST' and len(parts) == 3 and parts[2] == 'contact':
        return share_contact(app, db, me, parts[1], payload or {})
    raise Error(404, '接口不存在。')
