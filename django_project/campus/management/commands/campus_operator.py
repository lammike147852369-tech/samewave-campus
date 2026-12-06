"""OS-authorized operations on the Django student service; never a web mailbox."""
from django.core.management.base import BaseCommand, CommandError
from campus.services import get_service, Error


class Command(BaseCommand):
    help = '本机学生业务运维；邮箱测试收件箱、审核队列、审核与清理'

    def add_arguments(self, parser):
        parser.add_argument('action', choices=['mailbox', 'queue', 'approve-user', 'reject-user', 'ban-user', 'approve-photo', 'reject-photo', 'resolve-report', 'cleanup'])
        parser.add_argument('target', nargs='?', default='')
        parser.add_argument('--reviewer', default='')

    def handle(self, *args, **options):
        app = get_service()
        action = options['action']
        try:
            if action == 'mailbox':
                if not app.dev or app.mail_mode != 'development':
                    raise CommandError('仅开发邮件模式可以读取测试收件箱')
                inbox = app.runtime / 'dev-mailbox.json'
                self.stdout.write(inbox.read_text() if inbox.exists() else '{}')
            elif action == 'cleanup':
                app.cleanup()
                self.stdout.write('清理完成')
            elif action == 'queue':
                if not options['reviewer'].strip():
                    raise CommandError('必须填写 --reviewer')
                import json
                with app.db.transaction() as db:
                    result = {name: [dict(r) for r in db.execute(sql).fetchall()] for name, sql in {
                        'verifications': "SELECT user_id,status FROM verifications WHERE status='pending'",
                        'media': "SELECT id,owner_id,kind,status FROM media WHERE status='processing'",
                        'reports': "SELECT id,target,category,status FROM reports WHERE status='pending'",
                    }.items()}
                    app.audit(db, options['reviewer'], 'queues.viewed', 'queues')
                self.stdout.write(json.dumps(result, ensure_ascii=False))
            else:
                app.moderate(action, options['target'], options['reviewer'])
                self.stdout.write('操作完成，已写入审计记录')
        except Error as exc:
            raise CommandError(exc.message) from None
