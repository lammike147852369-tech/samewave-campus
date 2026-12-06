"""Factory for native profiles and compatible student state on one database."""
import sys
from functools import lru_cache
from django.conf import settings
from django.core.exceptions import ImproperlyConfigured

sys.path.insert(0, str(settings.PROJECT_DIR))
from server.core import Campus, Error, MAX_BYTES, uid  # noqa: E402


@lru_cache(maxsize=1)
def get_service():
    if settings.CAMPUS_DATABASE_URL:
        raise ImproperlyConfigured('Student data now uses DJANGO_DATABASE_URL; remove CAMPUS_DATABASE_URL after migration')
    from .student_service import DjangoCampus
    from .storage import DjangoDomainDatabase
    return DjangoCampus(settings.CAMPUS_RUNTIME_DIR, db_adapter=DjangoDomainDatabase(),
                        development=settings.DEBUG, mail_mode=settings.CAMPUS_MAIL_MODE)
