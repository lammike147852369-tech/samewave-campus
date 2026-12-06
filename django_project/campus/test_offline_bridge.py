"""From online to real life: events linked to interests, matches and chat invitations."""
import os
from unittest.mock import patch
from django.test import TestCase
from .models import Event, Message
from .test_api import StudentApiFixture
from .test_matching import POLICY, Student

DAY = 86400


class OfflineBridgeTest(StudentApiFixture, TestCase):
    def setUp(self):
        super().setUp()
        env = patch.dict(os.environ, POLICY)
        env.start()
        self.addCleanup(env.stop)

    def host(self, student, **changes):
        data = {'title': '周六观鸟', 'kind': 'meetup', 'place': '校园湖边', 'starts_at': self.clock[0] + DAY, 'capacity': 5, **changes}
        response = student.call('/events', 'POST', data)
        self.assertEqual(response.status_code, 200, response.content)
        return response.json()['event']

    def match(self, x, y):
        x.call('/likes', 'POST', {'target_id': y.id}); y.call('/likes', 'POST', {'target_id': x.id})

    def event_for(self, student, event_id):
        return next(e for e in student.call('/events').json()['items'] if e['id'] == event_id)

    def test_events_show_shared_interest_tags(self):
        a = Student(self, 'a', ['观鸟', 'Board Games'])
        b = Student(self, 'b', ['board  games', '咖啡'])
        event = self.host(a, tags=[' 观鸟 ', 'Board Games'])
        self.assertEqual((event['tags'], event['shared_tags']), (['观鸟', 'Board Games'], ['观鸟', 'Board Games']))
        self.assertEqual(self.event_for(b, event['id'])['shared_tags'], ['Board Games'])  # matched ignoring case and spacing
        for bad in ('x', ['a', 'b', 'c', 'd'], ['x' * 31], [5], ['']):
            self.assertEqual(a.call('/events', 'POST', {'title': 't', 'kind': 'meal', 'place': 'p', 'starts_at': self.clock[0] + DAY, 'capacity': 3, 'tags': bad}).status_code, 400, bad)
        self.assertEqual(self.host(a, title='no tags')['tags'], [])

    def test_events_tell_you_when_someone_you_matched_with_is_going_and_nobody_else(self):
        a, b, c, d = (Student(self, name, ['观鸟']) for name in 'abcd')
        self.match(a, b)
        c.call('/likes', 'POST', {'target_id': a.id})  # one-way like must not be revealed
        event = self.host(d)['id']
        for who in (b, c):
            who.call(f'/events/{event}/join', 'POST', {'join': True})
        self.assertEqual(self.event_for(a, event)['matches_going'], [{'id': b.id, 'nickname': 'b', 'photos': []}])
        self.assertEqual(self.event_for(b, event)['matches_going'], [])  # a is not going
        self.assertEqual(self.event_for(c, event)['matches_going'], [])
        self.assertEqual(a.call(f'/events/{event}').json()['event']['matches_going'][0]['nickname'], 'b')
        a.call('/blocks', 'POST', {'target_id': b.id})
        self.assertEqual(self.event_for(a, event)['matches_going'], [])

    def test_a_match_can_be_invited_to_an_event_from_the_chat(self):
        a, b, c = Student(self, 'a', ['观鸟']), Student(self, 'b', ['观鸟']), Student(self, 'c', ['观鸟'])
        self.match(a, b)
        event = self.host(c)
        sent = a.call(f'/chats/{b.id}/messages', 'POST', {'event_id': event['id']})
        self.assertEqual(sent.status_code, 200, sent.content)
        message = sent.json()['message']
        self.assertEqual((message['invite'], message['body'], message['mine']), (True, '', True))
        self.assertEqual(message['event'], {'id': event['id'], 'title': '周六观鸟', 'kind': 'meetup', 'place': '校园湖边', 'starts_at': self.clock[0] + DAY})
        received = b.call('/chats/' + a.id).json()['messages'][0]
        self.assertEqual((received['mine'], received['event']['title']), (False, '周六观鸟'))
        self.assertTrue(b.call('/chats').json()['items'][0]['last_message']['invite'])
        plain = a.call(f'/chats/{b.id}/messages', 'POST', {'body': '一起去吗？'}).json()['message']
        self.assertNotIn('invite', plain)
        self.assertEqual(Message.objects.filter(event_id=event['id']).count(), 1)
        for bad in ('abc', None, 999999, -1):
            self.assertEqual(a.call(f'/chats/{b.id}/messages', 'POST', {'event_id': bad}).status_code, 404, bad)
        c.call(f'/events/{event["id"]}', 'DELETE')  # host cancels
        self.assertEqual(b.call('/chats/' + a.id).json()['messages'][0], {**received, 'event': None})
        self.assertEqual(a.call(f'/chats/{b.id}/messages', 'POST', {'event_id': event['id']}).status_code, 404)

    def test_an_invitation_needs_an_event_both_people_can_see(self):
        a, b, c = Student(self, 'a', ['观鸟']), Student(self, 'b', ['观鸟']), Student(self, 'c', ['观鸟'])
        self.match(a, b)
        event = self.host(c)['id']
        b.call('/blocks', 'POST', {'target_id': c.id})  # b cannot see c's event
        self.assertEqual(a.call(f'/chats/{b.id}/messages', 'POST', {'event_id': event}).status_code, 404)
        self.assertEqual(a.call(f'/chats/{c.id}/messages', 'POST', {'event_id': event}).status_code, 404)  # not a match
        self.clock[0] += 2 * DAY  # event is over
        over = self.host(a, title='new')['id']
        Event.objects.filter(pk=over).update(starts_at=Event.objects.get(pk=event).starts_at)
        self.assertEqual(a.call(f'/chats/{b.id}/messages', 'POST', {'event_id': over}).status_code, 404)
        self.assertEqual(Message.objects.count(), 0)
