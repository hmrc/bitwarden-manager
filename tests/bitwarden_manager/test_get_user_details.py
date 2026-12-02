import json
import logging
import os
from typing import Any, Dict
from unittest.mock import Mock

import pytest
import responses
from requests import Timeout

from bitwarden_manager.clients.bitwarden_public_api import BitwardenPublicApi
from bitwarden_manager.get_user_details import GetUserDetails
from tests.bitwarden_manager.clients.test_bitwarden_public_api import MOCKED_LOGIN


@pytest.fixture
def member() -> Dict[str, Any]:
    with open(os.path.join(os.path.dirname(os.path.realpath(__file__)), "resources", "get_members.json")) as members:
        return dict(json.load(members)["data"][0])


@pytest.mark.parametrize(
    "status, expected_status", [(0, "INVITED"), (1, "ACCEPTED"), (2, "CONFIRMED"), (-1, "REVOKED")]
)
def test_returns_member_status(status: int, expected_status: str, member: Dict[str, Any]) -> None:
    member["status"] = status
    with responses.RequestsMock(assert_all_requests_are_fired=True) as rsps:
        rsps.add(MOCKED_LOGIN)
        rsps.get("https://api.bitwarden.eu/public/members", json={"data": [member]})
        client = BitwardenPublicApi(logger=logging.getLogger(), client_id="foo", client_secret="bar")

        response = GetUserDetails(client).run(
            event={"path": "/bitwarden-manager/users", "queryStringParameters": {"username": "test.user01"}}
        )

    assert response == {
        "statusCode": 200,
        "headers": {},
        "body": json.dumps(
            {
                "email": "test.user01@example.com",
                "twoFactorEnabled": False,
                "status": expected_status,
                "type": "ADMIN",
                "collections": None,
                "externalId": "test.user01",
                "permissions": None,
            }
        ),
    }


def test_returns_404_for_unknown_username(member: Dict[str, Any]) -> None:
    with responses.RequestsMock(assert_all_requests_are_fired=True) as rsps:
        rsps.add(MOCKED_LOGIN)
        rsps.get("https://api.bitwarden.eu/public/members", json={"data": [member]})
        client = BitwardenPublicApi(logger=logging.getLogger(), client_id="foo", client_secret="bar")

        response = GetUserDetails(client).run(
            event={"path": "/bitwarden-manager/users", "queryStringParameters": {"username": "doesnot.exist"}}
        )

    assert response == {
        "statusCode": 404,
        "headers": {},
        "body": json.dumps({"ERROR": "Username doesnot.exist not found"}),
    }


@pytest.mark.parametrize(
    "query", [None, {}, {"username": None}, {"username": 123}, {"username": ""}, {"username": " \t\n"}]
)
def test_returns_400_for_invalid_username(query: Any) -> None:
    client = Mock(spec=BitwardenPublicApi)

    response = GetUserDetails(client).run(event={"path": "/bitwarden-manager/users", "queryStringParameters": query})

    assert response == {
        "statusCode": 400,
        "headers": {},
        "body": json.dumps({"ERROR": "A non-empty username query parameter is required"}),
    }
    client.get_user_by_username.assert_not_called()


def test_returns_400_when_query_parameters_are_missing() -> None:
    client = Mock(spec=BitwardenPublicApi)

    response = GetUserDetails(client).run(event={"path": "/bitwarden-manager/users"})

    assert response["statusCode"] == 400
    client.get_user_by_username.assert_not_called()


@pytest.mark.parametrize("status", [401, 403, 429, 500])
def test_upstream_http_failure_is_not_reported_as_missing_user(status: int) -> None:
    with responses.RequestsMock(assert_all_requests_are_fired=True) as rsps:
        rsps.add(MOCKED_LOGIN)
        rsps.get("https://api.bitwarden.eu/public/members", status=status)
        client = BitwardenPublicApi(logger=logging.getLogger(), client_id="foo", client_secret="bar")

        with pytest.raises(Exception, match="Failed to retrieve users"):
            GetUserDetails(client).get_user(username="test.user01")


def test_upstream_timeout_is_not_reported_as_missing_user() -> None:
    with responses.RequestsMock(assert_all_requests_are_fired=True) as rsps:
        rsps.add(MOCKED_LOGIN)
        rsps.get("https://api.bitwarden.eu/public/members", body=Timeout("Bitwarden timed out"))
        client = BitwardenPublicApi(logger=logging.getLogger(), client_id="foo", client_secret="bar")

        with pytest.raises(Timeout, match="Bitwarden timed out"):
            GetUserDetails(client).get_user(username="test.user01")
