from fastapi import APIRouter, Depends, Query, status
from sqlalchemy import asc, exists, func, select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from api.schemas.openapi import ApiErrorResponse
from api.schemas.schemas import JWTResult
from api.schemas.teams import (
    ApprovalGroupBatchItemResult,
    ApprovalGroupBatchResultSchema,
    ApprovalGroupBatchUpsertSchema,
    ApprovalGroupDeleteSchema,
    ApprovalGroupSmallOutSchema,
    ApprovalGroupsOutFullSchema,
    ApprovalGroupsOutListSchema,
)
from core.db_settings import get_db
from core.policy_license import *
from domain.auth_deps import get_current_user
from models.models import (
    ApprovalGroupsModel,
    ExperimentModel,
    MembersModel,
    TeamModel,
    UserModel,
)

router = APIRouter(prefix="/api/v1/approval_groups", tags=["Approval Groups"])

SYSTEM_REVIEW_RESET_COMMENT = (
    "Review was reset because the approval group was removed/changed. "
    "Please submit for review again."
)


@router.post(
    "",
    status_code=status.HTTP_201_CREATED,
    response_model=ApprovalGroupBatchResultSchema,
    summary="Create approver group",
    description=("Создание связки approver group\n- Доступно для ADMIN"),
    responses={
        400: {"description": "Невалидный JSON", "model": ApiErrorResponse},
        401: {"description": "Пользователь не авторизован", "model": ApiErrorResponse},
        403: {"description": "Недостаточно прав", "model": ApiErrorResponse},
        404: {"description": "Объект не найден", "model": ApiErrorResponse},
        409: {"description": "Конфликт. Ресурс уже существует", "model": ApiErrorResponse},
    },
)
async def create_approval_group(
    data: ApprovalGroupBatchUpsertSchema,
    current_user: JWTResult = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    admin_only(current_user)

    team_exists = await db.scalar(select(exists().where(TeamModel.id == data.teamId)))
    if not team_exists:
        raise HTTPException(
            status_code=404,
            detail={"code": "TEAM_NOT_FOUND", "message": "Team not found"},
        )

    # threshold валидируем
    approvers_count = await db.scalar(
        select(func.count())
        .select_from(MembersModel)
        .join(UserModel, UserModel.id == MembersModel.userId)
        .where(
            MembersModel.teamId == data.teamId,
            UserModel.role == "APPROVER",
        )
    )
    approvers_count = int(approvers_count or 0)

    if approvers_count == 0:
        raise HTTPException(
            status_code=400,
            detail={
                "code": "TEAM_HAS_NO_APPROVERS",
                "message": "Team has no APPROVER members",
            },
        )

    if data.approvalThreshold > approvers_count:
        raise HTTPException(
            status_code=400,
            detail={
                "code": "THRESHOLD_TOO_HIGH",
                "message": "approvalThreshold exceeds team size",
            },
        )

    rows = await db.execute(
        select(UserModel.id, UserModel.role).where(UserModel.id.in_(data.experimenterIds))
    )
    id_to_role = {uid: role for uid, role in rows.all()}

    items: list[ApprovalGroupBatchItemResult] = []
    to_upsert: list[dict] = []

    seen = set()
    for uid in data.experimenterIds:
        if uid in seen:
            continue
        seen.add(uid)

        role = id_to_role.get(uid)
        if role is None:
            items.append(
                ApprovalGroupBatchItemResult(
                    experimenterId=uid, status="error", code="USER_NOT_FOUND"
                )
            )
            continue
        if role != "EXPERIMENTER":
            items.append(
                ApprovalGroupBatchItemResult(
                    experimenterId=uid, status="error", code="NOT_EXPERIMENTER"
                )
            )
            continue

        to_upsert.append(
            {
                "experimenterId": uid,
                "teamId": data.teamId,
                "approvalThreshold": data.approvalThreshold,
            }
        )

    if not to_upsert:
        return ApprovalGroupBatchResultSchema(items=items)

    existing_rows = await db.execute(
        select(
            ApprovalGroupsModel.experimenterId,
            ApprovalGroupsModel.teamId,
            ApprovalGroupsModel.approvalThreshold,
        ).where(ApprovalGroupsModel.experimenterId.in_([r["experimenterId"] for r in to_upsert]))
    )
    existing = {r.experimenterId: r for r in existing_rows.all()}

    need_reset = []
    for row in to_upsert:
        eid = row["experimenterId"]
        old = existing.get(eid)

        if old is None:
            need_reset.append(eid)
            continue

        if old.teamId != data.teamId or old.approvalThreshold != data.approvalThreshold:
            need_reset.append(eid)

    stmt = (
        pg_insert(ApprovalGroupsModel)
        .values(to_upsert)
        .on_conflict_do_update(
            index_elements=["experimenterId"],
            set_={"teamId": data.teamId, "approvalThreshold": data.approvalThreshold},
        )
        .returning(ApprovalGroupsModel.experimenterId, ApprovalGroupsModel.id)
    )
    res = await db.execute(stmt)
    upserted = {exp_id: group_id for exp_id, group_id in res.all()}

    need_reset = [eid for eid in need_reset if eid in upserted]

    if need_reset:
        await db.execute(
            update(ExperimentModel)
            .where(
                ExperimentModel.creatorId.in_(need_reset),
                ExperimentModel.status == "REVIEW",
            )
            .values(status="DRAFT", approverComment=SYSTEM_REVIEW_RESET_COMMENT)
        )

    await db.commit()

    for uid in [row["experimenterId"] for row in to_upsert]:
        group_id = upserted.get(uid)
        if group_id is not None:
            items.append(
                ApprovalGroupBatchItemResult(
                    experimenterId=uid,
                    status="success",
                    approvalGroupId=group_id,
                )
            )
        else:
            items.append(
                ApprovalGroupBatchItemResult(experimenterId=uid, status="error", code="DB_ERROR")
            )

    return ApprovalGroupBatchResultSchema(items=items)


@router.get(
    "",
    status_code=status.HTTP_200_OK,
    response_model=ApprovalGroupsOutListSchema,
    summary="Get approver groups",
    description=("Получение информации всех approver groups\n- Доступно для ADMIN\n"),
    responses={
        401: {"description": "Пользователь не авторизован", "model": ApiErrorResponse},
        403: {"description": "Недостаточно прав", "model": ApiErrorResponse},
    },
)
async def get_approval_groups(
    page: int = Query(0, ge=0),
    size: int = Query(20, ge=1, le=100),
    current_user: JWTResult = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    admin_only(current_user)

    offset = page * size

    total = await db.scalar(select(func.count()).select_from(ApprovalGroupsModel))

    stmt = (
        select(ApprovalGroupsModel).order_by(asc(ApprovalGroupsModel.id)).offset(offset).limit(size)
    )
    result = await db.execute(stmt)
    groups = result.scalars().all()

    return {
        "items": [ApprovalGroupSmallOutSchema.model_validate(group) for group in groups],
        "page": page,
        "size": size,
        "total": total,
    }


@router.get(
    "/{id}",
    status_code=status.HTTP_200_OK,
    response_model=ApprovalGroupsOutFullSchema,
    summary="Get approver group",
    description=("Получение approver group\n- Доступно для ADMIN"),
    responses={
        401: {"description": "Пользователь не авторизован", "model": ApiErrorResponse},
        403: {"description": "Недостаточно прав", "model": ApiErrorResponse},
        404: {"description": "Объект не найден", "model": ApiErrorResponse},
    },
)
async def get_approval_group(
    id: int,
    current_user: JWTResult = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    admin_only(current_user)

    stmt = (
        select(
            ApprovalGroupsModel.id.label("id"),
            ApprovalGroupsModel.experimenterId.label("experimenterId"),
            ApprovalGroupsModel.teamId.label("teamId"),
            ApprovalGroupsModel.approvalThreshold.label("approvalThreshold"),
            func.coalesce(
                func.array_remove(func.array_agg(func.distinct(MembersModel.userId)), None),
                [],
            ).label("membersIds"),
        )
        .select_from(ApprovalGroupsModel)
        .join(TeamModel, TeamModel.id == ApprovalGroupsModel.teamId)
        .outerjoin(MembersModel, MembersModel.teamId == TeamModel.id)
        .where(ApprovalGroupsModel.id == id)
        .group_by(
            ApprovalGroupsModel.id,
            ApprovalGroupsModel.experimenterId,
            ApprovalGroupsModel.teamId,
            ApprovalGroupsModel.approvalThreshold,
        )
    )

    row = (await db.execute(stmt)).one_or_none()
    if row is None:
        raise HTTPException(status_code=404)

    return ApprovalGroupsOutFullSchema(
        id=row.id,
        experimenterId=row.experimenterId,
        teamId=row.teamId,
        approvalThreshold=row.approvalThreshold,
        membersIds=row.membersIds,
    )


# так же можно удалять при любых условиях, все эксперименты в ревью уйдут в черновики
@router.delete(
    "",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Delete approver group",
    description=(
        "Удаление связки approver group\n"
        "- Доступно для ADMIN\n"
        "- удаление связки возможно при любых условиях, все эксперименты в ревью уйдут в статус DRAFT"
    ),
    responses={
        400: {"description": "Невалидный JSON", "model": ApiErrorResponse},
        401: {"description": "Пользователь не авторизован", "model": ApiErrorResponse},
        403: {"description": "Недостаточно прав", "model": ApiErrorResponse},
        404: {"description": "Объект не найден", "model": ApiErrorResponse},
    },
)
async def delete_approval_group(
    data: ApprovalGroupDeleteSchema,
    current_user: JWTResult = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    admin_only(current_user)

    stmt = select(ApprovalGroupsModel).where(
        ApprovalGroupsModel.experimenterId == data.experimenterId
    )

    group = await db.scalar(stmt.with_for_update())

    if group is None:
        raise HTTPException(
            status_code=404,
            detail={
                "code": "APPROVAL_GROUP_NOT_FOUND",
                "message": "Approval group not found",
            },
        )

    await db.execute(
        update(ExperimentModel)
        .where(
            ExperimentModel.creatorId == data.experimenterId,
            ExperimentModel.status == "REVIEW",
        )
        .values(status="DRAFT", approverComment=SYSTEM_REVIEW_RESET_COMMENT)
    )

    await db.delete(group)

    await db.commit()
    return
