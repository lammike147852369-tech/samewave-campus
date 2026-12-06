"""Campus Square through the real student API: posts, likes, comments, reports, live room."""
import os
from datetime import timedelta
from unittest.mock import patch
from django.contrib.auth import get_user_model
from django.test import Client, TestCase
from django.utils import timezone
from .models import Comment, Post, PostLike, PostReport, RoomMessage
from .test_api import StudentApiFixture
from .test_matching import POLICY, Student


class SquareTest(StudentApiFixture, TestCase):
    def setUp(self):
        super().setUp()
        env = patch.dict(os.environ, POLICY)
        env.start()
        self.addCleanup(env.stop)

    def post(self, student, body='周五晚上图书馆门口桌游，缺两个人', tags=()):
        response = student.call('/square/posts', 'POST', {'body': body, 'tags': list(tags)})
        self.assertEqual(response.status_code, 200, response.content)
        return response.json()['post']

    def feed(self, student):
        response = student.call('/square/posts')
        self.assertEqual(response.status_code, 200, response.content)
        return response.json()['items']

    def test_post_feed_like_and_comment_flow(self):
        a, b = Student(self, 'a', ['桌游']), Student(self, 'b', ['桌游'])
        created = self.post(a, '  周五桌游，<b>欢迎</b>新手 ', ['桌游', ' 新手  友好 '])
        self.assertEqual((created['body'], created['tags'], created['mine'], created['likes'], created['comments']), ('周五桌游，<b>欢迎</b>新手', ['桌游', '新手 友好'], True, 0, 0))
        self.assertEqual(created['author'], {'id': a.id, 'nickname': 'a', 'photos': []})
        seen = self.feed(b)[0]
        self.assertEqual((seen['mine'], seen['liked'], seen['author']['nickname']), (False, False, 'a'))
        for field in ('email', 'student_id', 'whatsapp', 'instagram'):
            self.assertNotIn(field, str(seen))
        for _ in range(2):  # liking twice counts once
            liked = b.call(f"/square/posts/{seen['id']}/like", "POST", {"like": True}).json()
            self.assertEqual((liked["liked"], liked["likes"]), (True, 1))
        self.assertEqual(PostLike.objects.count(), 1)
        self.assertEqual((self.feed(b)[0]['liked'], self.feed(a)[0]['likes'], self.feed(a)[0]['liked']), (True, 1, False))
        comment = b.call(f'/square/posts/{seen["id"]}/comments', 'POST', {'body': ' 我来！ '}).json()['comment']
        self.assertEqual((comment['body'], comment['mine'], comment['author']['nickname']), ('我来！', True, 'b'))
        listed = a.call(f'/square/posts/{seen["id"]}/comments').json()['items']
        self.assertEqual([(c['body'], c['mine']) for c in listed], [('我来！', False)])
        self.assertEqual(self.feed(a)[0]['comments'], 1)
        self.assertEqual(b.call(f'/square/posts/{seen["id"]}/like', 'POST', {'like': False}).json()['likes'], 0)
        self.assertEqual(a.call(f'/square/comments/{comment["id"]}', 'DELETE').status_code, 404)  # not a's comment
        self.assertEqual(b.call(f'/square/comments/{comment["id"]}', 'DELETE').status_code, 200)
        self.assertEqual(self.feed(a)[0]['comments'], 0)
        self.assertEqual(b.call(f'/square/posts/{seen["id"]}', 'DELETE').status_code, 404)  # not b's post
        self.assertEqual(a.call(f'/square/posts/{seen["id"]}', 'DELETE').status_code, 200)
        self.assertEqual((self.feed(a), self.feed(b)), ([], []))
        self.assertEqual(b.call(f'/square/posts/{seen["id"]}/comments').status_code, 404)

    def test_feed_is_newest_first_and_paged(self):
        a = Student(self, 'a', ['桌游'])
        with patch('campus.square.POSTS_PER_HOUR', 100):
            ids = [self.post(a, f'帖子 {i}')['id'] for i in range(23)]
        first = a.call('/square/posts').json()
        self.assertEqual([p['id'] for p in first['items']], ids[::-1][:20])
        second = a.call(f'/square/posts?before={first["next_before"]}').json()
        self.assertEqual(([p['id'] for p in second['items']], second['next_before']), (ids[::-1][20:], None))
        self.assertEqual(a.call('/square/posts?before=abc').status_code, 400)

    def test_reading_needs_verification_and_writing_needs_a_published_profile(self):
        a = Student(self, 'a', ['桌游'])
        draft = Student(self, 'draft', ['桌游'], publish=False)
        post = self.post(a)
        self.assertEqual(Client().get('/api/v1/square/posts').status_code, 401)
        self.assertEqual(Client().get('/api/v1/square/room').status_code, 401)
        for path in ('/square/posts', '/square/room', f'/square/posts/{post["id"]}/comments'):
            self.assertEqual(draft.call(path).status_code, 403)
        self.assertEqual(a.call('/square/posts', 'POST', {'body': 'x'}, csrf='wrong').status_code, 403)
        a.call('/me/profile/pause', 'POST')
        self.assertEqual(self.feed(a), [])  # own posts are hidden too while paused
        for path, data in (('/square/posts', {'body': 'x'}), ('/square/room', {'body': 'x'}), (f'/square/posts/{post["id"]}/like', {'like': True}), (f'/square/posts/{post["id"]}/comments', {'body': 'x'})):
            self.assertEqual(a.call(path, 'POST', data).status_code, 409, path)
        a.call('/me/profile/publish', 'POST')
        self.assertEqual(len(self.feed(a)), 1)
        for bad in ({'body': ''}, {'body': '   '}, {'body': 'x' * 501}, {'body': 5}, {'body': 'ok', 'tags': 'x'}, {'body': 'ok', 'tags': ['a', 'b', 'c', 'd']}, {'body': 'ok', 'tags': ['x' * 31]}, {'body': 'ok', 'tags': [1]}):
            self.assertEqual(a.call('/square/posts', 'POST', bad).status_code, 400, bad)
        self.assertEqual(a.call(f'/square/posts/{post["id"]}/comments', 'POST', {'body': 'x' * 301}).status_code, 400)
        self.assertEqual(a.call(f'/square/posts/{post["id"]}/like', 'POST', {'like': 'yes'}).status_code, 400)
        for method, path in (('PATCH', '/square/posts'), ('GET', '/square/unknown'), ('DELETE', '/square/room'), ('GET', '/square/posts/1/like/extra'), ('POST', '/square/posts/999999/like'), ('GET', '/square/' + 'x' * 30)):
            self.assertIn(a.call(path, method, {'like': True}).status_code, (404,), path)
        self.assertEqual(Post.objects.count(), 1)

    def test_rate_limits(self):
        a = Student(self, 'a', ['桌游'])
        with patch('campus.square.POSTS_PER_HOUR', 2), patch('campus.square.ROOM_PER_MINUTE', 1), patch('campus.square.COMMENTS_PER_HOUR', 1):
            self.assertEqual([a.call('/square/posts', 'POST', {'body': 'x'}).status_code for _ in range(3)], [200, 200, 429])
            self.assertEqual([a.call('/square/room', 'POST', {'body': 'x'}).status_code for _ in range(2)], [200, 429])
            post = Post.objects.first().id
            self.assertEqual([a.call(f'/square/posts/{post}/comments', 'POST', {'body': 'x'}).status_code for _ in range(2)], [200, 429])

    def test_blocked_paused_and_deleted_people_disappear_from_the_square(self):
        a, b, c = Student(self, 'a', ['桌游']), Student(self, 'b', ['桌游']), Student(self, 'c', ['桌游'])
        post_a, post_b = self.post(a, 'from a'), self.post(b, 'from b')
        for who in (b, c):
            who.call(f'/square/posts/{post_a["id"]}/like', 'POST', {'like': True})
            who.call(f'/square/posts/{post_a["id"]}/comments', 'POST', {'body': 'by ' + who.id[:4]})
        for who in (a, b, c):
            who.call('/square/room', 'POST', {'body': 'room ' + who.id[:4]})
        self.assertEqual((self.feed(a)[1]['likes'], self.feed(a)[1]['comments']), (2, 2))
        a.call('/blocks', 'POST', {'target_id': b.id})
        self.assertEqual([p['body'] for p in self.feed(a)], ['from a'])  # b's post hidden from a
        self.assertEqual([p['body'] for p in self.feed(b)], ['from b'])  # and a's from b
        self.assertEqual((self.feed(a)[0]['likes'], self.feed(a)[0]['comments']), (1, 1))  # b's like and comment not counted
        self.assertEqual(len(a.call(f'/square/posts/{post_a["id"]}/comments').json()['items']), 1)
        self.assertEqual(b.call(f'/square/posts/{post_a["id"]}/comments', 'POST', {'body': 'x'}).status_code, 404)
        self.assertEqual(len(a.call('/square/room').json()['messages']), 2)
        self.assertEqual(len(c.call('/square/room').json()['messages']), 3)  # c blocked nobody
        c.call('/me/profile/pause', 'POST')
        self.assertEqual((self.feed(a)[0]['likes'], len(a.call('/square/room').json()['messages'])), (0, 1))
        c.call('/me/profile/publish', 'POST')
        self.assertEqual(c.call('/me', 'DELETE').status_code, 200)
        self.assertFalse(Comment.objects.filter(author=c.id).exists() or PostLike.objects.filter(user=c.id).exists() or RoomMessage.objects.filter(author=c.id).exists())
        self.assertEqual(a.call('/me', 'DELETE').status_code, 200)
        self.assertEqual([p.body for p in Post.objects.all()], ['from b'])  # a's post, with b's like and comment on it, is gone
        self.assertEqual((Comment.objects.count(), PostLike.objects.count(), RoomMessage.objects.count()), (0, 0, 1))

    def test_live_room_returns_recent_lines_then_only_new_ones_and_is_trimmed(self):
        a, b = Student(self, 'a', ['桌游']), Student(self, 'b', ['桌游'])
        first = a.call('/square/room', 'POST', {'body': ' 有人去食堂吗 '}).json()['message']
        self.assertEqual((first['body'], first['mine'], first['author']['nickname']), ('有人去食堂吗', True, 'a'))
        b.call('/square/room', 'POST', {'body': '我去'})
        seen = b.call('/square/room').json()['messages']
        self.assertEqual([(m['body'], m['mine']) for m in seen], [('有人去食堂吗', False), ('我去', True)])
        self.assertEqual([m['body'] for m in a.call(f'/square/room?after={first["id"]}').json()['messages']], ['我去'])
        self.assertEqual(a.call(f'/square/room?after={seen[-1]["id"]}').json()['messages'], [])
        self.assertEqual(a.call('/square/room', 'POST', {'body': 'x' * 301}).status_code, 400)
        RoomMessage.objects.filter(pk=first['id']).update(created_at=timezone.now() - timedelta(days=31))
        self.app.clock = lambda: int(timezone.now().timestamp())
        self.app.cleanup()
        self.assertEqual([m.body for m in RoomMessage.objects.all()], ['我去'])

    def test_reported_post_reaches_the_owner_who_can_remove_it(self):
        a, b = Student(self, 'a', ['桌游']), Student(self, 'b', ['桌游'])
        post = self.post(a, '不合适的内容 <script>')
        self.assertEqual(a.call(f'/square/posts/{post["id"]}/report', 'POST', {'category': 'other'}).status_code, 400)  # own post
        for bad in ({'category': 'nonsense'}, {'category': 'other', 'details': 'x' * 1001}, {'category': 'other', 'details': 5}):
            self.assertEqual(b.call(f'/square/posts/{post["id"]}/report', 'POST', bad).status_code, 400)
        self.assertEqual(b.call(f'/square/posts/{post["id"]}/report', 'POST', {'category': 'inappropriate_content', 'details': '请处理'}).status_code, 200)
        self.assertEqual(PostReport.objects.count(), 1)
        stub = patch('campus.moderation.get_service', return_value=self.app)
        stub.start(); self.addCleanup(stub.stop)
        owner = get_user_model().objects.create_superuser(username='owner-test', email='owner@example.test', password='Test-only-8v$93k')
        admin = Client(enforce_csrf_checks=True); admin.force_login(owner)
        page = admin.get('/admin/moderation/')
        html = page.content.decode()
        self.assertIn('不合适的内容 &lt;script&gt;', html); self.assertIn('请处理', html); self.assertIn('删除帖子 Remove post', html)
        token = admin.cookies['csrftoken'].value
        member = Client(); member.force_login(get_user_model().objects.create_user(username='staff-test', is_staff=True))
        self.assertEqual(member.post('/admin/moderation/decide/', {'action': 'remove-post', 'target': post['id']}).status_code, 403)
        self.assertEqual(admin.post('/admin/moderation/decide/', {'action': 'remove-post', 'target': post['id'], 'csrfmiddlewaretoken': token}).status_code, 302)
        self.assertEqual((self.feed(a), self.feed(b)), ([], []))
        self.assertTrue(Post.objects.get(pk=post['id']).removed)  # kept for the audit trail
        with self.app.db.transaction() as db:
            audit = db.execute("SELECT actor,target FROM audit_logs WHERE action='remove-post'").fetchall()
        self.assertEqual(audit, [{'actor': 'admin:owner-test', 'target': str(post['id'])}])
        after = admin.get('/admin/moderation/').content.decode()
        self.assertIn('已删除 removed', after); self.assertNotIn('删除帖子 Remove post', after)
        self.assertEqual(admin.post('/admin/moderation/decide/', {'action': 'remove-post', 'target': 'abc', 'csrfmiddlewaretoken': token}).status_code, 302)
