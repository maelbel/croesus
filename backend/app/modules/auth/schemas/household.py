from datetime import datetime

from pydantic import BaseModel, Field

MIN_PASSWORD_LENGTH = 12


class HouseholdMemberRead(BaseModel):
    user_id: int
    name: str = Field(description="Display name, or the username when none is set")
    role: str = Field(description="owner or member")
    is_you: bool


class HouseholdInviteRead(BaseModel):
    id: int
    created_by: str = Field(description="Name of the member who created it")
    expires_at: datetime


class HouseholdRead(BaseModel):
    id: int
    name: str | None
    your_role: str
    members: list[HouseholdMemberRead]
    pending_invites: list[HouseholdInviteRead]


class HouseholdStatus(BaseModel):
    household: HouseholdRead | None = Field(description="Null when you're in no household")


class HouseholdUpdate(BaseModel):
    name: str | None = Field(None, max_length=100)


class InviteCreated(BaseModel):
    id: int
    token: str = Field(description="Shown only in this response: only its hash is stored")
    expires_at: datetime


class InvitePreview(BaseModel):
    household_name: str | None
    invited_by: str


class JoinRequest(BaseModel):
    token: str
    username: str = Field(min_length=1, max_length=255)
    password: str = Field(min_length=MIN_PASSWORD_LENGTH)
    display_name: str | None = Field(None, max_length=100)


class JoinExistingRequest(BaseModel):
    token: str
