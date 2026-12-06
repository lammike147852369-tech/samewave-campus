"""Encrypted private columns; encryption keys remain in the student runtime."""
from cryptography.fernet import InvalidToken
from django.core.exceptions import ImproperlyConfigured
from django.db import models
from .services import get_service


class EncryptedTextField(models.TextField):
    """Plaintext in authorized Python code, versioned Fernet ciphertext in SQL.

    Randomized ciphertext must not be used for filtering or uniqueness. Student
    ID uniqueness uses a separate keyed digest. Never serialize these fields to
    public APIs or fixtures containing personal data.
    """

    prefix = 'fernet:v1:'

    def get_prep_value(self, value):
        value = super().get_prep_value(value)
        if value in (None, ''):
            return value
        return self.prefix + get_service().cipher.encrypt(value.encode('utf-8')).decode('ascii')

    def from_db_value(self, value, expression, connection):
        if value in (None, ''):
            return value
        if not value.startswith(self.prefix):
            raise ImproperlyConfigured('用户信息私密字段格式无效，禁止按明文读取。')
        try:
            return get_service().cipher.decrypt(value[len(self.prefix):].encode('ascii')).decode('utf-8')
        except (InvalidToken, ValueError, UnicodeError):
            raise ImproperlyConfigured('无法解密用户信息，请检查对应密钥。') from None
