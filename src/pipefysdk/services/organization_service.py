from typing import Optional

from ..errors.search_field_pipefy_error import SearchFieldPipefyError

class OrganizationService:
    def __init__(self, request_func, queries, mutations):
        self._request = request_func
        self._mutations = mutations
        self._queries = queries

    def get_users_from_organization(self, organization_id: int) -> list:
        """Fetch every organization member, following pagination cursors."""
        users = []
        after: Optional[str] = None
        while True:
            query = self._queries.get_organization_members(organization_id, after=after)
            response = self._request(query)
            if 'errors' in response:
                raise PermissionError("Permission denied. you dont have access to this organization")

            members = response.get("data", {}).get("organization", {}).get("members", {})
            for edge in members.get("edges", []):
                user = edge.get("node", {}).get("user")
                if user:
                    users.append(user)

            page_info = members.get("pageInfo", {})
            if not page_info.get("hasNextPage"):
                break
            after = page_info.get("endCursor")
        return users

    def get_specific_user_from_organization(self, organization_id: int, email: str) -> Optional[dict]:
        for user in self.get_users_from_organization(organization_id):
            if user.get("email") == email:
                return user
        return None