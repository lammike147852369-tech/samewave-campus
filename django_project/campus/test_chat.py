"""Private chat between matched students through the real student API."""
import os
from unittest.mock import patch
from django.test import Client, TestCase
from .models import ChatRead, ContactShare, Message
from .test_api import StudentApiFixture
from .test_matching import POLICY, Student


class ChatTest(StudentApiFixture, TestCase):
    def setUp(self):
        super().setUp()
        env = patch.dict(os.environ, POLICY)
        env.start()
        self.addCleanup(env.stop)

    def pair(self, *names):
        people = [Student(self, name, ['桌游']) for name in names]
        for x in people:
            for y in people:
                if x is not y:
                    x.call('/likes', 'POST', {'target_id': y.id})
        return people

    def say(self, sender, receiver, text):
        response = sender.call(f'/chats/{receiver.id}/messages', 'POST', {'body': text})
        self.assertEqual(response.status_code, 200, response.content)
        return response.json()['message']

    def test_matched_students_exchange_messages_with_unread_counts_and_encryption(self):
        a, b = self.pair('a', 'b')
        self.assertEqual(a.call('/chats').json()['items'][0], {'peer': {'id': b.id, 'nickname': 'b', 'photos': []}, 'last_message': None, 'unread': 0})
        first = self.say(a, b, '  你好，周五一起桌游吗？ ')
        self.assertEqual((first['mine'], first['body']), (True, '你好，周五一起桌游吗？'))
        self.say(a, b, '<b>second</b>')
        inbox = b.call('/chats').json()['items'][0]
        self.assertEqual((inbox['unread'], inbox['last_message']['body'], inbox['last_message']['mine']), (2, '<b>second</b>', False))
        self.assertEqual(a.call('/chats').json()['items'][0]['unread'], 0)  # own messages are never unread
        opened = b.call('/chats/' + a.id).json()
        self.assertEqual([(m['mine'], m['body']) for m in opened['messages']], [(False, '你好，周五一起桌游吗？'), (False, '<b>second</b>')])
        self.assertEqual(opened['peer'], {'id': a.id, 'nickname': 'a', 'photos': []})
        self.assertEqual(b.call('/chats').json()['items'][0]['unread'], 0)  # opening marks as read
        reply = self.say(b, a, '好呀')
        self.assertEqual([m['body'] for m in a.call(f'/chats/{b.id}?after={first["id"]}').json()['messages']], ['<b>second</b>', '好呀'])
        self.assertEqual(a.call(f'/chats/{b.id}?after={reply["id"]}').json()['messages'], [])
        self.assertEqual(a.call(f'/chats/{b.id}?after=abc').status_code, 400)
        stored = list(Message.objects.values_list('body', flat=True))
        self.assertEqual(len(stored), 3)
        for text in stored:  # ciphertext only in the database
            self.assertNotIn('桌游', text); self.assertNotIn('second', text); self.assertNotIn('好呀', text)

    def test_only_mutual_visible_matches_can_chat(self):
        a, b = self.pair('a', 'b')
        c = Student(self, 'c', ['桌游'])
        draft = Student(self, 'draft', ['桌游'], publish=False)
        c.call('/likes', 'POST', {'target_id': a.id})  # one-way like is not a match
        for actor, peer in ((c, a), (a, c), (c, b), (a, a)):
            self.assertEqual(actor.call(f'/chats/{peer.id}/messages', 'POST', {'body': 'hi'}).status_code, 404)
            self.assertEqual(actor.call('/chats/' + peer.id).status_code, 404)
        self.assertEqual(c.call('/chats').json()['items'], [])
        self.assertEqual(Client().get('/api/v1/chats').status_code, 401)
        self.assertEqual(Client().get('/api/v1/chats/' + a.id).status_code, 401)
        self.assertEqual(draft.call('/chats').status_code, 403)
        self.assertEqual(a.call(f'/chats/{b.id}/messages', 'POST', {'body': 'hi'}, csrf='wrong').status_code, 403)
        for bad in ('', '   ', 'x' * 1001, None, 5, ['hi']):
            self.assertEqual(a.call(f'/chats/{b.id}/messages', 'POST', {'body': bad}).status_code, 400)
        for method, path in (('POST', '/chats'), ('POST', f'/chats/{b.id}'), ('DELETE', f'/chats/{b.id}'), ('GET', f'/chats/{b.id}/messages/extra'), ('POST', f'/chats/{b.id}/other'), ('GET', '/chats/' + 'x' * 70)):
            self.assertEqual(a.call(path, method).status_code, 404, path)
        self.assertEqual(Message.objects.count(), 0)

    def test_message_rate_limit(self):
        a, b = self.pair('a', 'b')
        with patch('campus.chat.MESSAGES_PER_MINUTE', 2):
            codes = [a.call(f'/chats/{b.id}/messages', 'POST', {'body': 'hi'}).status_code for _ in range(3)]
        self.assertEqual(codes, [200, 200, 429])
        self.assertEqual(Message.objects.count(), 2)

    def test_contacts_are_shown_only_after_the_owner_chooses_to_share_each_one(self):
        a, b = self.pair('a', 'b')
        view = b.call('/chats/' + a.id).json()
        self.assertEqual((view['peer_contacts'], view['my_shared']), ({}, []))
        for _ in range(2):  # repeating the choice is harmless
            self.assertEqual(a.call(f'/chats/{b.id}/contact', 'POST', {'channel': 'instagram', 'share': True}).json()['my_shared'], ['instagram'])
        self.assertEqual(ContactShare.objects.count(), 1)
        self.assertEqual(b.call('/chats/' + a.id).json()['peer_contacts'], {'instagram': 'ig_a'})  # WhatsApp stays private
        self.assertEqual(a.call('/chats/' + b.id).json()['peer_contacts'], {})  # sharing is one-directional
        self.assertEqual(a.call('/chats/' + b.id).json()['my_shared'], ['instagram'])
        for bad in ({'channel': 'student_id', 'share': True}, {'channel': 'email', 'share': True}, {'channel': 'whatsapp'}, {'channel': 'whatsapp', 'share': 'yes'}):
            self.assertEqual(a.call(f'/chats/{b.id}/contact', 'POST', bad).status_code, 400)
        a.call(f'/chats/{b.id}/contact', 'POST', {'channel': 'whatsapp', 'share': True})
        self.assertEqual(b.call('/chats/' + a.id).json()['peer_contacts'], {'whatsapp': '+60123456789', 'instagram': 'ig_a'})
        a.call(f'/chats/{b.id}/contact', 'POST', {'channel': 'whatsapp', 'share': False})
        self.assertEqual(b.call('/chats/' + a.id).json()['peer_contacts'], {'instagram': 'ig_a'})
        with self.app.db.transaction() as db:
            audits = db.execute("SELECT action,target FROM audit_logs WHERE actor=? AND action LIKE 'contact.shared.%' ORDER BY action", (a.id,)).fetchall()
        self.assertEqual(audits, [{'action': 'contact.shared.instagram', 'target': b.id}, {'action': 'contact.shared.whatsapp', 'target': b.id}])
        chat_list = b.call('/chats').content.decode()
        self.assertNotIn('ig_a', chat_list); self.assertNotIn('+60123456789', chat_list)

    def test_ending_a_match_closes_the_chat_and_withdraws_shared_contacts(self):
        a, b, c = self.pair('a', 'b', 'c')
        for x, y in ((a, b), (b, a), (a, c)):
            self.say(x, y, 'hello'); x.call(f'/chats/{y.id}/contact', 'POST', {'channel': 'instagram', 'share': True})
        b.call('/chats/' + a.id)
        self.assertEqual(a.call('/likes/' + b.id, 'DELETE').status_code, 200)  # a withdraws the like
        self.assertEqual((a.call('/chats/' + b.id).status_code, b.call('/chats/' + a.id).status_code), (404, 404))
        self.assertFalse(ContactShare.objects.filter(from_user__in=[a.id, b.id], to_user__in=[a.id, b.id]).exists())
        self.assertFalse(ChatRead.objects.filter(user__in=[a.id, b.id], peer__in=[a.id, b.id]).exists())
        a.call('/likes', 'POST', {'target_id': b.id})  # matching again reopens the history without re-sharing contacts
        again = b.call('/chats/' + a.id).json()
        self.assertEqual((len(again['messages']), again['peer_contacts']), (2, {}))
        c.call('/me/profile/pause', 'POST')
        self.assertEqual(a.call('/chats/' + c.id).status_code, 404)  # hidden while paused
        self.assertEqual([i['peer']['nickname'] for i in a.call('/chats').json()['items']], ['b'])
        c.call('/me/profile/publish', 'POST')
        self.assertEqual(a.call('/chats/' + c.id).status_code, 200)
        self.assertEqual(a.call('/blocks', 'POST', {'target_id': c.id}).status_code, 200)
        self.assertEqual((a.call('/chats/' + c.id).status_code, c.call('/chats/' + a.id).status_code), (404, 404))
        self.assertFalse(ContactShare.objects.filter(to_user=c.id).exists())

    def test_account_deletion_erases_every_conversation_of_that_account(self):
        a, b, c = self.pair('a', 'b', 'c')
        self.say(a, b, 'one'); self.say(b, a, 'two'); self.say(b, c, 'three')
        a.call(f'/chats/{b.id}/contact', 'POST', {'channel': 'whatsapp', 'share': True}); b.call('/chats/' + a.id)
        self.assertEqual(a.call('/me', 'DELETE').status_code, 200)
        self.assertEqual([m.sender for m in Message.objects.all()], [b.id])  # only the b–c conversation remains
        self.assertFalse(ContactShare.objects.exists()); self.assertFalse(ChatRead.objects.filter(peer=a.id).exists())
        self.assertEqual([i['peer']['nickname'] for i in b.call('/chats').json()['items']], ['c'])
        Message.objects.create(user_a=min(a.id, b.id), user_b=max(a.id, b.id), sender=a.id, body='restored-from-backup')
        self.app.cleanup()
        self.assertEqual(Message.objects.count(), 1)
