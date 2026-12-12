"""Pydantic request/response models."""

from __future__ import annotations

from datetime import date, datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from ..core import validation
from .domain import Branch, ContractStatus, DocumentType, Role


class SignupRequest(BaseModel):
    """Identity details collected at signup and persisted in SQLite."""

    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")

    full_name: str = Field(
        min_length=3,
        max_length=120,
        examples=["Ion Popescu"],
        description="Full name (Nume și prenume).",
    )
    cnp: str = Field(
        max_length=13,
        examples=["1900101123457"],
        description=(
            "Romanian personal numeric code (CNP), 13 digits. "
            "The checksum is not enforced."
        ),
    )
    id_document_series: str = Field(
        max_length=2,
        examples=["RR"],
        description="ID document series (Serie CI / pașaport).",
    )
    id_document_number: str = Field(
        max_length=9,
        examples=["123456"],
        description="ID document number (Număr CI / pașaport).",
    )
    address: str = Field(
        min_length=10,
        max_length=250,
        examples=["Str. Florilor 12, ap. 3, Cluj-Napoca, Cluj"],
        description="Full residential address (Adresă de domiciliu).",
    )
    date_of_birth: date = Field(
        examples=["1990-01-01"],
        description="Date of birth used to enforce age rules.",
    )
    branch: Branch | None = Field(
        default=None,
        description="Optional home branch.",
    )
    email: str = Field(
        max_length=254,
        examples=["ion.popescu@example.com"],
        description="Email address used for login and coordination.",
    )
    phone: str = Field(
        max_length=24,
        examples=["+40712345678"],
        description="Phone number used for operational coordination.",
    )
    username: str = Field(
        min_length=3,
        max_length=32,
        pattern=r"^[A-Za-z0-9._-]+$",
        examples=["ionpopescu"],
    )
    password: str = Field(
        min_length=10,
        max_length=128,
        description="At least 10 characters, including a letter and a digit.",
    )
    parent_name: str | None = Field(default=None, max_length=120)
    parent_cnp: str | None = Field(default=None, max_length=13)
    parent_contact: str | None = Field(default=None, max_length=120)
    parent_consent_given: bool = False

    @field_validator("full_name")
    @classmethod
    def _validate_full_name(cls, value: str) -> str:
        normalized = validation.normalize_full_name(value)
        parts = normalized.split(" ")
        if len(parts) < 2 or any(len(part) < 2 for part in parts):
            raise ValueError("Provide both the family name and the given name.")
        if any(char.isdigit() for char in normalized):
            raise ValueError("Full name must not contain digits.")
        return normalized

    @field_validator("cnp", mode="before")
    @classmethod
    def _normalize_cnp(cls, value: object) -> object:
        if isinstance(value, str):
            return validation.normalize_cnp(value)
        return value

    @field_validator("cnp")
    @classmethod
    def _validate_cnp(cls, value: str) -> str:
        normalized = validation.normalize_cnp(value)
        if not validation.is_valid_cnp(normalized):
            raise ValueError("CNP must contain exactly 13 digits.")
        return normalized

    @field_validator("id_document_series")
    @classmethod
    def _validate_document_series(cls, value: str) -> str:
        normalized = validation.normalize_document_series(value)
        if not validation.is_valid_document_series(normalized):
            raise ValueError("Document series must be exactly 2 letters or digits.")
        return normalized

    @field_validator("id_document_number")
    @classmethod
    def _validate_document_number(cls, value: str) -> str:
        normalized = validation.normalize_document_number(value)
        if not validation.is_valid_document_number(normalized):
            raise ValueError("Document number must contain 6 to 9 letters or digits.")
        return normalized

    @field_validator("email")
    @classmethod
    def _validate_email(cls, value: str) -> str:
        normalized = value.strip().lower()
        if not validation.is_valid_email(normalized):
            raise ValueError("Enter a valid email address.")
        return normalized

    @field_validator("phone")
    @classmethod
    def _validate_phone(cls, value: str) -> str:
        normalized = validation.normalize_phone(value)
        if not validation.is_valid_phone(normalized):
            raise ValueError("Enter a valid phone number, e.g. +40712345678.")
        return normalized

    @field_validator("password")
    @classmethod
    def _validate_password_strength(cls, value: str) -> str:
        if not any(char.isalpha() for char in value):
            raise ValueError("Password must contain at least one letter.")
        if not any(char.isdigit() for char in value):
            raise ValueError("Password must contain at least one digit.")
        return value

    @model_validator(mode="after")
    def _validate_identity(self) -> SignupRequest:
        if self.date_of_birth > date.today():
            raise ValueError("date_of_birth cannot be in the future.")
        return self


class LoginRequest(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")

    username: str = Field(
        min_length=1,
        max_length=254,
        description="Username or email address.",
        examples=["ionpopescu"],
    )
    password: str = Field(min_length=1, max_length=128)


class UserRolePublic(BaseModel):
    id: int
    role: Role
    branch: Branch | None = None


class UserPublic(BaseModel):
    """Shared user model returned by the API (never the password hash)."""

    id: int
    email: str
    name: str
    birthDate: date | None
    branch: Branch | None
    roles: list[UserRolePublic] = Field(default_factory=list)
    createdAt: datetime
    username: str
    phone: str
    cnp: str
    id_document_series: str
    id_document_number: str
    address: str
    is_minor: bool


class TokenResponse(BaseModel):
    access_token: str
    token_type: Literal["bearer"] = "bearer"
    expires_at: datetime
    user: UserPublic


class ChatMessage(BaseModel):
    model_config = ConfigDict(extra="forbid")

    role: Literal["user", "assistant"]
    content: str = Field(min_length=1, max_length=4000)


class ChatRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    messages: list[ChatMessage] = Field(min_length=1, max_length=50)

    @model_validator(mode="after")
    def _last_message_is_from_user(self) -> ChatRequest:
        if self.messages[-1].role != "user":
            raise ValueError("The last message must be from the user.")
        return self


class ChatResponse(BaseModel):
    reply: str
    provider: str | None = None


class RoleAssignment(BaseModel):
    model_config = ConfigDict(extra="forbid")

    role: Role
    branch: Branch | None = Field(
        default=None,
        description="None or empty means the role applies to all branches.",
    )


class AuditLogPublic(BaseModel):
    id: int
    actorId: int | None
    action: str
    entity: str
    entityId: str
    details: dict[str, Any]
    createdAt: datetime


class PointTransactionPublic(BaseModel):
    id: int
    userId: int
    points: int
    reason: str
    source: str
    sourceId: str
    idempotencyKey: str
    createdAt: datetime


class AwardPointsRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    userId: int
    points: int
    reason: str = Field(min_length=1, max_length=200)
    source: str = Field(min_length=1, max_length=50)
    sourceId: str = Field(min_length=1, max_length=100)
    idempotencyKey: str | None = None


class AwardPointsResponse(BaseModel):
    transaction: PointTransactionPublic
    created: bool


class UserPointsResponse(BaseModel):
    userId: int
    balance: int
    transactions: list[PointTransactionPublic]


class DemoUserPublic(BaseModel):
    """Non-PII summary of a seeded demo account for the 'Login as...' switcher."""

    id: int
    email: str
    name: str
    username: str
    branch: Branch | None
    roles: list[UserRolePublic] = Field(default_factory=list)
    is_minor: bool


class DemoLoginRequest(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")

    username: str = Field(
        min_length=1,
        max_length=254,
        description="Demo account username or email address.",
        examples=["responsabil.voluntari"],
    )


class ChatStatusResponse(BaseModel):
    provider: str | None = None
    mode: Literal["llm", "fallback"]


class MetaConfigResponse(BaseModel):
    branches: list[Branch]
    roles: list[Role]
    minimum_signup_age: int
    demo_mode: bool


class HealthResponse(BaseModel):
    status: Literal["ok"]
    database: Literal["ok"]


class LayoutPageSummary(BaseModel):
    page: int
    blocks_count: int
    fields_schema: dict[str, Any] | None = None
    layout_url: str
    markdown_url: str
    schema_url: str
    validate_url: str
    images: dict[str, str] = Field(default_factory=dict)


class LayoutAnalyzeResponse(BaseModel):
    document_id: str
    filename: str
    pages_count: int
    pages: list[LayoutPageSummary]


class LayoutValidationResponse(BaseModel):
    valid: Literal[True] = True
    data: dict[str, Any]


class DocumentTemplatePublic(BaseModel):
    id: int
    docType: DocumentType
    version: int
    title: str
    description: str
    sha256Hash: str
    isCustomUpload: bool
    isActive: bool
    uploadedBy: int | None
    createdAt: datetime
    downloadUrl: str


class GenerateDocumentRequest(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")

    docType: DocumentType
    userId: int | None = Field(
        default=None,
        description="Target user ID. Omit to generate for the currently logged-in user.",
    )
    includeAnnexes: bool = Field(
        default=True,
        description=(
            "For CONTRACT, bundles FISA_VOLUNTARIAT and FISA_PROTECTIE into the same PDF. "
            "For CERTIFICAT, bundles RAPORT_ACTIVITATE into the same PDF."
        ),
    )
    allowDuplicate: bool = Field(
        default=False,
        description="Allow generating a new CONTRACT even if an active/non-ended contract already exists.",
    )
    activitiesSummary: str | None = Field(default=None, max_length=1000)
    competencies: str | None = Field(default=None, max_length=500)
    coordinatorName: str | None = Field(default=None, max_length=120)


class GeneratedDocumentPublic(BaseModel):
    id: int
    userId: int
    userName: str
    templateId: int
    templateVersion: int
    docType: DocumentType
    registryYear: int
    registrySequence: int
    registryNumber: str
    contractDocumentId: int | None
    sha256Hash: str
    status: ContractStatus
    createdBy: int | None
    createdAt: datetime
    downloadUrl: str


class DocumentSearchResult(GeneratedDocumentPublic):
    rank: float
    snippet: str


class VolunteerHoursRequest(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")

    activityDate: date
    hours: float = Field(gt=0, le=500)
    activityDescription: str = Field(min_length=3, max_length=500)
    responsibilities: str = Field(default="", max_length=500)
    competenciesAcquired: str = Field(default="", max_length=500)
    evaluation: str = Field(default="", max_length=500)


class VolunteerHoursPublic(BaseModel):
    id: int
    userId: int
    activityDate: date
    hours: float
    activityDescription: str
    responsibilities: str
    competenciesAcquired: str
    evaluation: str
    loggedBy: int | None
    createdAt: datetime


class VolunteerHoursSummary(BaseModel):
    userId: int
    totalHours: float
    entries: list[VolunteerHoursPublic]


class ParentalConsentRequest(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")

    parentName: str = Field(min_length=3, max_length=120)
    parentCnp: str = Field(default="", max_length=13)
    parentContact: str = Field(default="", max_length=120)
    consentGiven: bool = True


class ParentalConsentPublic(BaseModel):
    userId: int
    parentName: str
    parentCnp: str
    parentContact: str
    consentGiven: bool
    consentAt: datetime | None
    recordedBy: int | None


class PolicySettingPublic(BaseModel):
    key: str
    value: str
    updatedBy: int | None
    updatedAt: datetime


class PolicySettingUpdate(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")

    value: str = Field(min_length=1, max_length=100)


class DocumentStatusUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    status: ContractStatus


class StaffCreateVolunteerRequest(BaseModel):
    """Volunteer profile ('Fișa voluntarului') created by staff or via onboarding link."""

    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")

    full_name: str = Field(min_length=3, max_length=120, examples=["Ana Popescu"])
    cnp: str = Field(max_length=13, examples=["2990101123457"])
    id_document_series: str = Field(max_length=2, examples=["CJ"])
    id_document_number: str = Field(max_length=9, examples=["123456"])
    address: str = Field(min_length=10, max_length=250)
    date_of_birth: date
    branch: Branch | None = None
    email: str = Field(max_length=254, examples=["ana.popescu@example.com"])
    phone: str = Field(max_length=24, examples=["+40712345678"])
    parent_name: str | None = Field(default=None, max_length=120)
    parent_cnp: str | None = Field(default=None, max_length=13)
    parent_contact: str | None = Field(default=None, max_length=120)
    parent_consent_given: bool = False

    @field_validator("full_name")
    @classmethod
    def _validate_full_name(cls, value: str) -> str:
        normalized = validation.normalize_full_name(value)
        parts = normalized.split(" ")
        if len(parts) < 2 or any(len(part) < 2 for part in parts):
            raise ValueError("Provide both the family name and the given name.")
        if any(char.isdigit() for char in normalized):
            raise ValueError("Full name must not contain digits.")
        return normalized

    @field_validator("cnp", mode="before")
    @classmethod
    def _normalize_cnp(cls, value: object) -> object:
        return validation.normalize_cnp(value) if isinstance(value, str) else value

    @field_validator("cnp")
    @classmethod
    def _validate_cnp(cls, value: str) -> str:
        normalized = validation.normalize_cnp(value)
        if not validation.is_valid_cnp(normalized):
            raise ValueError("CNP must contain exactly 13 digits.")
        return normalized

    @field_validator("id_document_series")
    @classmethod
    def _validate_series(cls, value: str) -> str:
        normalized = validation.normalize_document_series(value)
        if not validation.is_valid_document_series(normalized):
            raise ValueError("Document series must be exactly 2 letters or digits.")
        return normalized

    @field_validator("id_document_number")
    @classmethod
    def _validate_number(cls, value: str) -> str:
        normalized = validation.normalize_document_number(value)
        if not validation.is_valid_document_number(normalized):
            raise ValueError("Document number must contain 6 to 9 letters or digits.")
        return normalized

    @field_validator("email")
    @classmethod
    def _validate_email(cls, value: str) -> str:
        normalized = value.strip().lower()
        if not validation.is_valid_email(normalized):
            raise ValueError("Enter a valid email address.")
        return normalized

    @field_validator("phone")
    @classmethod
    def _validate_phone(cls, value: str) -> str:
        normalized = validation.normalize_phone(value)
        if not validation.is_valid_phone(normalized):
            raise ValueError("Enter a valid phone number, e.g. +40712345678.")
        return normalized

    @model_validator(mode="after")
    def _validate_birth(self) -> StaffCreateVolunteerRequest:
        if self.date_of_birth > date.today():
            raise ValueError("date_of_birth cannot be in the future.")
        return self


class OnboardingLinkRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    branch: Branch | None = None


class OnboardingLinkPublic(BaseModel):
    token: str
    branch: Branch | None
    createdAt: datetime
    used: bool
