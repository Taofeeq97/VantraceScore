import pytest
from django.contrib.auth import get_user_model
from django.core.management import call_command

pytestmark = pytest.mark.django_db


def test_ensure_superuser_creates_once_and_does_not_reset_the_password(monkeypatch):
    monkeypatch.setenv("DJANGO_SUPERUSER_USERNAME", "admin")
    monkeypatch.setenv("DJANGO_SUPERUSER_EMAIL", "admin@localhost")
    monkeypatch.setenv("DJANGO_SUPERUSER_PASSWORD", "admin")
    call_command("ensure_superuser")
    user = get_user_model().objects.get(username="admin")
    assert user.is_superuser
    assert user.check_password("admin")

    user.set_password("changed")
    user.save(update_fields=["password"])
    call_command("ensure_superuser")
    user.refresh_from_db()
    assert user.check_password("changed")


def test_ensure_superuser_skips_when_unset(monkeypatch):
    monkeypatch.delenv("DJANGO_SUPERUSER_USERNAME", raising=False)
    monkeypatch.delenv("DJANGO_SUPERUSER_PASSWORD", raising=False)
    call_command("ensure_superuser")
    assert get_user_model().objects.count() == 0
