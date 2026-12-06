import uuid
from django.core.exceptions import ValidationError


def validate_interests(value):
    if not isinstance(value, list) or len(value) > 20:
        raise ValidationError('兴趣必须为列表，最多 20 项。')
    if any(not isinstance(item, str) or not 1 <= len(item.strip()) <= 30 for item in value):
        raise ValidationError('每个兴趣必须为 1 至 30 字。')


def validate_photo_ids(value):
    if not isinstance(value, list) or len(value) > 6:
        raise ValidationError('生活照片引用必须为列表，最多 6 项。')
    try:
        ids = [uuid.UUID(item) for item in value if isinstance(item, str)]
        if len(ids) != len(value) or len(set(ids)) != len(ids):
            raise ValueError
    except (ValueError, TypeError, AttributeError):
        raise ValidationError('照片引用必须为不重复的 UUID。') from None
