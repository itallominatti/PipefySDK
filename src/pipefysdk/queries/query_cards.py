import json
from typing import Iterable, Optional


class GraphQLQueries:
    # Default card selection used when the caller does not specify one.
    # Kept minimal on purpose: only the card's custom fields.
    DEFAULT_CARD_SELECTION = ("fields { field { id } name value }",)

    @staticmethod
    def get_card(card_id: int, selection: Optional[Iterable[str]] = None) -> str:
        """
        Build a card query letting the caller choose exactly which GraphQL
        fields to fetch, so the query complexity ("tokens") stays minimal.

        Args:
            card_id (int): ID of the card
            selection (Iterable[str] | None): GraphQL selections to request,
                e.g. ["id", "title", "current_phase { name }"]. When omitted,
                only the card's custom fields are fetched.

        Returns:
            str: GraphQL query string
        """
        fields = tuple(selection) if selection is not None else GraphQLQueries.DEFAULT_CARD_SELECTION
        if not fields:
            raise ValueError("selection must contain at least one field")
        body = "\n            ".join(fields)
        return f"""
        {{
          card(id: "{card_id}") {{
            {body}
          }}
        }}
        """

    @staticmethod
    def search_fields_in_card(card_id: int) -> str:
        """
        Search fields in a card.

        Args:
            card_id (int): ID of the card

        Returns:
            str: GraphQL query string

        """
        query = f"""
        {{
          card(id: "{card_id}") {{
            fields {{
              field {{
                id
              }}
              name
              value
            }}
          }}
        }}
        """
        return query

    @staticmethod
    def value_in_field_exists(pipe_id: int, field_id: str, value: str) -> str:
        """
        Check if a value exists in a field on a pipe.

        Args:
            pipe_id (int): ID of the pipe
            field_id (str): ID of the field
            value (str): Value to check

        Returns:
            str: GraphQL query string
        """
        query = f"""
        query {{
          findCards(
            pipeId: {pipe_id}
            search: {{ fieldId: "{field_id}", fieldValue: "{value}" }}
          ) {{
            edges {{
              node {{
                fields {{
                  date_value
                  datetime_value
                  filled_at
                  float_value
                  indexName
                  name
                  native_value
                  report_value
                  updated_at
                  value
                }}
                title
                id
                current_phase {{
                  id
                }}
                expired
                createdAt
              }}
            }}
          }}
        }}"""
        return query

    @staticmethod
    def get_attachments_from_card(card_id: int) -> str:
        """
        Get attachments from a card.

        Args:
            card_id (int): ID of the card

        Returns:
            str: GraphQL query string
        """
        query = f"""
            {{
              card(id: "{card_id}") {{
                id
                attachments {{
                    field {{
                        id
                        index_name
                    }}
                    path
                    url
                }}
              }}
            }}
            """
        return query

    @staticmethod
    def get_organization_members(organization_id: int, after: Optional[str] = None) -> str:
        """
        Get organization members using the paginated `members` connection.

        Args:
            organization_id (int): ID of the organization
            after (str | None): Cursor to fetch the next page (endCursor).

        Returns:
            str: GraphQL query string
        """
        after_arg = f', after: {json.dumps(after)}' if after else ""
        query = f"""
           {{
             organization(id: {organization_id}) {{
               members(first: 50{after_arg}) {{
                 edges {{
                   node {{
                     user {{
                       email
                       username
                       id
                     }}
                   }}
                 }}
                 pageInfo {{
                   hasNextPage
                   endCursor
                 }}
               }}
             }}
           }}
           """
        return query