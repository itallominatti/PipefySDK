import pytest

from pipefysdk.queries.query_cards import GraphQLQueries
from pipefysdk.mutations.mutation_cards import GraphQLMutations
from pipefysdk.services.organization_service import OrganizationService


class PagedRequester:
    """Returns a sequence of responses, one per call."""

    def __init__(self, responses):
        self.responses = list(responses)
        self.calls = 0

    def __call__(self, query):
        response = self.responses[self.calls]
        self.calls += 1
        return response


def make_members_page(users, has_next, cursor=None):
    return {
        "data": {
            "organization": {
                "members": {
                    "edges": [{"node": {"user": u}} for u in users],
                    "pageInfo": {"hasNextPage": has_next, "endCursor": cursor},
                }
            }
        }
    }


def make_service(responses):
    requester = PagedRequester(responses)
    service = OrganizationService(requester, GraphQLQueries(), GraphQLMutations())
    return service, requester


def test_get_users_follows_pagination():
    page1 = make_members_page(
        [{"email": "a@x.com", "id": "1"}], has_next=True, cursor="C1"
    )
    page2 = make_members_page(
        [{"email": "b@x.com", "id": "2"}], has_next=False
    )
    service, requester = make_service([page1, page2])

    users = service.get_users_from_organization(10)

    assert [u["email"] for u in users] == ["a@x.com", "b@x.com"]
    assert requester.calls == 2


def test_get_specific_user_found():
    page = make_members_page(
        [{"email": "a@x.com", "id": "1"}, {"email": "b@x.com", "id": "2"}],
        has_next=False,
    )
    service, _ = make_service([page])
    user = service.get_specific_user_from_organization(10, "b@x.com")
    assert user["id"] == "2"


def test_get_specific_user_not_found_returns_none():
    page = make_members_page([{"email": "a@x.com", "id": "1"}], has_next=False)
    service, _ = make_service([page])
    assert service.get_specific_user_from_organization(10, "missing@x.com") is None


def test_permission_error_raised():
    service, _ = make_service([{"errors": [{"message": "denied"}]}])
    with pytest.raises(PermissionError):
        service.get_users_from_organization(10)
