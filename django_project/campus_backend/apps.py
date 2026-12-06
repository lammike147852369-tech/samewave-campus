from django.apps import AppConfig


class CampusSimpleUIConfig(AppConfig):
    """Load SimpleUI templates without its global middleware removal hook."""

    name = 'simpleui'
