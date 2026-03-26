from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class TeamCreateSchema(BaseModel):
    name: str = Field(..., max_length=254)


class TeamUpdateSchema(BaseModel):
    name: str = Field(..., max_length=254)


class TeamOutSchema(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    name: str
    members: int
    membersIds: list[int]
    experimentersIds: list[int]


class AddDeleteMembersSchema(BaseModel):
    teamId: int
    membersId: list[int]


class MemberBatchItemResult(BaseModel):
    memberId: int
    status: Literal["success", "error"]
    code: str | None = None


class MembersBatchResultSchema(BaseModel):
    items: list[MemberBatchItemResult]


class TeamOutSmallSchema(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    name: str


class TeamsOutListSchema(BaseModel):
    items: list[TeamOutSmallSchema]
    page: int
    size: int
    total: int


class ApprovalGroupBatchUpsertSchema(BaseModel):
    experimenterIds: list[int] = Field(..., min_length=1)
    teamId: int = Field(..., ge=1)
    approvalThreshold: int = Field(..., ge=1)


class ApprovalGroupBatchRemoveSchema(BaseModel):
    experimenterIds: list[int] = Field(..., min_length=1)


class ApprovalGroupBatchItemResult(BaseModel):
    experimenterId: int
    status: Literal["success", "error"]
    code: str | None = None
    approvalGroupId: int | None = None


class ApprovalGroupBatchResultSchema(BaseModel):
    items: list[ApprovalGroupBatchItemResult]


class ApprovalGroupSmallOutSchema(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    teamId: int
    experimenterId: int
    approvalThreshold: int


class ApprovalGroupsOutListSchema(BaseModel):
    items: list[ApprovalGroupSmallOutSchema]
    page: int
    size: int
    total: int


class ApprovalGroupsOutFullSchema(BaseModel):
    id: int
    experimenterId: int
    teamId: int
    approvalThreshold: int
    membersIds: list[int]


class ApprovalGroupDeleteSchema(BaseModel):
    experimenterId: int
