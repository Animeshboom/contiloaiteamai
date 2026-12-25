from pydantic import BaseModel, ConfigDict, Field


class TwoStepStatus(BaseModel):
    available: bool  # False until migration 0020 is applied
    enabled: bool  # what to show: On or Off
    enrolled: bool  # an authenticator app is set up
    studio_required: bool
    ask_at_login: bool


class TwoStepChange(BaseModel):
    model_config = ConfigDict(extra="forbid")  # your own account only: a user id is refused, not ignored

    enabled: bool
    password: str | None = Field(default=None, max_length=200)  # needed to turn it off


class StudioPolicy(BaseModel):
    model_config = ConfigDict(extra="forbid")

    required: bool


class BackupCodesLeft(BaseModel):
    remaining: int


class BackupCodes(BaseModel):
    codes: list[str]  # shown once; only hashes are stored


class Recovery(BaseModel):
    model_config = ConfigDict(extra="forbid")

    code: str = Field(min_length=8, max_length=40)
    password: str = Field(min_length=1, max_length=200)
    mfa_token: str | None = None  # local sign-in: the ticket from the password step


class TwoStepUser(BaseModel):
    id: int
    email: str
    full_name: str
    role: str
    enabled: bool
    enrolled: bool | None
