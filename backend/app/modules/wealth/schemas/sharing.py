from pydantic import BaseModel


class OwnerRead(BaseModel):
    """Who owns an item another member of your household shares with you."""

    id: int
    name: str


SHARED_DESCRIPTION = "Visible, read-only, to the other members of your household"
OWNER_DESCRIPTION = "Who owns it, when it's another member's shared item; null when it's yours"
READ_ONLY_DESCRIPTION = "Another member's shared item: you can read it, not change it"
