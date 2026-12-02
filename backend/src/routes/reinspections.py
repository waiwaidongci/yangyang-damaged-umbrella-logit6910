from datetime import datetime
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, ConfigDict, Field, model_validator

from src.cache import write_allowed
from src.enums import Role
from src.errors import Problem
from src.security import current_user, require
from src.services import reinspections


OBSERVATION_ID = Annotated[str, Field(min_length=1, max_length=48, pattern=r"^[A-Za-z0-9._-]+$")]


class ReinspectionInput(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    observation_ids: list[OBSERVATION_ID] = Field(min_length=1, max_length=12)
    was_donor: Annotated[int, Field(ge=0, le=1)] | None = None
    note: str = Field(min_length=8, max_length=600)

    @model_validator(mode="after")
    def purposeful(self):
        if len(set(self.observation_ids)) < 2 and self.was_donor is None:
            raise ValueError("Link at least two observations or correct the donor label.")
        return self


class ReinspectionItem(BaseModel):
    id: UUID
    dataset_id: UUID
    observation_ids: list[str]
    was_donor: int | None
    note: str
    created_by: str
    created_at: datetime
    confirmed_by: str | None
    confirmed_at: datetime | None


class ConfirmResult(BaseModel):
    reinspection: ReinspectionItem
    halted_run_ids: list[UUID]


router = APIRouter(tags=["Re-inspection"])


@router.post("/umbrella-intakes/{dataset_id}/reinspections", response_model=ReinspectionItem, status_code=201)
def submit(dataset_id: UUID, data: ReinspectionInput, user=Depends(require(Role.ANALYST))):
    if not write_allowed(f"reinspect:{user['id']}", 20):
        raise Problem(429, "reinspection_limited", "Re-inspection quota reached.")
    return reinspections.submit(dataset_id, data, user["id"])


@router.get("/umbrella-intakes/{dataset_id}/reinspections", response_model=list[ReinspectionItem])
def list_records(
    dataset_id: UUID,
    limit: Annotated[int, Query(ge=1, le=100)] = 30,
    offset: Annotated[int, Query(ge=0)] = 0,
    _user=Depends(current_user),
):
    return reinspections.list_for_dataset(dataset_id, limit, offset)


@router.put("/reinspections/{reinspection_id}/confirm", response_model=ConfirmResult)
def confirm(reinspection_id: UUID, user=Depends(require(Role.REVIEWER))):
    record, halted = reinspections.confirm(reinspection_id, user["id"])
    return {"reinspection": record, "halted_run_ids": halted}
