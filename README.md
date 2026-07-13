# PipefySDK

PipefySDK is a Python SDK for interacting with the Pipefy API. It provides a set of methods to manage cards, fields, attachments, and more — with a focus on keeping GraphQL query complexity ("tokens") low.

## Features

- Retrieve card information (choose exactly which fields to fetch)
- Update single or multiple card fields
- Search values in card fields
- Move cards to different phases
- Manage card attachments
- Set assignees for cards
- Send emails with or without attachments
- List organization users (with automatic pagination)
- Synchronous **and** asynchronous clients, both with connection reuse

## Installation

You can install the package using `pip` or `poetry`:

```sh
pip install pipefysdk
```

or

```sh
poetry add pipefysdk
```

## Usage

### Importing the SDK

Initialize `PipefySDK` with your Pipefy token and URL.

```python
from pipefysdk import PipefySDK

token = "your_token"  # You don't need to include "Bearer"
url = "https://api.pipefy.com/graphql"
pipefy_sdk = PipefySDK(token=token, url=url)
```

The client keeps a pooled HTTP connection open. Use it as a context manager
(or call `pipefy_sdk.close()`) to release it in long-lived processes:

```python
with PipefySDK(token=token, url=url) as pipefy_sdk:
    card = pipefy_sdk.get_card_info(12345)
```

### Methods

#### Get Card Information

Retrieve information about a specific card by its ID. By default only the card's
custom fields are fetched.

```python
card_info = pipefy_sdk.get_card_info(card_id=12345)
print(card_info)
```

##### Minimizing query complexity ("tokens")

Pipefy rate-limits by query complexity, so fetch only what you need. Pass a
`selection` with the exact GraphQL fields you want:

```python
# Only the title and current phase — a much cheaper query
card_info = pipefy_sdk.get_card_info(
    card_id=12345,
    selection=["id", "title", "current_phase { name }"],
)
```

#### Update a Single Card Field

```python
response = pipefy_sdk.update_single_card_field(card_id="12345", field_id="field_id", new_value="new_value")
print(response)
```

#### Update Multiple Card Fields

```python
fields = [{"field_id": "field_id1", "new_value": "value1"}, {"field_id": "field_id2", "new_value": "value2"}]
response = pipefy_sdk.update_multiple_card_fields(card_id="12345", fields=fields)
print(response)
```

#### Search Value in a Field

```python
value = pipefy_sdk.search_value_in_field(card_id=12345, field_id="field_id")
print(value)
```

#### Search Multiple Values in Fields

A single request fetches the card once and resolves all requested field ids
locally — cheaper than one request per field.

```python
field_ids = ["field_id1", "field_id2"]
values = pipefy_sdk.search_multiple_values_in_fields(card_id=12345, field_ids=field_ids)
print(values)
```

#### Move Card to a New Phase

```python
response = pipefy_sdk.move_card_to_phase(new_phase_id=67890, card_id=12345)
print(response)
```

#### Get Attachments from a Card

```python
attachments = pipefy_sdk.get_attachments_from_card(card_id=12345)
print(attachments)
```

#### Set Assignee in a Card

```python
assignee_ids = [111, 222]
response = pipefy_sdk.set_assignee_in_card(card_id=12345, assignee_ids=assignee_ids)
print(response)
```

#### Upload Attachment to a Card

```python
response = pipefy_sdk.upload_and_attach_file(
    card_id=12345,
    organization_id=67890,
    field_id="field_id",
    file_base64="base64_encoded_file",
    file_name="file_name.png",
)
print(response)
```

#### Create a Card

`field_value` accepts text, numbers, booleans and lists (multiselect,
checklists), which are serialized to the correct GraphQL literal.

```python
from pipefysdk.models.models import FieldAttribute

fields = [
    FieldAttribute(field_id="name", field_value="Acme"),
    FieldAttribute(field_id="amount", field_value=1500),
    FieldAttribute(field_id="tags", field_value=["a", "b"]),
]
response = pipefy_sdk.create_card(pipe_id=67890, fields=fields)
print(response)
```

#### Get Users from an Organization

Returns every member, following pagination cursors automatically.

```python
users = pipefy_sdk.get_users_from_organization(organization_id=67890)
print(users)
```

#### Send Email

```python
response = pipefy_sdk.send_email(
    card_id=12345,
    from_email="teste@gmail.com",
    repo_id=67890,
    subject="Teste",
    text="Teste",
    to_email="teste2@gmail.com",
)
print(response)
```

### Async usage

`AsyncPipefySDK` mirrors the card, phase, organization, email and attachment
operations using `httpx.AsyncClient`. Use it as an async context manager so the
connection pool is reused and cleanly closed.

```python
import asyncio
from pipefysdk import AsyncPipefySDK

async def main():
    async with AsyncPipefySDK(token="your_token", url="https://api.pipefy.com/graphql") as pipefy:
        card = await pipefy.get_card_info(12345, selection=["id", "title"])
        value = await pipefy.search_value_in_field(12345, "field_id")
        users = await pipefy.get_users_from_organization(67890)
        await pipefy.send_email(
            card_id=12345, repo_id=67890, from_email="a@x.com",
            subject="Hi", text="Body", to_email="b@x.com",
        )
        print(card, value, len(users))

asyncio.run(main())
```

## Development

Run the test suite with:

```sh
pytest
```

## Contributing

Contributions are welcome! Please open an issue or submit a pull request.

## License

This project is licensed under the MIT License.
