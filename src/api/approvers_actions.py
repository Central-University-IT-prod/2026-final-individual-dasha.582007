from fastapi import APIRouter, Depends, Query, status
from sqlalchemy import and_, exists, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from api.schemas.approvers_actions import ApproveExperimentSchema, Status
from api.schemas.experiments import ExperimentOutSmallSchema, ExperimentReturnList
from api.schemas.openapi import ApiErrorResponse
from api.schemas.schemas import JWTResult
from core.db_settings import get_db
from core.policy_license import *
from domain.auth_deps import get_current_user
from models.models import (
    ActionsModel,
    ApprovalGroupsModel,
    ExperimentModel,
    MembersModel,
)

router = APIRouter(prefix="/api/v1/approvers", tags=["Actions for approvers"])


@router.get(
    "/my_experiments",
    status_code=status.HTTP_200_OK,
    response_model=ExperimentReturnList,
    summary="Get experiments for approvers",
    description=(
        "Получение данных об экспериментах, над которыми может совершать действия конкретный аппрувер\n"
        "- Доступно для ADMIN, APPROVER"
    ),
    responses={
        401: {"description": "Пользователь не авторизован", "model": ApiErrorResponse},
        403: {"description": "Недостаточно прав", "model": ApiErrorResponse},
    },
)
async def my_experiments(
    page: int = Query(0, ge=0),
    size: int = Query(20, ge=1, le=100),
    statuses: list[Status] | None = Query(default=None),
    current_user: JWTResult = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    admin_approver_only(current_user)

    offset = page * size

    stmt_team_ids = (
        select(ExperimentModel.id)
        .select_from(ExperimentModel)
        .join(
            ApprovalGroupsModel,
            ApprovalGroupsModel.experimenterId == ExperimentModel.creatorId,
        )
        .join(MembersModel, MembersModel.teamId == ApprovalGroupsModel.teamId)
        .where(MembersModel.userId == current_user.id)
        .where(ExperimentModel.isActive.is_(True))
    )

    if statuses:
        stmt_team_ids = stmt_team_ids.where(ExperimentModel.status.in_(statuses))

    # для fallback. admin видит эксперименты, у которых нет аппрувер группы
    stmt_fallback_ids = None
    if current_user.role == "ADMIN":
        stmt_fallback_ids = (
            select(ExperimentModel.id)
            .select_from(ExperimentModel)
            .where(~exists().where(ApprovalGroupsModel.experimenterId == ExperimentModel.creatorId))
            .where(ExperimentModel.isActive.is_(True))
        )
        if statuses:
            stmt_fallback_ids = stmt_fallback_ids.where(ExperimentModel.status.in_(statuses))

    if stmt_fallback_ids is not None:
        base_ids = stmt_team_ids.union(stmt_fallback_ids).subquery()
    else:
        base_ids = stmt_team_ids.subquery()

    total = await db.scalar(select(func.count()).select_from(base_ids))

    stmt = (
        select(ExperimentModel)
        .where(ExperimentModel.id.in_(select(base_ids.c.id)))
        .order_by(ExperimentModel.id.asc())
        .offset(offset)
        .limit(size)
    )

    result = await db.execute(stmt)
    experiments = result.scalars().all()

    return {
        "items": [ExperimentOutSmallSchema.model_validate(e) for e in experiments],
        "page": page,
        "size": size,
        "total": total,
    }


# get для конкретного не нужен, тк ручка есть в экспериментах


@router.post(
    "/action",
    status_code=status.HTTP_201_CREATED,
    summary="Approver action",
    description=(
        "Действие над экспериментов со стороны аппрувера\n- Доступно для ADMIN, APPROVER\n"
    ),
    responses={
        400: {"description": "Невалидный JSON", "model": ApiErrorResponse},
        401: {"description": "Пользователь не авторизован", "model": ApiErrorResponse},
        403: {"description": "Недостаточно прав", "model": ApiErrorResponse},
        404: {"description": "Объект не найден", "model": ApiErrorResponse},
        409: {"description": "Конфликт. Ресурс уже существует", "model": ApiErrorResponse},
    },
)
async def action(
    data: ApproveExperimentSchema,
    current_user: JWTResult = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    admin_approver_only(current_user)

    experiment = await db.scalar(
        select(ExperimentModel).where(ExperimentModel.id == data.expId).with_for_update()
    )
    if not experiment:
        raise HTTPException(status_code=404)

    if experiment.status != Status.REVIEW:
        raise HTTPException(status_code=400)

    approval_group = await db.scalar(
        select(ApprovalGroupsModel).where(
            ApprovalGroupsModel.experimenterId == experiment.creatorId
        )
    )

    if approval_group is None:
        if current_user.role != "ADMIN":
            raise HTTPException(status_code=403, detail="Not allowed to act on this experiment")
        threshold = 1
    else:
        in_team = await db.scalar(
            select(
                exists().where(
                    and_(
                        MembersModel.teamId == approval_group.teamId,
                        MembersModel.userId == current_user.id,
                    )
                )
            )
        )
        if not in_team:
            raise HTTPException(status_code=403, detail="Not allowed to act on this experiment")

        threshold = approval_group.approvalThreshold

    already_voted_stmt = select(
        exists().where(
            and_(
                ActionsModel.expId == data.expId,
                ActionsModel.approverId == current_user.id,
                ActionsModel.version == experiment.version,
            )
        )
    )
    if await db.scalar(already_voted_stmt):
        raise HTTPException(status_code=409, detail="Already voted for this version")

    action_row = ActionsModel(
        approverId=current_user.id,
        expId=data.expId,
        version=experiment.version,
        status=data.status,
        comment=data.comment,
    )
    db.add(action_row)
    await db.flush()

    if data.status == "DRAFT":
        experiment.status = "DRAFT"
        experiment.approverComment = data.comment
        await db.commit()
        return {"status": "back to draft"}

    approved_cnt = (
        await db.scalar(
            select(func.count())
            .select_from(ActionsModel)
            .where(
                and_(
                    ActionsModel.expId == data.expId,
                    ActionsModel.version == experiment.version,
                    ActionsModel.status == Status.APPROVED,
                )
            )
        )
        or 0
    )

    if threshold > 0 and approved_cnt >= threshold:
        experiment.status = Status.APPROVED

    await db.commit()
    return {"status": "success"}
