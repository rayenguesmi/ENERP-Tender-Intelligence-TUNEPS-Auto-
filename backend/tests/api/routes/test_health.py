import json
import logging
from unittest.mock import patch

from fastapi.testclient import TestClient

from app.core.config import settings
from app.core.logging import StructuredFormatter, sanitize_text


def test_health_check(client: TestClient) -> None:
    response = client.get(f"{settings.API_V1_STR}/utils/health-check/")
    assert response.status_code == 200
    assert response.json() is True


def test_health_check_detailed(client: TestClient) -> None:
    response = client.get(f"{settings.API_V1_STR}/utils/health-check/detailed/")
    assert response.status_code == 200
    payload = response.json()
    assert payload["status"] == "ok"
    assert payload["database"] == "ok"
    assert payload["project_name"] == settings.PROJECT_NAME
    assert payload["version"] == settings.APP_VERSION
    assert "timestamp" in payload


def test_structured_logging_redacts_secrets() -> None:
    raw = "Authorization: Bearer super-secret-jwt-token password=mysecretpass postgresql://postgres:dbpass@db:5432/app"
    sanitized = sanitize_text(raw)
    assert "super-secret-jwt-token" not in sanitized
    assert "mysecretpass" not in sanitized
    assert "dbpass" not in sanitized

    record = logging.LogRecord(
        name="app.test",
        level=logging.INFO,
        pathname=__file__,
        lineno=1,
        msg="Auth header Bearer abc.def.ghi",
        args=(),
        exc_info=None,
    )
    record.extra_fields = {
        "password": "plain-password",
        "telegram_bot_token": "123456:ABC-DEF",
        "safe_key": "enerp",
    }
    formatted = json.loads(StructuredFormatter().format(record))
    assert "abc.def.ghi" not in formatted["message"]
    assert formatted["password"] == "***REDACTED***"
    assert formatted["telegram_bot_token"] == "***REDACTED***"
    assert formatted["safe_key"] == "enerp"


def test_test_email_blocked_outside_development(
    client: TestClient, superuser_token_headers: dict[str, str]
) -> None:
    with patch.object(settings, "FASTAPI_ENV", None):
        r = client.post(
            f"{settings.API_V1_STR}/utils/test-email/",
            params={"email_to": "test@enerp.tn"},
            headers=superuser_token_headers,
        )
    assert r.status_code == 403


def test_test_email_allowed_in_development(
    client: TestClient, superuser_token_headers: dict[str, str]
) -> None:
    with (
        patch.object(settings, "FASTAPI_ENV", "development"),
        patch("app.api.routes.utils.send_email") as mock_send,
    ):
        r = client.post(
            f"{settings.API_V1_STR}/utils/test-email/",
            params={"email_to": "test@enerp.tn"},
            headers=superuser_token_headers,
        )
    assert r.status_code == 201
    assert r.json() == {"message": "Test email sent"}
    mock_send.assert_called_once()
