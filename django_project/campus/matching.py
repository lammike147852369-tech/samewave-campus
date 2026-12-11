"""Interest matching, likes and mutual matches.

Rule-based, not AI: people are ranked by the interests they share with the viewer,
and an interest that few students have counts for more than a common one. Country
and star sign are never used. A like stays private until the other person likes back.
"""
import hashlib
import json
import math
from collections import Counter
from django.db.models import Q
from .services import Error

SUGGESTION_LIMIT = 20
LIKES_PER_HOUR = 100


def norm(tag):
    return ' '.join(str(tag).split()).casefold()


def _own(db, me):
    row = db.execute('SELECT data,visibility FROM profiles WHERE user_id=?', (me,)).fetchone()
    data = json.loads(row['data']) if row else {}
    return {norm(t) for t in data.get('interests', [])}, bool(row and row['visibility'] == 'published')


def _candidates(app, db, me):
    """Published, verified students on the same campus, minus blocks in either direction."""
    rows = db.execute(
        "SELECT p.user_id,p.data FROM profiles p JOIN users u ON u.id=p.user_id JOIN verifications v ON v.user_id=u.id "
        "WHERE u.campus=? AND u.status='active' AND v.status='approved' AND v.expires>? AND p.visibility='published' AND p.user_id<>? "
        "AND NOT EXISTS(SELECT 1 FROM blocks b WHERE (b.blocker=? AND b.blocked=p.user_id) OR (b.blocker=p.user_id AND b.blocked=?))",
        (app.campus, app.clock(), me, me, me)).fetchall()
    return {r['user_id']: json.loads(r['data']).get('interests', []) for r in rows}


def _require_eligible(app, db, me):
    if not app.eligible(db, me):
        raise Error(403, '请先完成在校核验。')


def _shared(theirs, mine):
    return [t for t in theirs if norm(t) in mine]


def suggestions(app, db, me):
    from .models import Like
    _require_eligible(app, db, me)
    mine, _ = _own(db, me)
    people = _candidates(app, db, me)
    total = len(people) + 1
    frequency = Counter(n for tags in people.values() for n in {norm(t) for t in tags})
    frequency.update(mine)
    rare_limit = max(2, math.ceil(total * 0.1))
    liked = set(Like.objects.filter(from_user=me).values_list('to_user', flat=True))
    liked_me = set(Like.objects.filter(to_user=me).values_list('from_user', flat=True))
    ranked = []
    for user_id, tags in people.items():
        if user_id in liked and user_id in liked_me:
            continue  # already a mutual match; listed under /matches
        shared = _shared(tags, mine)
        score = sum(1 + math.log(total / frequency[norm(t)]) for t in shared)
        # Ties are ordered per viewer, so nobody is always listed first.
        tie = hashlib.sha256((me + ':' + user_id).encode()).hexdigest()
        ranked.append((-score, -len(shared), tie, user_id, shared))
    items = []
    for _, _, _, user_id, shared in sorted(ranked)[:SUGGESTION_LIMIT]:
        items.append({**app.public_profile(db, user_id), 'shared_interests': shared,
                      'rare_shared_interests': [t for t in shared if frequency[norm(t)] <= rare_limit],
                      'liked': user_id in liked})
    return {'items': items, 'method': 'shared-interest-rules', 'ai': False}


def like(app, db, me, payload):
    from .models import Like
    target = payload.get('target_id')
    if target == me or not isinstance(target, str) or not app.visible(db, me, target):
        raise Error(404, '资料不存在或不可见。')
    if not _own(db, me)[1]:
        raise Error(409, '请先发布自己的资料，再关注别人。')
    app.rate(db, 'like:' + me, LIKES_PER_HOUR, 3600)
    _, created = Like.objects.get_or_create(from_user=me, to_user=target)
    matched = Like.objects.filter(from_user=target, to_user=me).exists()
    if created and matched:
        app.audit(db, me, 'match.created', target)
    return {'liked': True, 'matched': matched}


def unlike(app, db, me, target):
    from .models import Like
    Like.objects.filter(from_user=me, to_user=target).delete()
    return {'liked': False, 'matched': False}


def matches(app, db, me):
    from .models import Like
    _require_eligible(app, db, me)
    mine, _ = _own(db, me)
    sent = dict(Like.objects.filter(from_user=me).values_list('to_user', 'created_at'))
    received = dict(Like.objects.filter(to_user=me, from_user__in=sent).values_list('from_user', 'created_at'))
    newest_first = sorted(received, key=lambda user_id: max(sent[user_id], received[user_id]), reverse=True)
    items = []
    for user_id in newest_first:
        if app.visible(db, me, user_id):  # paused, unverified, banned or blocked people drop out
            profile = app.public_profile(db, user_id)
            items.append({**profile, 'shared_interests': _shared(profile['interests'], mine)})
    return {'items': items}


def mutual_ids(me):
    """Accounts that like `me` and are liked back. Visibility is checked by the caller."""
    from .models import Like
    sent = set(Like.objects.filter(from_user=me).values_list('to_user', flat=True))
    return set(Like.objects.filter(to_user=me, from_user__in=sent).values_list('from_user', flat=True))


def follow_state(me, user_ids):
    """For each id: whether `me` follows them, and whether the follow is mutual.

    Follows are private (owner decision 2026-12-11): someone who follows `me` is never
    revealed unless `me` follows them back, so `mutual` is only true when both follow.
    A follow is stored as a Like; the old name is kept so existing matches carry over."""
    from .models import Like
    ids = [i for i in user_ids if isinstance(i, str)]
    following = set(Like.objects.filter(from_user=me, to_user__in=ids).values_list('to_user', flat=True))
    back = set(Like.objects.filter(to_user=me, from_user__in=following).values_list('from_user', flat=True))
    return {i: {'following': i in following, 'mutual': i in back} for i in ids}


def forget(user_ids):
    """Remove every like to or from these accounts (block, deletion)."""
    from .models import Like
    Like.objects.filter(Q(from_user__in=user_ids) | Q(to_user__in=user_ids)).delete()


def forget_pair(a, b):
    from .models import Like
    Like.objects.filter(Q(from_user=a, to_user=b) | Q(from_user=b, to_user=a)).delete()


def dispatch(app, db, me, method, path, payload):
    if method == 'GET' and path == '/matches/suggestions':
        return suggestions(app, db, me)
    if method == 'GET' and path == '/matches':
        return matches(app, db, me)
    if method == 'POST' and path == '/likes':
        return like(app, db, me, payload or {})
    if method == 'DELETE' and path.startswith('/likes/') and path.count('/') == 2 and len(path) <= 80:
        return unlike(app, db, me, path.rsplit('/', 1)[1])
    raise Error(404, '接口不存在。')
