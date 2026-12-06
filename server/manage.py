"""Local operator CLI. Access is controlled by OS permissions, never a public admin API."""
import argparse
import json
import os
from core import Campus, ROOT


def main():
    parser = argparse.ArgumentParser(description='同频 Campus 管理工具；仅限获授权运维人员')
    parser.add_argument('action', choices=['mailbox', 'queue', 'review-user', 'review-report', 'cleanup', 'approve-user', 'reject-user', 'ban-user', 'approve-photo', 'reject-photo', 'resolve-report'])
    parser.add_argument('target', nargs='?', default='')
    parser.add_argument('--reviewer', default='')
    args = parser.parse_args()
    os.umask(0o077)
    app = Campus(ROOT / '.runtime')
    if args.action == 'mailbox':
        if not app.dev or os.environ.get('MAIL_MODE') != 'development':
            parser.error('测试收件箱仅在 development 邮件模式可用')
        path = app.runtime / 'dev-mailbox.json'
        print(path.read_text() if path.exists() else '{}')
    elif args.action == 'cleanup':
        app.cleanup()
        print('清理任务已完成。')
    elif args.action in ('review-user', 'review-report'):
        if not args.reviewer:
            parser.error('必须填写 --reviewer')
        with app.db.transaction() as db:
            if args.action == 'review-user':
                row = db.execute('SELECT u.email,p.encrypted FROM users u JOIN private_profiles p ON p.user_id=u.id WHERE u.id=?', (args.target,)).fetchone()
                if not row:
                    parser.error('账号不存在')
                result = {'email': row['email'], 'student_id': app.unseal(row['encrypted']).get('student_id'), 'notice': '字段由用户提供，不代表已核实'}
            else:
                row = db.execute('SELECT category,details,status FROM reports WHERE id=?', (args.target,)).fetchone()
                if not row:
                    parser.error('举报不存在')
                result = {**dict(row), 'details': app.unseal(row['details'])}
            app.audit(db, args.reviewer, args.action, args.target)
        print(json.dumps(result, ensure_ascii=False, indent=2))
    elif args.action == 'queue':
        if not args.reviewer:
            parser.error('必须填写 --reviewer')
        with app.db.transaction() as db:
            result = {}
            for name, sql in {
                'verifications': "SELECT user_id,status FROM verifications WHERE status='pending'",
                'media': "SELECT id,owner_id,kind,status FROM media WHERE status='processing'",
                'reports': "SELECT id,target,category,status FROM reports WHERE status='pending'",
            }.items():
                result[name] = [dict(row) for row in db.execute(sql).fetchall()]
            app.audit(db, args.reviewer, 'queues.viewed', 'queues')
        print(json.dumps(result, ensure_ascii=False, indent=2))
    else:
        app.moderate(args.action, args.target, args.reviewer)
        print('操作完成，已写入审计记录。')


if __name__ == '__main__':
    main()
