"""Owner-only web review queue. Replaces day-to-day use of the campus_operator CLI.

Only active Django superusers may open it. Every view and decision is written to the
audit log under the admin's username. Private student fields shown here (email and
student ID) are the minimum needed to judge a verification request.
"""
import re
from functools import wraps
from django.contrib import messages
from django.contrib.admin.views.decorators import staff_member_required
from django.core.exceptions import PermissionDenied
from django.http import Http404, HttpResponse
from django.shortcuts import redirect, render
from django.views.decorators.cache import never_cache
from django.views.decorators.clickjacking import xframe_options_sameorigin
from django.views.decorators.http import require_GET, require_POST
from . import pictures, square, videos
from .services import Error, get_service

ACTIONS = ('approve-user', 'reject-user', 'ban-user', 'approve-photo', 'reject-photo', 'resolve-report', 'remove-post',
           'remove-room-message', 'delete-picture', 'delete-video')
MEDIA_ID = re.compile(r'[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}|[0-9a-f]{32}')


def owner_only(view):
    @wraps(view)
    def wrapped(request, *args, **kwargs):
        if not (request.user.is_active and request.user.is_superuser):
            raise PermissionDenied
        return view(request, *args, **kwargs)
    # SimpleUI opens admin pages in same-origin tabs.
    return never_cache(staff_member_required(xframe_options_sameorigin(wrapped)))


def reviewer_name(request):
    return 'admin:' + request.user.get_username()


def _person(app, db, user_id):
    """Nickname and age for a queue row; tolerant of deleted accounts."""
    if not user_id:
        return {'id': '', 'nickname': '（账号已删除）', 'age': None}
    row = db.execute('SELECT id FROM users WHERE id=?', (user_id,)).fetchone()
    if not row:
        return {'id': user_id, 'nickname': '（账号已删除）', 'age': None}
    profile = app.me(db, user_id)['profile']
    return {'id': user_id, 'nickname': profile.get('nickname') or '（未填写昵称）', 'age': profile.get('age')}


@owner_only
@require_GET
def queue(request):
    from .models import PostReport, RoomMessageReport, SquarePicture, SquareVideo
    app = get_service()
    with app.db.transaction() as db:
        verifications = []
        for row in db.execute("SELECT v.user_id,v.updated_at,u.email FROM verifications v JOIN users u ON u.id=v.user_id WHERE v.status='pending' AND u.status='active' ORDER BY v.updated_at,v.user_id").fetchall():
            me = app.me(db, row['user_id'])
            verifications.append({'user_id': row['user_id'], 'email': row['email'], 'nickname': me['profile'].get('nickname', ''),
                                  'age': me['profile'].get('age'), 'student_id': me['private'].get('student_id', '')})
        photos = [{**row, 'owner': _person(app, db, row['owner_id'])} for row in
                  db.execute("SELECT id,owner_id,kind FROM media WHERE status='processing' ORDER BY created_at,id").fetchall()]
        reports = []
        for row in db.execute("SELECT id,reporter,target,category,details,created_at FROM reports WHERE status='pending' ORDER BY created_at,id").fetchall():
            try:
                details = app.unseal(row['details'])
            except Exception:
                details = '（无法解密举报内容，请检查密钥）'
            link = PostReport.objects.filter(report_id=row['id']).select_related('post').first()
            room_link = RoomMessageReport.objects.filter(report_id=row['id']).select_related('message').first()
            post = link.post if link else None
            message = room_link.message if room_link else None
            shown = (SquarePicture.objects.filter(post=post) if post else
                     SquarePicture.objects.filter(room_message=message) if message else SquarePicture.objects.none())
            reports.append({'id': row['id'], 'category': row['category'], 'details': details,
                            'post': post, 'message': message, 'pictures': list(shown.order_by('position').values_list('id', flat=True)),
                            'video': SquareVideo.objects.filter(post=post, status='ready').values_list('id', flat=True).first() if post else None,
                            'target': _person(app, db, row['target']), 'reporter': _person(app, db, row['reporter'])})
        app.audit(db, reviewer_name(request), 'queues.viewed', 'queues')
    import os
    return render(request, 'campus/moderation.html', {
        'title': '审核队列 Review queue', 'verifications': verifications, 'photos': photos, 'reports': reports,
        'policy_configured': bool(os.environ.get('VERIFICATION_POLICY')),
    })


@owner_only
@require_POST
def decide(request):
    action, target = request.POST.get('action', ''), request.POST.get('target', '')
    if action not in ACTIONS or not target or len(target) > 64:
        messages.error(request, '无效的审核操作。')
        return redirect('campus-moderation')
    try:
        app = get_service()
        if action in ('remove-post', 'remove-room-message', 'delete-picture', 'delete-video'):
            handler = {'remove-post': square.remove_post, 'remove-room-message': square.remove_room_message,
                       'delete-picture': square.delete_picture, 'delete-video': square.delete_video}[action]
            with app.db.transaction() as db:
                handler(app, db, target, reviewer_name(request))
        else:
            app.moderate(action, target, reviewer_name(request))
        messages.success(request, '操作完成，已写入审计记录。')
    except Error as exc:
        messages.error(request, exc.message)
    return redirect('campus-moderation')


@owner_only
@require_GET
def photo(request, media_id):
    """Shows one photo awaiting review. Files are never served from a public path."""
    if not MEDIA_ID.fullmatch(media_id):
        raise Http404
    app = get_service()
    with app.db.transaction() as db:
        row = db.execute("SELECT id FROM media WHERE id=? AND status IN ('processing','approved','rejected')", (media_id,)).fetchone()
        if not row:
            raise Http404
        data = app.photos.get(media_id)
        if data is None:
            raise Http404
        app.audit(db, reviewer_name(request), 'photo.reviewed', media_id)
    response = HttpResponse(data, content_type='image/jpeg')
    response['X-Content-Type-Options'] = 'nosniff'
    return response


@owner_only
@require_GET
def picture(request, picture_id):
    """Shows a Square picture that is part of a report. Never served from a public path."""
    from .models import SquarePicture
    if not MEDIA_ID.fullmatch(picture_id) or request.GET.get('size', 'thumb') not in ('thumb', 'full'):
        raise Http404
    app = get_service()
    with app.db.transaction() as db:
        if not SquarePicture.objects.filter(pk=picture_id).exists():
            raise Http404
        data = pictures.stores(app)[0 if request.GET.get('size') == 'full' else 1].get(picture_id)
        if data is None:
            raise Http404
        app.audit(db, reviewer_name(request), 'picture.reviewed', picture_id)
    response = HttpResponse(data, content_type='image/jpeg')
    response['X-Content-Type-Options'] = 'nosniff'
    return response



@owner_only
@require_GET
def video(request, video_id):
    """Shows a Square video (or its poster with ?kind=poster) that is part of a report. Never public."""
    from .models import SquareVideo
    kind = request.GET.get('kind', 'video')
    if not MEDIA_ID.fullmatch(video_id) or kind not in ('video', 'poster'):
        raise Http404
    app = get_service()
    video_store, poster_store = videos.stores(app)
    with app.db.transaction() as db:
        if not SquareVideo.objects.filter(pk=video_id, status='ready').exists():
            raise Http404
        if kind == 'poster':
            data = poster_store.get(video_id)
            if data is None:
                raise Http404
            response = HttpResponse(data, content_type='image/jpeg')
        else:
            opened = video_store.open(video_id)
            if opened is None:
                raise Http404
            from .api import _video_response
            response = _video_response({'_size': opened[0], '_stream': opened[1], '_type': 'video/mp4',
                                        '_range': request.headers.get('Range', ''), '_cache': 'private, no-store'})
        first_byte = request.headers.get('Range', '').partition('=')[2].split('-')[0]
        if kind == 'video' and first_byte in ('', '0'):
            app.audit(db, reviewer_name(request), 'video.reviewed', video_id)  # once per viewing (first range only)
    response['X-Content-Type-Options'] = 'nosniff'
    return response
