"""Events and meetups through the real student API."""
import os
from unittest.mock import patch
from django.test import Client, TestCase
from .models import Event, EventMember, EventMessage
from .test_api import StudentApiFixture
from .test_matching import POLICY, Student

HOUR, DAY = 3600, 86400


class EventsTest(StudentApiFixture, TestCase):
    def setUp(self):
        super().setUp()
        env = patch.dict(os.environ, POLICY)
        env.start()
        self.addCleanup(env.stop)

    def new(self, host, **changes):
        data = {'title': '周五桌游局', 'kind': 'boardgame', 'place': '图书馆一楼讨论区', 'description': '新手友好',
                'starts_at': self.clock[0] + DAY, 'capacity': 3, **changes}
        return host.call('/events', 'POST', data)

    def listed(self, student):
        response = student.call('/events')
        self.assertEqual(response.status_code, 200, response.content)
        return response.json()['items']

    def test_host_creates_and_others_join_until_full(self):
        a, b, c, d = (Student(self, name, ['桌游']) for name in 'abcd')
        created = self.new(a, title='  周五桌游局 ').json()['event']
        self.assertEqual((created['title'], created['going'], created['joined'], created['mine'], created['full']), ('周五桌游局', 1, True, True, False))
        self.assertEqual(created['host'], {'id': a.id, 'nickname': 'a', 'photos': []})
        seen = self.listed(b)[0]
        self.assertEqual((seen['joined'], seen['mine'], seen['starts_at'], seen['capacity']), (False, False, self.clock[0] + DAY, 3))
        for _ in range(2):  # joining twice takes one seat
            self.assertEqual(b.call(f'/events/{seen["id"]}/join', 'POST', {'join': True}).json()['event']['going'], 2)
        self.assertTrue(c.call(f'/events/{seen["id"]}/join', 'POST', {'join': True}).json()['event']['full'])
        self.assertEqual(d.call(f'/events/{seen["id"]}/join', 'POST', {'join': True}).status_code, 409)  # full
        self.assertEqual(EventMember.objects.count(), 3)
        members = d.call(f'/events/{seen["id"]}').json()['event']['members']
        self.assertEqual([m['nickname'] for m in members], ['a', 'b', 'c'])
        for field in ('email', 'student_id', 'whatsapp', 'instagram'):
            self.assertNotIn(field, str(members))
        self.assertEqual(b.call(f'/events/{seen["id"]}/join', 'POST', {'join': False}).json()['event']['going'], 2)
        self.assertEqual(d.call(f'/events/{seen["id"]}/join', 'POST', {'join': True}).json()['event']['joined'], True)  # seat freed
        self.assertEqual(a.call(f'/events/{seen["id"]}/join', 'POST', {'join': False}).status_code, 409)  # host cannot leave
        self.assertEqual(b.call(f'/events/{seen["id"]}', 'DELETE').status_code, 404)  # only the host cancels
        self.assertEqual(a.call(f'/events/{seen["id"]}', 'DELETE').status_code, 200)
        self.assertEqual((self.listed(a), self.listed(b)), ([], []))
        self.assertEqual(d.call(f'/events/{seen["id"]}').status_code, 404)
        self.assertTrue(Event.objects.get(pk=seen['id']).cancelled)

    def test_events_are_listed_soonest_first_and_disappear_after_they_end(self):
        a, b = Student(self, 'a', ['桌游']), Student(self, 'b', ['桌游'])
        later = self.new(a, title='later', starts_at=self.clock[0] + 3 * DAY).json()['event']['id']
        soon = self.new(a, title='soon', starts_at=self.clock[0] + HOUR).json()['event']['id']
        self.assertEqual([e['title'] for e in self.listed(b)], ['soon', 'later'])
        self.clock[0] += 2 * HOUR  # 'soon' has started
        self.assertEqual([e['title'] for e in self.listed(b)], ['soon', 'later'])  # still shown shortly after starting
        self.assertEqual(b.call(f'/events/{soon}/join', 'POST', {'join': True}).status_code, 409)  # but cannot be joined
        self.clock[0] += 3 * HOUR
        self.assertEqual([e['title'] for e in self.listed(b)], ['later'])
        self.clock[0] += 100 * DAY
        self.app.cleanup()
        self.assertFalse(Event.objects.filter(pk__in=[soon, later]).exists())

    def test_reading_needs_verification_and_hosting_needs_a_published_profile_and_valid_details(self):
        a = Student(self, 'a', ['桌游'])
        draft = Student(self, 'draft', ['桌游'], publish=False)
        self.assertEqual(Client().get('/api/v1/events').status_code, 401)
        self.assertEqual(draft.call('/events').status_code, 403)
        self.assertEqual(a.call('/events', 'POST', {'title': 'x'}, csrf='wrong').status_code, 403)
        now = self.clock[0]
        for bad in ({'title': ''}, {'title': 'x' * 61}, {'place': ''}, {'place': 'x' * 101}, {'description': 'x' * 501}, {'description': 5},
                    {'kind': 'party'}, {'capacity': 1}, {'capacity': 51}, {'capacity': '4'}, {'capacity': True},
                    {'starts_at': now - 60}, {'starts_at': now}, {'starts_at': now + 91 * DAY}, {'starts_at': 'tomorrow'}, {'starts_at': 10 ** 20}):
            self.assertEqual(self.new(a, **bad).status_code, 400, bad)
        self.assertEqual(Event.objects.count(), 0)
        self.assertEqual(self.new(a, description=None).status_code, 200)  # description is optional
        event = Event.objects.get().id
        a.call('/me/profile/pause', 'POST')
        self.assertEqual(self.new(a).status_code, 409)
        a.call('/me/profile/publish', 'POST')
        for bad in ({'join': 'yes'}, {}):
            self.assertEqual(a.call(f'/events/{event}/join', 'POST', bad).status_code, 400)
        for method, path in (('PATCH', '/events'), ('GET', '/events/abc'), ('POST', f'/events/{event}/other'), ('GET', f'/events/{event}/messages/x'), ('DELETE', '/events/999999'), ('GET', '/events/' + '9' * 30)):
            self.assertEqual(a.call(path, method).status_code, 404, path)
        with patch('campus.events.EVENTS_PER_DAY', 1):
            self.assertEqual(self.new(a).status_code, 429)

    def test_group_chat_is_for_members_only(self):
        a, b, c = Student(self, 'a', ['桌游']), Student(self, 'b', ['桌游']), Student(self, 'c', ['桌游'])
        event = self.new(a).json()['event']['id']
        self.assertEqual(b.call(f'/events/{event}/messages').status_code, 403)
        self.assertEqual(b.call(f'/events/{event}/messages', 'POST', {'body': 'hi'}).status_code, 403)
        b.call(f'/events/{event}/join', 'POST', {'join': True})
        first = a.call(f'/events/{event}/messages', 'POST', {'body': ' 我带卡坦岛 '}).json()['message']
        self.assertEqual((first['body'], first['mine'], first['author']['nickname']), ('我带卡坦岛', True, 'a'))
        b.call(f'/events/{event}/messages', 'POST', {'body': '我带零食'})
        self.assertEqual([(m['body'], m['mine']) for m in b.call(f'/events/{event}/messages').json()['messages']], [('我带卡坦岛', False), ('我带零食', True)])
        self.assertEqual([m['body'] for m in a.call(f'/events/{event}/messages?after={first["id"]}').json()['messages']], ['我带零食'])
        self.assertEqual(a.call(f'/events/{event}/messages?after=x').status_code, 400)
        for bad in ('', 'x' * 301, None):
            self.assertEqual(a.call(f'/events/{event}/messages', 'POST', {'body': bad}).status_code, 400)
        self.assertEqual(c.call(f'/events/{event}/messages').status_code, 403)
        b.call(f'/events/{event}/join', 'POST', {'join': False})
        self.assertEqual(b.call(f'/events/{event}/messages').status_code, 403)  # leaving closes the chat
        with patch('campus.events.MESSAGES_PER_MINUTE', 2):  # a already sent one message this minute
            self.assertEqual([a.call(f'/events/{event}/messages', 'POST', {'body': 'x'}).status_code for _ in range(2)], [200, 429])

    def test_blocked_paused_and_deleted_people_are_handled(self):
        a, b, c = Student(self, 'a', ['桌游']), Student(self, 'b', ['桌游']), Student(self, 'c', ['桌游'])
        by_a = self.new(a, title='by a').json()['event']['id']
        by_b = self.new(b, title='by b').json()['event']['id']
        for who in (b, c):
            who.call(f'/events/{by_a}/join', 'POST', {'join': True})
            who.call(f'/events/{by_a}/messages', 'POST', {'body': 'from ' + who.id[:4]})
        c.call('/blocks', 'POST', {'target_id': b.id})
        self.assertEqual([e['title'] for e in self.listed(c)], ['by a'])  # b's event hidden from c
        view = c.call(f'/events/{by_a}').json()['event']
        self.assertEqual(([m['nickname'] for m in view['members']], view['going']), (['a', 'c'], 3))  # b keeps the seat but is not named
        self.assertEqual(len(c.call(f'/events/{by_a}/messages').json()['messages']), 1)
        a.call('/me/profile/pause', 'POST')
        self.assertEqual([e['title'] for e in self.listed(c)], [])  # a paused host hides the event
        a.call('/me/profile/publish', 'POST')
        self.assertEqual(c.call('/me', 'DELETE').status_code, 200)
        self.assertFalse(EventMember.objects.filter(user=c.id).exists() or EventMessage.objects.filter(author=c.id).exists())
        self.assertEqual(a.call('/me', 'DELETE').status_code, 200)
        self.assertEqual([e.title for e in Event.objects.all()], ['by b'])  # a's event, with its members and chat, is gone
        self.assertEqual((EventMember.objects.count(), EventMessage.objects.count()), (1, 0))
