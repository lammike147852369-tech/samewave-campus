"""Campus Square: public posts with likes and comments, and one live chat room.
Posts carry up to 4 pictures or one video, and room messages 1 picture (see pictures.py, videos.py).

Everything here is visible to verified students of the same campus. Writing needs a
published profile, so every post has a visible author. Content from people who have
paused, lost verification, been banned, or are blocked in either direction is hidden.
"""
from django.db.models import Count, Q
from . import pictures, videos
from .services import Error

POST_LENGTH, COMMENT_LENGTH, ROOM_LENGTH = 500, 300, 300
MAX_TAGS, TAG_LENGTH = 3, 30
PAGE = 20
ROOM_PAGE = 50
POSTS_PER_HOUR, COMMENTS_PER_HOUR, ROOM_PER_MINUTE = 10, 60, 20
REPORT_CATEGORIES = ('harassment', 'fake_identity', 'inappropriate_content', 'other')


def _visible_authors(app, db, me):
    from . import matching
    authors = set(matching._candidates(app, db, me))
    if matching._own(db, me)[1]:
        authors.add(me)
    return authors


def _require_published(db, me):
    from . import matching
    if not matching._own(db, me)[1]:
        raise Error(409, '请先发布自己的资料，再在广场发言。')


def _text(value, limit):
    if not isinstance(value, str) or not value.strip() or len(value.strip()) > limit:
        raise Error(400, f'内容不能为空，且不超过 {limit} 字。')
    return value.strip()


def _body(payload, limit, has_pictures):
    """Text is required unless the post or message has a picture."""
    value = payload.get('body', '')
    if has_pictures and (value is None or (isinstance(value, str) and not value.strip())):
        return ''
    return _text(value, limit)


def _number(value):
    try:
        return max(int(value or 0), 0)
    except (TypeError, ValueError):
        raise Error(400, '参数无效。') from None


def _author(app, db, user_id, cache):
    if user_id not in cache:
        profile = app.public_profile(db, user_id)
        cache[user_id] = {k: profile.get(k) for k in ('id', 'nickname', 'photos')}
    return cache[user_id]


def _stamp(moment):
    return int(moment.timestamp())


def _post_view(app, db, post, me, cache, liked, photos, clips=None):
    return {'id': post.id, 'author': _author(app, db, post.author, cache), 'body': post.body, 'tags': post.tags,
            'created_at': _stamp(post.created_at), 'likes': post.like_count, 'liked': post.id in liked,
            'comments': post.comment_count, 'mine': post.author == me, 'pictures': photos.get(post.id, []),
            'video': (clips or {}).get(post.id)}


def _posts(authors):
    from .models import Post
    return Post.objects.filter(removed=False, author__in=authors).annotate(
        like_count=Count('likes', filter=Q(likes__user__in=authors), distinct=True),
        comment_count=Count('comments', filter=Q(comments__removed=False, comments__author__in=authors), distinct=True))


def _get_post(app, db, me, post_id):
    post = _posts(_visible_authors(app, db, me)).filter(pk=_number(post_id)).first()
    if not post:
        raise Error(404, '帖子不存在或不可见。')
    return post


def feed(app, db, me, payload):
    from .models import PostLike
    query = _posts(_visible_authors(app, db, me)).order_by('-id')
    before = _number(payload.get('before'))
    if before:
        query = query.filter(id__lt=before)
    rows = list(query[:PAGE + 1])
    page = rows[:PAGE]
    liked = set(PostLike.objects.filter(user=me, post__in=page).values_list('post_id', flat=True))
    photos = pictures.views_for('post', page)
    clips = videos.views_for(page)
    cache = {}
    return {'items': [_post_view(app, db, p, me, cache, liked, photos, clips) for p in page],
            'next_before': page[-1].id if len(rows) > PAGE else None}


def create_post(app, db, me, payload):
    from .models import Post
    _require_published(db, me)
    chosen = pictures.take(app, me, payload.get('pictures'), pictures.MAX_PER_POST)
    clip = videos.take(app, me, payload.get('video'))
    if chosen and clip is not None:
        raise Error(400, '一条动态只能附带图片或一个视频，不能同时附带。')
    body = _body(payload, POST_LENGTH, bool(chosen) or clip is not None)
    tags = payload.get('tags', [])
    if not isinstance(tags, list) or len(tags) > MAX_TAGS or any(not isinstance(t, str) or not t.strip() or len(t.strip()) > TAG_LENGTH for t in tags):
        raise Error(400, f'最多添加 {MAX_TAGS} 个兴趣标签，每个不超过 {TAG_LENGTH} 字。')
    app.rate(db, 'post:' + me, POSTS_PER_HOUR, 3600)
    post = Post.objects.create(author=me, body=body, tags=[' '.join(t.split()) for t in tags])
    pictures.attach(chosen, post=post)
    if clip is not None:
        videos.attach(clip, post)
    post.like_count = post.comment_count = 0
    return {'post': _post_view(app, db, post, me, {}, set(), {post.id: [pictures.view(p) for p in chosen]},
                               {post.id: videos.view(clip)} if clip is not None else {})}


def delete_post(app, db, me, post_id):
    from .models import Post, SquarePicture, SquareVideo
    if Post.objects.filter(pk=_number(post_id), author=me, removed=False).update(removed=True) != 1:
        raise Error(404, '帖子不存在，或不是你发布的。')
    pictures.delete(app, SquarePicture.objects.filter(post_id=_number(post_id)))  # pictures go with the post
    videos.delete(app, SquareVideo.objects.filter(post_id=_number(post_id)))  # and so does the video
    return {'deleted': True}


def like_post(app, db, me, post_id, payload):
    from .models import PostLike
    _require_published(db, me)
    post = _get_post(app, db, me, post_id)
    wanted = payload.get('like')
    if not isinstance(wanted, bool):
        raise Error(400, '参数无效。')
    if wanted:
        PostLike.objects.get_or_create(post=post, user=me)
    else:
        PostLike.objects.filter(post=post, user=me).delete()
    authors = _visible_authors(app, db, me)
    return {'liked': wanted, 'likes': PostLike.objects.filter(post=post, user__in=authors).count()}


def comments(app, db, me, post_id):
    from .models import Comment
    post = _get_post(app, db, me, post_id)
    authors = _visible_authors(app, db, me)
    cache = {}
    rows = Comment.objects.filter(post=post, removed=False, author__in=authors).order_by('id')[:200]
    return {'items': [{'id': c.id, 'author': _author(app, db, c.author, cache), 'body': c.body,
                       'created_at': _stamp(c.created_at), 'mine': c.author == me} for c in rows]}


def create_comment(app, db, me, post_id, payload):
    from .models import Comment
    _require_published(db, me)
    post = _get_post(app, db, me, post_id)
    body = _text(payload.get('body'), COMMENT_LENGTH)
    app.rate(db, 'comment:' + me, COMMENTS_PER_HOUR, 3600)
    comment = Comment.objects.create(post=post, author=me, body=body)
    return {'comment': {'id': comment.id, 'author': _author(app, db, me, {}), 'body': body,
                        'created_at': _stamp(comment.created_at), 'mine': True}}


def delete_comment(app, db, me, comment_id):
    from .models import Comment
    if Comment.objects.filter(pk=_number(comment_id), author=me, removed=False).update(removed=True) != 1:
        raise Error(404, '评论不存在，或不是你发布的。')
    return {'deleted': True}


def report_post(app, db, me, post_id, payload):
    """Files an ordinary report against the author and links it to the post for the reviewer."""
    from .models import PostReport
    from .services import uid
    post = _get_post(app, db, me, post_id)
    category, details = payload.get('category'), payload.get('details', '')
    if post.author == me or category not in REPORT_CATEGORIES or not isinstance(details, str) or len(details) > 1000:
        raise Error(400, '举报内容无效。')
    app.rate(db, 'report:' + me, 10, 3600)
    report_id = uid()
    db.execute('INSERT INTO reports(id,reporter,target,category,details,created_at) VALUES(?,?,?,?,?,?)',
               (report_id, me, post.author, category, app.seal(details), app.clock()))
    PostReport.objects.create(report_id=report_id, post=post)
    app.audit(db, me, 'report.created', post.author)
    return {'reported': True}


def remove_post(app, db, post_id, reviewer):
    """Moderator action: hide a post from everyone. The row is kept for the audit trail."""
    from .models import Post, SquarePicture, SquareVideo
    if Post.objects.filter(pk=_number(post_id), removed=False).update(removed=True) != 1:
        raise Error(404, '帖子不存在或已删除。')
    pictures.delete(app, SquarePicture.objects.filter(post_id=_number(post_id)))
    videos.delete(app, SquareVideo.objects.filter(post_id=_number(post_id)))
    app.audit(db, reviewer, 'remove-post', str(post_id))


def remove_room_message(app, db, message_id, reviewer):
    """Moderator action: delete a live-room message and its picture (the room is not an archive)."""
    from .models import RoomMessage, SquarePicture
    message_id = _number(message_id)
    if not RoomMessage.objects.filter(pk=message_id).exists():
        raise Error(404, '消息不存在或已删除。')
    pictures.delete(app, SquarePicture.objects.filter(room_message_id=message_id))
    RoomMessage.objects.filter(pk=message_id).delete()
    app.audit(db, reviewer, 'remove-room-message', str(message_id))


def delete_picture(app, db, picture_id, reviewer):
    """Moderator action: delete one picture from a post or message; the text stays."""
    from .models import SquarePicture
    if not pictures.delete(app, SquarePicture.objects.filter(pk=str(picture_id)[:36])):
        raise Error(404, '图片不存在或已删除。')
    app.audit(db, reviewer, 'delete-picture', str(picture_id))


def delete_video(app, db, video_id, reviewer):
    """Moderator action: delete the video from a post; the text stays."""
    from .models import SquareVideo
    if not videos.delete(app, SquareVideo.objects.filter(pk=str(video_id)[:36])):
        raise Error(404, '视频不存在或已删除。')
    app.audit(db, reviewer, 'delete-video', str(video_id))


def report_room_message(app, db, me, message_id, payload):
    """Like report_post, for a live-room message."""
    from .models import RoomMessage, RoomMessageReport
    from .services import uid
    message = RoomMessage.objects.filter(pk=_number(message_id), author__in=_visible_authors(app, db, me)).first()
    if not message:
        raise Error(404, '消息不存在或不可见。')
    category, details = payload.get('category'), payload.get('details', '')
    if message.author == me or category not in REPORT_CATEGORIES or not isinstance(details, str) or len(details) > 1000:
        raise Error(400, '举报内容无效。')
    app.rate(db, 'report:' + me, 10, 3600)
    report_id = uid()
    db.execute('INSERT INTO reports(id,reporter,target,category,details,created_at) VALUES(?,?,?,?,?,?)',
               (report_id, me, message.author, category, app.seal(details), app.clock()))
    RoomMessageReport.objects.create(report_id=report_id, message=message)
    app.audit(db, me, 'report.created', message.author)
    return {'reported': True}


def room(app, db, me, payload):
    from .models import RoomMessage
    authors = _visible_authors(app, db, me)
    after = _number(payload.get('after'))
    query = RoomMessage.objects.filter(author__in=authors)
    rows = list(query.filter(id__gt=after).order_by('id')[:ROOM_PAGE]) if after else list(reversed(query.order_by('-id')[:ROOM_PAGE]))
    photos = pictures.views_for('room_message', rows)
    cache = {}
    return {'messages': [{'id': m.id, 'author': _author(app, db, m.author, cache), 'body': m.body,
                          'created_at': _stamp(m.created_at), 'mine': m.author == me,
                          'picture': (photos.get(m.id) or [None])[0]} for m in rows]}


def say(app, db, me, payload):
    from .models import RoomMessage
    _require_published(db, me)
    picture_id = payload.get('picture')
    chosen = pictures.take(app, me, None if picture_id is None else [picture_id], pictures.MAX_PER_MESSAGE)
    body = _body(payload, ROOM_LENGTH, bool(chosen))
    app.rate(db, 'room:' + me, ROOM_PER_MINUTE, 60)
    message = RoomMessage.objects.create(author=me, body=body)
    pictures.attach(chosen, message=message)
    return {'message': {'id': message.id, 'author': _author(app, db, me, {}), 'body': body,
                        'created_at': _stamp(message.created_at), 'mine': True,
                        'picture': pictures.view(chosen[0]) if chosen else None}}


def forget(user_ids, app=None):
    """Account deletion: remove everything these accounts wrote, liked or uploaded on the Square."""
    from .models import Comment, Post, PostLike, RoomMessage, SquarePicture, SquareVideo
    owned = SquarePicture.objects.filter(Q(owner__in=user_ids) | Q(post__author__in=user_ids) | Q(room_message__author__in=user_ids))
    clips = SquareVideo.objects.filter(Q(owner__in=user_ids) | Q(post__author__in=user_ids))
    if app is not None:
        pictures.delete(app, owned)
        videos.delete(app, clips)
    else:
        owned.delete()  # files are then removed by the hourly orphan sweep
        clips.delete()
    Post.objects.filter(author__in=user_ids).delete()  # cascades to its likes, comments and report links
    Comment.objects.filter(author__in=user_ids).delete()
    PostLike.objects.filter(user__in=user_ids).delete()
    RoomMessage.objects.filter(author__in=user_ids).delete()


def trim_room(keep_days, now, app=None):
    """Housekeeping: the live room is not an archive. Old messages go, with their pictures."""
    from datetime import datetime, timedelta, timezone
    from .models import RoomMessage, SquarePicture
    old = RoomMessage.objects.filter(created_at__lt=datetime.fromtimestamp(now, timezone.utc) - timedelta(days=keep_days))
    if app is not None:
        pictures.delete(app, SquarePicture.objects.filter(room_message__in=old))
    old.delete()


def _video_route(app, db, me, method, parts, payload):
    """POST videos (start) -> POST videos/<id>/chunk?offset= (raw) ... -> POST videos/<id>/complete,
    GET videos/<id> (upload status), DELETE videos/<id> (cancel), GET videos/<id>/file?kind=video|poster."""
    if parts == ['videos'] and method == 'POST':
        return videos.start(app, db, me, payload)
    if len(parts) == 2:
        if method == 'GET':
            return videos.status(app, db, me, parts[1])
        if method == 'DELETE':
            return videos.cancel(app, db, me, parts[1])
    if len(parts) == 3:
        if parts[2] == 'chunk' and method == 'POST':
            return videos.chunk(app, db, me, parts[1], payload)
        if parts[2] == 'complete' and method == 'POST':
            return videos.complete(app, db, me, parts[1], payload)
        if parts[2] == 'file' and method == 'GET':
            return videos.serve(app, db, me, parts[1], payload)
    raise Error(404, '接口不存在。')


def dispatch(app, db, me, method, path, payload):
    if not app.eligible(db, me):
        raise Error(403, '请先完成在校核验。')
    parts = path.split('/')[2:]  # after /square
    payload = payload or {}
    if len(parts) > 3 or any(len(p) > (36 if i == 1 and parts[0] in ('pictures', 'videos') else 20) for i, p in enumerate(parts)):
        raise Error(404, '接口不存在。')
    if parts[:1] == ['videos']:
        return _video_route(app, db, me, method, parts, payload)
    if parts == ['pictures'] and method == 'POST':
        return pictures.upload(app, db, me, payload)
    if len(parts) == 2 and parts[0] == 'pictures' and method == 'GET':
        return pictures.serve(app, db, me, parts[1], payload)
    if parts == ['posts']:
        if method == 'GET':
            return feed(app, db, me, payload)
        if method == 'POST':
            return create_post(app, db, me, payload)
    if len(parts) == 2 and parts[0] == 'posts' and method == 'DELETE':
        return delete_post(app, db, me, parts[1])
    if len(parts) == 3 and parts[0] == 'posts':
        if parts[2] == 'like' and method == 'POST':
            return like_post(app, db, me, parts[1], payload)
        if parts[2] == 'comments' and method == 'GET':
            return comments(app, db, me, parts[1])
        if parts[2] == 'comments' and method == 'POST':
            return create_comment(app, db, me, parts[1], payload)
        if parts[2] == 'report' and method == 'POST':
            return report_post(app, db, me, parts[1], payload)
    if len(parts) == 2 and parts[0] == 'comments' and method == 'DELETE':
        return delete_comment(app, db, me, parts[1])
    if parts == ['room']:
        if method == 'GET':
            return room(app, db, me, payload)
        if method == 'POST':
            return say(app, db, me, payload)
    if len(parts) == 3 and parts[0] == 'room' and parts[2] == 'report' and method == 'POST':
        return report_room_message(app, db, me, parts[1], payload)
    raise Error(404, '接口不存在。')
