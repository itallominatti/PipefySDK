from typing import Any, List, Union

from pydantic import BaseModel

class FieldAttribute(BaseModel):
    field_id: str
    # Pipefy fields can hold text, numbers, booleans (e.g. checkboxes) or
    # lists (multiselect, checklists, assignees). The value is serialized with
    # json.dumps in the mutations, which produces a valid GraphQL literal for
    # each of these types.
    field_value: Union[str, int, float, bool, List[Any]]