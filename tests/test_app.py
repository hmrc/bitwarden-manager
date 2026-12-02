import json
import logging
from unittest import mock
from unittest.mock import patch, Mock, MagicMock

from jsonschema import ValidationError
import pytest
from _pytest.logging import LogCaptureFixture
import responses

from app import handler
from bitwarden_manager.clients.aws_secretsmanager_client import AwsSecretsManagerClient
from bitwarden_manager.clients.bitwarden_vault_client import BitwardenVaultClient, BitwardenVaultClientError
from bitwarden_manager.handlers.offboard_inactive_users import OffboardInactiveUsers
from bitwarden_manager.offboard_user import OffboardUser
from bitwarden_manager.onboard_user import OnboardUser
from bitwarden_manager.export_vault import ExportVault
from bitwarden_manager.confirm_user import ConfirmUser
from bitwarden_manager.update_user_groups import UpdateUserGroups
from bitwarden_manager.get_user_details import GetUserDetails

from tests.bitwarden_manager.clients.test_bitwarden_public_api import MOCKED_LOGIN
from tests.bitwarden_manager.clients.test_bitwarden_public_api import MOCKED_GET_MEMBERS


@mock.patch("boto3.client")
def test_handler_errors_on_invalid_format_events(_: Mock, caplog: LogCaptureFixture) -> None:
    with patch.object(AwsSecretsManagerClient, "get_secret_value") as secrets_manager_mock:
        secrets_manager_mock.return_value = "23497858247589473589734805734853"
        with pytest.raises(ValidationError):
            handler(event=dict(not_what_we="are_expecting"), context={})


@mock.patch("boto3.client")
@mock.patch("bitwarden_manager.clients.bitwarden_vault_client.BitwardenVaultClient")
def test_handler_ignores_unknown_events(_: Mock, __: Mock, caplog: LogCaptureFixture) -> None:
    with patch.object(AwsSecretsManagerClient, "get_secret_value") as secrets_manager_mock:
        secrets_manager_mock.return_value = "23497858247589473589734805734853"
        with patch.object(BitwardenVaultClient, "logout"):
            with caplog.at_level(logging.INFO):
                handler(event=dict(event_name="some_other_event"), context={})

    assert "Ignoring unknown event 'some_other_event'" in caplog.text


@mock.patch("boto3.client")
def test_handler_ignores_unknown_request_path(_: Mock, caplog: LogCaptureFixture) -> None:
    with patch.object(AwsSecretsManagerClient, "get_secret_value") as secrets_manager_mock:
        secrets_manager_mock.return_value = "23497858247589473589734805734853"
        with caplog.at_level(logging.INFO):
            handler(event=dict(path="/bitwarden-manager/unknown"), context={})

    assert "Ignoring unknown request path '/bitwarden-manager/unknown'" in caplog.text


@mock.patch("boto3.client")
def test_bitwarden_client_logout_is_called(_: Mock) -> None:
    with patch.object(AwsSecretsManagerClient, "get_secret_value") as secrets_manager_mock:
        secrets_manager_mock.return_value = "23497858247589473589734805734853"
        with patch.object(BitwardenVaultClient, "logout") as bitwarden_logout:
            handler(event=dict(event_name="some_ot23her_event"), context={})

    bitwarden_logout.assert_called_once()


@mock.patch("boto3.client")
def test_bitwarden_client_logout_is_called_even_when_exception_thrown(_: Mock) -> None:
    with responses.RequestsMock(assert_all_requests_are_fired=True) as rsps:
        rsps.add(MOCKED_LOGIN)
        with patch.object(BitwardenVaultClient, "logout") as bitwarden_logout:
            with patch.object(AwsSecretsManagerClient, "get_secret_value") as secrets_manager_mock:
                secrets_manager_mock.return_value = "23497858247589473589734805734853"
                event = dict(event_name="new_user")
                with patch.object(
                    OnboardUser, "run", MagicMock(side_effect=BitwardenVaultClientError())
                ) as new_user_mock:
                    with pytest.raises(BitwardenVaultClientError):
                        handler(event=event, context={})

            new_user_mock.assert_called_once_with(event=event)
            bitwarden_logout.assert_called_once()


@mock.patch("boto3.client")
def test_handler_routes_new_user_events(_: Mock) -> None:
    with responses.RequestsMock(assert_all_requests_are_fired=True) as rsps:
        rsps.add(MOCKED_LOGIN)
        with patch.object(BitwardenVaultClient, "logout"):
            with patch.object(AwsSecretsManagerClient, "get_secret_value") as secrets_manager_mock:
                secrets_manager_mock.return_value = "23497858247589473589734805734853"
                event = dict(event_name="new_user")
                with patch.object(OnboardUser, "run") as new_user_mock:
                    handler(event=event, context={})

    new_user_mock.assert_called_once_with(event=event)


@mock.patch("boto3.client")
def test_handler_with_sqs_event(_: Mock) -> None:
    event = {
        "Records": [
            {
                "body": '{"event_name": "new_user"}',
                "eventSource": "aws:sqs",
            },
            {
                "body": '{"event_name": "remove_user"}',
                "eventSource": "aws:sqs",
            },
        ]
    }

    with responses.RequestsMock(assert_all_requests_are_fired=True) as rsps:
        rsps.add(MOCKED_LOGIN)
        with patch.object(BitwardenVaultClient, "logout"):
            with patch.object(AwsSecretsManagerClient, "get_secret_value") as secrets_manager_mock:
                secrets_manager_mock.return_value = "23497858247589473589734805734853"
                with patch.object(OnboardUser, "run") as new_user_mock:
                    with patch.object(OffboardUser, "run") as remove_user_mock:
                        handler(event=event, context={})

        new_user_mock.assert_called_once_with(event=dict(event_name="new_user"))
        remove_user_mock.assert_called_once_with(event=dict(event_name="remove_user"))


@mock.patch("boto3.client")
def test_handler_routes_export_vault_events(_: Mock) -> None:
    with patch.object(AwsSecretsManagerClient, "get_secret_value") as secrets_manager_mock:
        secrets_manager_mock.return_value = "23497858247589473589734805734853"
        event = dict(event_name="export_vault")
        with patch.object(BitwardenVaultClient, "logout") as bitwarden_logout:
            with patch.object(ExportVault, "run") as export_vault_mock:
                handler(event=event, context={})

    export_vault_mock.assert_called_once_with(event=event)
    bitwarden_logout.assert_called_once()


@mock.patch("boto3.client")
def test_handler_routes_confirm_user(_: Mock) -> None:
    event = dict(event_name="confirm_user")
    with patch.object(AwsSecretsManagerClient, "get_secret_value") as secrets_manager_mock:
        secrets_manager_mock.return_value = "23497858247589473589734805734853"
        with patch.object(BitwardenVaultClient, "logout") as bitwarden_logout:
            with patch.object(ConfirmUser, "run") as confirm_user_mock:
                handler(event=event, context={})

    confirm_user_mock.assert_called_once_with(event=event)
    bitwarden_logout.assert_called_once()


@mock.patch("boto3.client")
def test_handler_routes_user_get_method(_: Mock) -> None:
    event = dict(path="/bitwarden-manager/users", httpMethod="GET")
    with responses.RequestsMock(assert_all_requests_are_fired=True) as rsps:
        rsps.add(MOCKED_LOGIN)
        with patch.object(AwsSecretsManagerClient, "get_secret_value") as secrets_manager_mock:
            secrets_manager_mock.return_value = "23497858247589473589734805734853"
            with patch.object(GetUserDetails, "run") as get_user_mock:
                handler(event=event, context={})

        get_user_mock.assert_called_once_with(event=event)


@mock.patch("boto3.client")
def test_handler_routes_user_unknown_method(_: Mock, caplog: LogCaptureFixture) -> None:

    with patch.object(AwsSecretsManagerClient, "get_secret_value") as secrets_manager_mock:
        secrets_manager_mock.return_value = "23497858247589473589734805734853"
        with caplog.at_level(logging.INFO):
            handler(event=dict(path="/bitwarden-manager/users", httpMethod="PUT"), context={})

    assert "Ignoring unknown request method '/bitwarden-manager/users:PUT'" in caplog.text


@mock.patch("boto3.client")
def test_handler_routes_remove_user(_: Mock) -> None:
    event = dict(event_name="remove_user")
    with responses.RequestsMock(assert_all_requests_are_fired=True) as rsps:
        rsps.add(MOCKED_LOGIN)
        with patch.object(AwsSecretsManagerClient, "get_secret_value") as secrets_manager_mock:
            secrets_manager_mock.return_value = "23497858247589473589734805734853"
            with patch.object(BitwardenVaultClient, "logout") as bitwarden_logout:
                with patch.object(OffboardUser, "run") as remove_user_mock:
                    handler(event=event, context={})

        remove_user_mock.assert_called_once_with(event=event)
        bitwarden_logout.assert_called_once()


@mock.patch("boto3.client")
def test_handler_routes_update_user_groups(_: Mock) -> None:
    event = dict(event_name="update_user_groups")
    with responses.RequestsMock(assert_all_requests_are_fired=True) as rsps:
        rsps.add(MOCKED_LOGIN)
        with patch.object(AwsSecretsManagerClient, "get_secret_value") as secrets_manager_mock:
            secrets_manager_mock.return_value = "23497858247589473589734805734853"
            with patch.object(BitwardenVaultClient, "logout") as bitwarden_logout:
                with patch.object(UpdateUserGroups, "run") as update_user_groups_mock:
                    handler(event=event, context={})

        update_user_groups_mock.assert_called_once_with(event=event)
        bitwarden_logout.assert_called_once()


@mock.patch("boto3.client")
def test_handler_routes_reinvite_users(_: Mock, caplog: LogCaptureFixture) -> None:
    event = dict(event_name="reinvite_users")
    with responses.RequestsMock(assert_all_requests_are_fired=True) as rsps:
        rsps.add(MOCKED_LOGIN)
        with patch.object(AwsSecretsManagerClient, "get_secret_value") as secrets_manager_mock:
            secrets_manager_mock.return_value = "23497858247589473589734805734853"
            with patch.object(BitwardenVaultClient, "logout") as bitwarden_logout:
                handler(event=event, context={})

        bitwarden_logout.assert_called_once()

        warnings = [record for record in caplog.records if record.levelno == logging.WARNING]
        assert any(record.message == "event reinvite_users has been removed" for record in warnings)


@pytest.mark.parametrize("username, status_code", [("test.user01", 200), ("doesnot.exist", 404), ("", 400)])
@mock.patch("boto3.client")
def test_handler_returns_user_lookup_response(_: Mock, username: str, status_code: int) -> None:
    event = {
        "resource": "/bitwarden-manager/users",
        "path": "/bitwarden-manager/users",
        "httpMethod": "GET",
        "queryStringParameters": {"username": username},
    }
    with responses.RequestsMock(assert_all_requests_are_fired=True) as rsps:
        rsps.add(MOCKED_LOGIN)
        if status_code != 400:
            rsps.add(MOCKED_GET_MEMBERS)
        with patch.object(AwsSecretsManagerClient, "get_secret_value", return_value="test-secret"):
            response = handler(event=event, context={})

    assert response["statusCode"] == status_code
    if status_code == 200:
        assert json.loads(response["body"]) == {
            "email": "test.user01@example.com",
            "twoFactorEnabled": False,
            "status": "CONFIRMED",
            "type": "ADMIN",
            "collections": None,
            "externalId": "test.user01",
            "permissions": None,
        }
    elif status_code == 404:
        assert json.loads(response["body"]) == {"ERROR": "Username doesnot.exist not found"}
    else:
        assert json.loads(response["body"]) == {"ERROR": "A non-empty username query parameter is required"}


@mock.patch("boto3.client")
def test_handler_routes_offboard_inactive_users(_: Mock) -> None:
    event = dict(event_name="offboard_inactive_users", inactivity_duration="90")
    with responses.RequestsMock(assert_all_requests_are_fired=True) as rsps:
        rsps.add(MOCKED_LOGIN)
        with patch.object(AwsSecretsManagerClient, "get_secret_value") as secrets_manager_mock:
            secrets_manager_mock.return_value = "23497858247589473589734805734853"
            with patch.object(BitwardenVaultClient, "logout") as bitwarden_logout:
                with patch.object(OffboardInactiveUsers, "run") as offboard_inactive_users_mock:
                    handler(event=event, context={})

        offboard_inactive_users_mock.assert_called_once_with(event=event)
        bitwarden_logout.assert_called_once()
