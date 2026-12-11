"""Interest matching, likes and mutual matches through the real student API."""
import json
import os
from unittest.mock import patch
from django.test import Client, TestCase
from .models import Like
from .test_api import StudentApiFixture

POLICY = {'MINIMUM_AGE': '18', 'VERIFICATION_POLICY': 'TEST_ONLY_MANUAL_REVIEW'}


class Student:
    """One logged-in browser."""
    def __init__(self, case, name, interests, publish=True, **profile):
        self.case, self.client = case, Client(enforce_csrf_checks=True)
        self.django_csrf = self.client.get('/api/v1/config').json()['django_csrf']
        email = name + '@example.test'
        self.csrf = ''
        assert self.call('/auth/email-code', 'POST', {'email': email}).status_code == 200
        self.csrf = self.call('/auth/verify', 'POST', {'email': email, 'code': case.mail[email]}).json()['csrf']
        me = self.call('/me').json()
        self.id = me['user']['id']
        saved = self.call('/me/profile', 'PATCH', {'version': me['version'],
            'profile': {'nickname': name, 'age': 21, 'interests': interests, **profile},
            'private': {'student_id': 'ID-' + name, 'whatsapp': '+60123456789', 'instagram': 'ig_' + name}})
        assert saved.status_code == 200, saved.content
        if publish:
            assert self.call('/me/verification', 'POST').status_code == 200
            case.app.moderate('approve-user', self.id, 'test-operator')
            assert self.call('/me/profile/publish', 'POST').status_code == 200

    def call(self, path, method='GET', data=None, csrf=None):
        if method == 'GET':
            return self.client.get('/api/v1' + path)
        return self.client.generic(method, '/api/v1' + path, json.dumps(data or {}), content_type='application/json',
                                   HTTP_X_CSRFTOKEN=self.django_csrf, HTTP_X_CAMPUS_CSRF=self.csrf if csrf is None else csrf,
                                   HTTP_ORIGIN='http://testserver')

    def suggested(self):
        response = self.call('/matches/suggestions')
        self.case.assertEqual(response.status_code, 200, response.content)
        return response.json()['items']

    def matched(self):
        return [p['nickname'] for p in self.call('/matches').json()['items']]


class MatchingTest(StudentApiFixture, TestCase):
    def setUp(self):
        super().setUp()
        env = patch.dict(os.environ, POLICY)
        env.start()
        self.addCleanup(env.stop)

    def test_ranks_by_shared_interests_with_rare_ones_first_and_explains_why(self):
        me = Student(self, 'me', ['咖啡', 'Bird Watching', '桌游'], country='中国', country_visible=False, zodiac='天秤座')
        Student(self, 'coffee1', ['咖啡', '电影'])
        Student(self, 'coffee2', ['  咖啡 ', '阅读'])
        Student(self, 'coffee3', ['咖啡'])
        Student(self, 'birder', ['bird  watching', '绘画'], country='印度', country_visible=True, zodiac='白羊座')
        Student(self, 'both', ['咖啡', '桌游', '跑步'])
        Student(self, 'stranger', ['攀岩'])
        Student(self, 'hidden', ['咖啡', 'Bird Watching', '桌游'], publish=False)
        result = me.call('/matches/suggestions').json()
        self.assertEqual((result['method'], result['ai']), ('shared-interest-rules', False))
        items = result['items']
        names = [p['nickname'] for p in items]
        # Two shared interests beat one; one rare shared interest beats one common one; no shared interest is last.
        self.assertEqual(names[:2], ['both', 'birder'])
        self.assertEqual(set(names[2:5]), {'coffee1', 'coffee2', 'coffee3'})
        self.assertEqual(names[5:], ['stranger'])
        self.assertNotIn('hidden', names); self.assertNotIn('me', names)
        by_name = {p['nickname']: p for p in items}
        self.assertEqual(by_name['birder']['shared_interests'], ['bird watching'])  # their own wording, matched ignoring case and spacing
        self.assertEqual(by_name['birder']['rare_shared_interests'], ['bird watching'])
        self.assertEqual(by_name['coffee1']['rare_shared_interests'], [])
        self.assertEqual(by_name['stranger']['shared_interests'], [])
        self.assertEqual(names, [p['nickname'] for p in me.suggested()])  # stable order for the same viewer
        for person in items:  # public fields only, and no fake compatibility score
            for field in ('email', 'student_id', 'whatsapp', 'instagram', 'score', 'zodiac'):
                self.assertNotIn(field, person)
        self.assertEqual(by_name['birder']['country'], '印度')

    def test_like_is_private_until_mutual_and_can_be_withdrawn(self):
        a, b = Student(self, 'a', ['桌游']), Student(self, 'b', ['桌游'])
        self.assertEqual(a.call('/likes', 'POST', {'target_id': b.id}).json()['matched'], False)
        self.assertEqual(a.call('/likes', 'POST', {'target_id': b.id}).status_code, 200)  # repeat is harmless
        self.assertEqual(Like.objects.count(), 1)
        self.assertTrue(a.suggested()[0]['liked'])
        b_view = b.suggested()[0]
        self.assertEqual((b_view['nickname'], b_view['liked']), ('a', False))
        self.assertNotIn('liked_me', json.dumps(b_view))  # b cannot tell that a liked them
        self.assertEqual((a.matched(), b.matched()), ([], []))
        back = b.call('/likes', 'POST', {'target_id': a.id}).json()
        self.assertEqual((back['liked'], back['matched']), (True, True))
        self.assertEqual((a.matched(), b.matched()), (['b'], ['a']))
        match = a.call('/matches').json()['items'][0]
        self.assertEqual(match['shared_interests'], ['桌游'])
        for field in ('whatsapp', 'instagram', 'student_id', 'email'):
            self.assertNotIn(field, match)  # contacts are not shared by matching
        self.assertEqual((a.suggested(), b.suggested()), ([], []))  # matches leave the suggestion list
        with self.app.db.transaction() as db:
            audits = db.execute("SELECT actor,target FROM audit_logs WHERE action='match.created'").fetchall()
        self.assertEqual(audits, [{'actor': b.id, 'target': a.id}])
        self.assertEqual(a.call('/likes/' + b.id, 'DELETE').json()['liked'], False)
        self.assertEqual((a.matched(), b.matched()), ([], []))
        self.assertFalse(a.suggested()[0]['liked'])

    def test_follow_anyone_from_a_profile_privately_and_mutual_follow_opens_chat(self):
        """2026-12-11: follow replaced like and works from any profile, not only suggestions."""
        a, b = Student(self, 'a', ['桌游']), Student(self, 'b', ['绘画'])
        before = a.call('/profiles/' + b.id).json()
        self.assertEqual((before['following'], before['mutual']), (False, False))
        self.assertEqual(a.call('/likes', 'POST', {'target_id': b.id}).json()['matched'], False)
        self.assertEqual({k: a.call('/profiles/' + b.id).json()[k] for k in ('following', 'mutual')},
                         {'following': True, 'mutual': False})
        b_view = b.call('/profiles/' + a.id).json()  # b cannot tell that a follows them
        self.assertEqual((b_view['following'], b_view['mutual']), (False, False))
        self.assertEqual([(p['id'], p['following'], p['mutual']) for p in b.call('/profiles').json()['items']],
                         [(a.id, False, False)])
        self.assertEqual(b.call('/likes', 'POST', {'target_id': a.id}).json()['matched'], True)
        for viewer, other in ((a, b), (b, a)):
            state = viewer.call('/profiles/' + other.id).json()
            self.assertEqual((state['following'], state['mutual']), (True, True))
        self.assertEqual((a.matched(), b.matched()), (['b'], ['a']))
        self.assertEqual([c['peer']['id'] for c in a.call('/chats').json()['items']], [b.id])  # chat is open
        self.assertEqual(a.call('/likes/' + b.id, 'DELETE').status_code, 200)  # unfollow ends the chat
        self.assertEqual(a.call('/chats').json()['items'], [])
        self.assertEqual(b.call('/profiles/' + a.id).json()['mutual'], False)

    def test_likes_need_login_csrf_verification_and_a_published_visible_target(self):
        a, b = Student(self, 'a', ['桌游']), Student(self, 'b', ['桌游'])
        draft = Student(self, 'draft', ['桌游'], publish=False)
        anonymous = Client()
        self.assertEqual(anonymous.get('/api/v1/matches/suggestions').status_code, 401)
        self.assertEqual(anonymous.get('/api/v1/matches').status_code, 401)
        self.assertEqual(a.call('/likes', 'POST', {'target_id': b.id}, csrf='wrong').status_code, 403)
        for path in ('/matches/suggestions', '/matches'):
            self.assertEqual(draft.call(path).status_code, 403)  # not verified yet
        self.assertEqual(draft.call('/likes', 'POST', {'target_id': a.id}).status_code, 404)
        for bad in (a.id, draft.id, 'missing', None, 5):
            self.assertEqual(a.call('/likes', 'POST', {'target_id': bad}).status_code, 404)
        self.assertEqual(a.call('/me/profile/pause', 'POST').status_code, 200)
        self.assertEqual(a.call('/likes', 'POST', {'target_id': b.id}).status_code, 409)  # paused people cannot like
        self.assertEqual(Like.objects.count(), 0)
        for method, path in (('POST', '/matches'), ('PATCH', '/likes'), ('DELETE', '/likes/a/b'), ('DELETE', '/likes/' + 'x' * 90)):
            self.assertEqual(a.call(path, method).status_code, 404)

    def test_like_rate_limit(self):
        a, b = Student(self, 'a', ['桌游']), Student(self, 'b', ['桌游'])
        with patch('campus.matching.LIKES_PER_HOUR', 2):
            self.assertEqual([a.call('/likes', 'POST', {'target_id': b.id}).status_code for _ in range(3)], [200, 200, 429])

    def test_pause_block_and_deletion_remove_people_from_matches(self):
        a, b, c = Student(self, 'a', ['桌游']), Student(self, 'b', ['桌游']), Student(self, 'c', ['桌游'])
        for x, y in ((a, b), (b, a), (a, c), (c, a), (b, c), (c, b)):
            x.call('/likes', 'POST', {'target_id': y.id})
        self.assertEqual(sorted(a.matched()), ['b', 'c'])
        b.call('/me/profile/pause', 'POST')
        self.assertEqual(a.matched(), ['c'])  # hidden while paused, like kept
        self.assertEqual(b.call('/me/profile/publish', 'POST').status_code, 200)
        self.assertEqual(sorted(a.matched()), ['b', 'c'])
        self.assertEqual(a.call('/blocks', 'POST', {'target_id': b.id}).status_code, 200)
        self.assertEqual((a.matched(), b.matched()), (['c'], ['c']))
        self.assertFalse(Like.objects.filter(from_user__in=[a.id, b.id], to_user__in=[a.id, b.id]).exists())  # block erases the pair
        self.assertEqual(Like.objects.count(), 4)
        self.assertEqual(c.call('/me', 'DELETE').status_code, 200)
        self.assertEqual((a.matched(), Like.objects.count()), ([], 0))  # deletion erases every like at once
        Like.objects.create(from_user=a.id, to_user=c.id)  # e.g. restored from a backup
        self.app.cleanup()
        self.assertEqual(Like.objects.count(), 0)
