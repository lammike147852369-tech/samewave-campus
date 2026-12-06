"""One-time, transactional SQLite import; source is opened read-only."""
import sqlite3
from pathlib import Path
from urllib.parse import quote
from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import connection, transaction

TABLES = ('users', 'profiles', 'private_profiles', 'email_codes', 'sessions',
          'rate_limits', 'verifications', 'media', 'blocks', 'reports',
          'audit_logs', 'deletion_jobs', 'schema_migrations')


class Command(BaseCommand):
    help = '将旧 Django 学生 SQLite 数据无覆盖地迁入当前 Django 数据库；源库只读'

    def add_arguments(self, parser):
        parser.add_argument('--source', type=Path)

    def handle(self, *args, **options):
        if connection.vendor != 'sqlite':
            raise CommandError('此命令只用于本机 SQLite 切换，PostgreSQL 迁移须独立验收。')
        source = (options['source'] or settings.CAMPUS_RUNTIME_DIR / 'campus.sqlite3').resolve()
        destination = Path(connection.settings_dict['NAME']).resolve()
        if source == destination or not source.is_file():
            raise CommandError('源数据库不存在或与目标相同，未更改数据。')
        db = sqlite3.connect('file:' + quote(str(source)) + '?mode=ro', uri=True)
        try:
            db.execute('BEGIN')
            if db.execute('PRAGMA foreign_key_check').fetchone():
                raise CommandError('源库存在外键异常，未更改数据。')
            copied = 0
            with transaction.atomic():
                pending = []
                for name in TABLES:
                    columns = [r[1] for r in db.execute('PRAGMA table_info("' + name + '")')]
                    if not columns:
                        raise CommandError('源库缺少预期学生业务表，未更改数据。')
                    names = ','.join(connection.ops.quote_name(c) for c in columns)
                    table = connection.ops.quote_name(name)
                    rows = db.execute('SELECT ' + names + ' FROM ' + table).fetchall()
                    with connection.cursor() as cursor:
                        target_columns = [c.name for c in connection.introspection.get_table_description(cursor, name)]
                        if columns != target_columns:
                            raise CommandError('学生业务表结构不一致，未更改数据。')
                        cursor.execute('SELECT ' + names + ' FROM ' + table)
                        existing = cursor.fetchall()
                    if existing:
                        if set(existing) != set(rows):
                            raise CommandError('目标已存在不同的学生数据，停止导入以防覆盖。')
                    elif rows:
                        pending.append((table, names, rows))
                for table, names, rows in pending:
                    placeholders = ','.join(['%s'] * len(rows[0]))
                    with connection.cursor() as cursor:
                        cursor.executemany('INSERT INTO ' + table + ' (' + names + ') VALUES (' + placeholders + ')', rows)
                    copied += len(rows)
                with connection.cursor() as cursor:
                    cursor.execute('PRAGMA foreign_key_check')
                    if cursor.fetchone():
                        raise CommandError('导入校验失败，已回滚。')
            self.stdout.write(f'学生数据导入及一致性核对完成；新增 {copied} 行，源库未修改，管理员表未修改。')
        except sqlite3.DatabaseError:
            raise CommandError('无法读取预期的 SQLite 学生库，未更改数据。') from None
        finally:
            db.rollback()
            db.close()
