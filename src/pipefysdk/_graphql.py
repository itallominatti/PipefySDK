"""GraphQL query and mutation documents for the official Pipefy GraphQL API.

All operations use GraphQL variables instead of string interpolation to avoid
injection and escaping bugs. Field selections stay well within Pipefy's official
query limits (complexity <= 50,000; depth <= 15; execution timeout <= 33s).

Reference: https://developers.pipefy.com/graphql
"""

_CARD_FIELDS_SELECTION = """
fields {
  field {
    id
    index_name
    type
  }
  phase_field {
    id
    index_name
    options
  }
  name
  value
  native_value
  array_value
  date_value
  datetime_value
  float_value
  indexName
  report_value
  filled_at
  updated_at
}
"""

_CARD_ATTACHMENTS_SELECTION = """
attachments {
  createdAt
  createdBy {
    id
    name
    email
  }
  field {
    id
    index_name
    type
  }
  path
  url
}
"""

_CARD_CHILD_RELATIONS_SELECTION = """
child_relations {
  id
  name
  cards {
    id
    title
    fields {
      field {
        id
      }
      name
      value
    }
  }
}
"""

CARD_QUERY = f"""
query GetCard($id: ID!) {{
  card(id: $id) {{
    id
    title
    url
    done
    expired
    late
    age
    current_phase_age
    due_date
    createdAt
    updated_at
    finished_at
    current_phase {{
      id
      name
      description
    }}
    pipe {{
      id
      name
      description
    }}
    assignees {{
      id
      name
      email
    }}
    labels {{
      id
      name
      color
    }}
    {_CARD_FIELDS_SELECTION}
    {_CARD_ATTACHMENTS_SELECTION}
    {_CARD_CHILD_RELATIONS_SELECTION}
  }}
}}
"""

CARD_FULL_QUERY = f"""
query GetCardFull($id: ID!) {{
  card(id: $id) {{
    id
    suid
    title
    url
    path
    done
    expired
    late
    age
    current_phase_age
    due_date
    createdAt
    updated_at
    finished_at
    started_current_phase_at
    creatorEmail
    emailMessagingAddress
    attachments_count
    comments_count
    checklist_items_count
    checklist_items_checked_count
    createdBy {{
      id
      name
      email
    }}
    current_phase {{
      id
      name
      description
    }}
    pipe {{
      id
      name
      description
      emailAddress
    }}
    assignees {{
      id
      name
      email
    }}
    labels {{
      id
      name
      color
    }}
    comments {{
      id
      text
      created_at
      author {{
        id
        name
        email
      }}
    }}
    parent_relations {{
      id
      name
    }}
    phases_history {{
      became_late
      created_at
      draft
      duration
      firstTimeIn
      lastTimeIn
      lastTimeOut
      phase {{
        id
        name
      }}
    }}
    {_CARD_FIELDS_SELECTION}
    {_CARD_ATTACHMENTS_SELECTION}
    {_CARD_CHILD_RELATIONS_SELECTION}
  }}
}}
"""

CARD_FIELDS_QUERY = f"""
query GetCardFields($id: ID!) {{
  card(id: $id) {{
    id
    title
    {_CARD_FIELDS_SELECTION}
  }}
}}
"""

CARD_ATTACHMENTS_QUERY = f"""
query GetCardAttachments($id: ID!) {{
  card(id: $id) {{
    id
    {_CARD_ATTACHMENTS_SELECTION}
  }}
}}
"""

CARD_CHILD_RELATIONS_QUERY = f"""
query GetCardWithChildRelations($id: ID!) {{
  card(id: $id) {{
    id
    title
    {_CARD_FIELDS_SELECTION}
    {_CARD_CHILD_RELATIONS_SELECTION}
  }}
}}
"""

FIND_CARDS_QUERY = f"""
query FindCards($pipeId: ID!, $search: FindCards!, $first: Int, $after: String) {{
  findCards(pipeId: $pipeId, search: $search, first: $first, after: $after) {{
    pageInfo {{
      hasNextPage
      endCursor
    }}
    edges {{
      node {{
        id
        title
        url
        done
        expired
        createdAt
        updated_at
        current_phase {{
          id
          name
        }}
        {_CARD_FIELDS_SELECTION}
      }}
    }}
  }}
}}
"""

ALL_CARDS_QUERY = f"""
query AllCards($pipeId: ID!, $first: Int, $after: String, $filter: AdvancedSearch) {{
  allCards(pipeId: $pipeId, first: $first, after: $after, filter: $filter) {{
    pageInfo {{
      hasNextPage
      endCursor
    }}
    edges {{
      node {{
        id
        title
        url
        done
        expired
        due_date
        createdAt
        updated_at
        current_phase {{
          id
          name
        }}
        assignees {{
          id
          name
          email
        }}
        labels {{
          id
          name
          color
        }}
        {_CARD_FIELDS_SELECTION}
      }}
    }}
  }}
}}
"""

PHASE_CARDS_QUERY = f"""
query PhaseCards($id: ID!, $first: Int, $after: String) {{
  phase(id: $id) {{
    id
    name
    cards(first: $first, after: $after) {{
      pageInfo {{
        hasNextPage
        endCursor
      }}
      edges {{
        node {{
          id
          title
          url
          done
          expired
          createdAt
          updated_at
          {_CARD_FIELDS_SELECTION}
        }}
      }}
    }}
  }}
}}
"""

PIPE_QUERY = """
query GetPipe($id: ID!) {
  pipe(id: $id) {
    id
    name
    description
    emailAddress
    cards_count
    public
    phases {
      id
      name
      description
      done
      cards_count
    }
    labels {
      id
      name
      color
    }
    start_form_fields {
      id
      index_name
      label
      type
      required
      options
    }
    webhooks {
      id
      name
      url
      actions
      headers
      email
    }
  }
}
"""

PHASE_QUERY = """
query GetPhase($id: ID!) {
  phase(id: $id) {
    id
    name
    description
    done
    cards_count
    fields {
      id
      index_name
      label
      type
      required
      options
    }
  }
}
"""

ORGANIZATION_USERS_QUERY = """
query GetOrganizationUsers($id: ID!) {
  organization(id: $id) {
    id
    name
    users {
      id
      name
      email
      username
    }
  }
}
"""

PIPE_WEBHOOKS_QUERY = """
query ListPipeWebhooks($id: ID!) {
  pipe(id: $id) {
    id
    webhooks {
      id
      name
      url
      actions
      headers
      email
    }
  }
}
"""

PIPE_REPORT_EXPORT_QUERY = """
query GetPipeReportExport($id: ID!) {
  pipeReportExport(id: $id) {
    id
    fileURL
    state
    startedAt
    requestedBy {
      id
      name
      email
    }
  }
}
"""

TABLE_RECORD_QUERY = """
query GetTableRecord($id: ID!) {
  table_record(id: $id) {
    id
    title
    done
    created_at
    updated_at
    table {
      id
      name
    }
    record_fields {
      field {
        id
        index_name
        type
      }
      name
      value
      native_value
      array_value
      date_value
      datetime_value
      float_value
      filled_at
      updated_at
    }
  }
}
"""

TABLE_RECORDS_QUERY = """
query ListTableRecords($tableId: ID!, $first: Int, $after: String) {
  table_records(table_id: $tableId, first: $first, after: $after) {
    pageInfo {
      hasNextPage
      endCursor
    }
    edges {
      node {
        id
        title
        done
        created_at
        updated_at
        record_fields {
          field {
            id
            index_name
            type
          }
          name
          value
          native_value
          array_value
          date_value
          datetime_value
          float_value
          filled_at
          updated_at
        }
      }
    }
  }
}
"""

CREATE_CARD_MUTATION = """
mutation CreateCard($input: CreateCardInput!) {
  createCard(input: $input) {
    clientMutationId
    card {
      id
      title
      url
      current_phase {
        id
        name
      }
    }
  }
}
"""

UPDATE_CARD_MUTATION = """
mutation UpdateCard($input: UpdateCardInput!) {
  updateCard(input: $input) {
    card {
      id
      title
      due_date
      assignees {
        id
        name
        email
      }
      labels {
        id
        name
        color
      }
    }
  }
}
"""

UPDATE_FIELDS_VALUES_MUTATION = """
mutation UpdateFieldsValues($input: UpdateFieldsValuesInput!) {
  updateFieldsValues(input: $input) {
    success
    userErrors {
      field
      message
    }
  }
}
"""

MOVE_CARD_TO_PHASE_MUTATION = """
mutation MoveCardToPhase($input: MoveCardToPhaseInput!) {
  moveCardToPhase(input: $input) {
    card {
      id
      title
      current_phase {
        id
        name
      }
    }
  }
}
"""

DELETE_CARD_MUTATION = """
mutation DeleteCard($input: DeleteCardInput!) {
  deleteCard(input: $input) {
    success
  }
}
"""

CREATE_COMMENT_MUTATION = """
mutation CreateComment($input: CreateCommentInput!) {
  createComment(input: $input) {
    comment {
      id
      text
      created_at
      author {
        id
        name
        email
      }
    }
  }
}
"""

CREATE_WEBHOOK_MUTATION = """
mutation CreateWebhook($input: CreateWebhookInput!) {
  createWebhook(input: $input) {
    webhook {
      id
      name
      url
      actions
      headers
      email
    }
  }
}
"""

DELETE_WEBHOOK_MUTATION = """
mutation DeleteWebhook($input: DeleteWebhookInput!) {
  deleteWebhook(input: $input) {
    success
  }
}
"""

CREATE_PRESIGNED_URL_MUTATION = """
mutation CreatePresignedUrl($input: CreatePresignedUrlInput!) {
  createPresignedUrl(input: $input) {
    url
  }
}
"""

EXPORT_PIPE_REPORT_MUTATION = """
mutation ExportPipeReport($input: ExportPipeReportInput!) {
  exportPipeReport(input: $input) {
    pipeReportExport {
      id
      state
      fileURL
      startedAt
    }
  }
}
"""

CREATE_INBOX_EMAIL_MUTATION = """
mutation CreateInboxEmail($input: CreateInboxEmailInput!) {
  createInboxEmail(input: $input) {
    inbox_email {
      id
      state
    }
  }
}
"""

SEND_INBOX_EMAIL_MUTATION = """
mutation SendInboxEmail($input: SendInboxEmailInput!) {
  sendInboxEmail(input: $input) {
    success
  }
}
"""

CREATE_TABLE_RECORD_MUTATION = """
mutation CreateTableRecord($input: CreateTableRecordInput!) {
  createTableRecord(input: $input) {
    table_record {
      id
      title
      done
    }
  }
}
"""

DELETE_TABLE_RECORD_MUTATION = """
mutation DeleteTableRecord($input: DeleteTableRecordInput!) {
  deleteTableRecord(input: $input) {
    success
  }
}
"""
