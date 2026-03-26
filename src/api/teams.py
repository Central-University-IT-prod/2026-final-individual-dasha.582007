from fastapi import APIRouter, Depends, Query, status
from sqlalchemy import asc, delete, exists, func, select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from api.schemas.experiments import Status
from api.schemas.openapi import ApiErrorResponse
from api.schemas.schemas import JWTResult
from api.schemas.teams import (
    AddDeleteMembersSchema,
    MemberBatchItemResult,
    MembersBatchResultSchema,
    TeamCreateSchema,
    TeamOutSchema,
    TeamOutSmallSchema,
    TeamsOutListSchema,
    TeamUpdateSchema,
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

router = APIRouter(prefix="/api/v1/teams", tags=["Teams"])

SYSTEM_REVIEW_RESET_COMMENT = (
    "Review was reset because the approval team was deleted/changed. "
    "Please submit for review again."
)


@router.post(
    "",
    status_code=status.HTTP_201_CREATED,
    response_model=TeamOutSmallSchema,
    summary="Create new approver team",
    description=(
        "Создание новой команды аппруверов\n"
        "- Доступно для ADMIN\n"
        "- Создание команды аппруверов для дальнейшего закрепления approver group"
    ),
    responses={
        400: {"description": "Невалидный JSON", "model": ApiErrorResponse},
        401: {"description": "Пользователь не авторизован", "model": ApiErrorResponse},
        403: {"description": "Недостаточно прав", "model": ApiErrorResponse},
        404: {"description": "Объект не найден", "model": ApiErrorResponse},
        409: {"description": "Конфликт. Ресурс уже существует", "model": ApiErrorResponse},
    },
)
async def create_team(
    data: TeamCreateSchema,
    current_user: JWTResult = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    admin_only(current_user)

    team = TeamModel(name=data.name)

    db.add(team)
    await db.commit()
    await db.refresh(team)

    return TeamOutSmallSchema.model_validate(team)


@router.get(
    "",
    status_code=status.HTTP_200_OK,
    response_model=TeamsOutListSchema,
    summary="Get approver teams",
    description=("Получение информации о командах\n- Доступно для ADMIN"),
    responses={
        401: {"description": "Пользователь не авторизован", "model": ApiErrorResponse},
        403: {"description": "Недостаточно прав", "model": ApiErrorResponse},
    },
)
async def get_teams(
    page: int = Query(0, ge=0),
    size: int = Query(20, ge=1, le=100),
    current_user: JWTResult = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    admin_only(current_user)

    offset = page * size

    total = await db.scalar(select(func.count()).select_from(TeamModel))

    stmt = select(TeamModel).order_by(asc(TeamModel.id)).offset(offset).limit(size)
    result = await db.execute(stmt)
    teams = result.scalars().all()

    return {
        "items": [TeamOutSmallSchema.model_validate(team) for team in teams],
        "page": page,
        "size": size,
        "total": total,
    }


@router.get(
    "/{id}",
    status_code=status.HTTP_200_OK,
    response_model=TeamOutSchema,
    summary="Get approver team",
    description=(
        "Получение информации о конкретной команде\n"
        "- Доступно для ADMIN\n"
        "- Получение информации о команде и ее членах"
    ),
    responses={
        401: {"description": "Пользователь не авторизован", "model": ApiErrorResponse},
        403: {"description": "Недостаточно прав", "model": ApiErrorResponse},
        404: {"description": "Объект не найден", "model": ApiErrorResponse},
    },
)
async def get_team(
    id: int,
    current_user: JWTResult = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    admin_only(current_user)

    stmt = (
        select(
            TeamModel.id.label("id"),
            TeamModel.name.label("name"),
            func.coalesce(
                func.array_remove(func.array_agg(func.distinct(MembersModel.userId)), None),
                [],
            ).label("membersIds"),
            func.coalesce(
                func.array_remove(
                    func.array_agg(func.distinct(ApprovalGroupsModel.experimenterId)),
                    None,
                ),
                [],
            ).label("experimentersIds"),
        )
        .select_from(TeamModel)
        .outerjoin(MembersModel, MembersModel.teamId == TeamModel.id)
        .outerjoin(ApprovalGroupsModel, ApprovalGroupsModel.teamId == TeamModel.id)
        .where(TeamModel.id == id)
        .group_by(TeamModel.id, TeamModel.name)
    )

    row = (await db.execute(stmt)).one_or_none()
    if row is None:
        raise HTTPException(
            status_code=404, detail={"code": "NOT_FOUND", "message": "Team not found"}
        )

    team_out = TeamOutSchema(
        id=row.id,
        name=row.name,
        members=len(row.membersIds),
        membersIds=row.membersIds,
        experimentersIds=row.experimentersIds,
    )
    return team_out


@router.put(
    "/{id}",
    status_code=status.HTTP_200_OK,
    response_model=TeamOutSmallSchema,
    summary="Edit approver team",
    description=("Изменение информации о команде\n- Доступно для ADMIN\n"),
    responses={
        400: {"description": "Невалидный JSON", "model": ApiErrorResponse},
        401: {"description": "Пользователь не авторизован", "model": ApiErrorResponse},
        403: {"description": "Недостаточно прав", "model": ApiErrorResponse},
        404: {"description": "Объект не найден", "model": ApiErrorResponse},
    },
)
async def edit_team(
    id: int,
    data: TeamUpdateSchema,
    current_user: JWTResult = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    admin_only(current_user)

    stmt = select(TeamModel).where(TeamModel.id == id)

    team = await db.execute(stmt)
    team = team.scalar_one_or_none()
    if team is None:
        raise HTTPException(
            status_code=404, detail={"code": "NOT_FOUND", "message": "Team not found"}
        )

    team.name = data.name

    await db.commit()
    await db.refresh(team)

    return TeamOutSmallSchema.model_validate(team)


@router.delete(
    "/{id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Delete approver team",
    description=("Удаление команды и связей\n- Доступно для ADMIN"),
    responses={
        401: {"description": "Пользователь не авторизован", "model": ApiErrorResponse},
        403: {"description": "Недостаточно прав", "model": ApiErrorResponse},
        404: {"description": "Объект не найден", "model": ApiErrorResponse},
    },
)
async def delete_team(
    id: int,
    current_user: JWTResult = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    admin_only(current_user)

    team = await db.scalar(select(TeamModel).where(TeamModel.id == id).with_for_update())
    if team is None:
        raise HTTPException(
            status_code=404, detail={"code": "NOT_FOUND", "message": "Team not found"}
        )

    experimenter_ids = await db.scalars(
        select(ApprovalGroupsModel.experimenterId).where(ApprovalGroupsModel.teamId == id)
    )
    experimenter_ids = list(experimenter_ids)

    if experimenter_ids:
        await db.execute(
            update(ExperimentModel)
            .where(
                ExperimentModel.creatorId.in_(experimenter_ids),
                ExperimentModel.status == Status.REVIEW,
            )
            .values(status=Status.DRAFT, approverComment=SYSTEM_REVIEW_RESET_COMMENT)
        )

    await db.execute(delete(MembersModel).where(MembersModel.teamId == id))
    await db.execute(delete(ApprovalGroupsModel).where(ApprovalGroupsModel.teamId == id))
    await db.execute(delete(TeamModel).where(TeamModel.id == id))

    await db.commit()
    return


@router.post(
    "/members/add",
    status_code=status.HTTP_200_OK,
    response_model=MembersBatchResultSchema,
    summary="Add members",
    description=(
        "Добавление участников в команду\n"
        "- Доступно для ADMIN\n"
        "- Все эксперименты с закрепленной командой в качестве approver group отправляются в статус DRAFT для повторного ревью"
    ),
    responses={
        400: {"description": "Невалидный JSON", "model": ApiErrorResponse},
        401: {"description": "Пользователь не авторизован", "model": ApiErrorResponse},
        403: {"description": "Недостаточно прав", "model": ApiErrorResponse},
        404: {"description": "Объект не найден", "model": ApiErrorResponse},
        409: {"description": "Конфликт. Ресурс уже существует", "model": ApiErrorResponse},
    },
)
async def add_members_batch(
    data: AddDeleteMembersSchema,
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

    rows = await db.execute(
        select(UserModel.id, UserModel.role).where(UserModel.id.in_(data.membersId))
    )
    id_to_role = {uid: role for uid, role in rows.all()}

    items: list[MemberBatchItemResult] = []
    to_insert: list[dict] = []

    # валидируем каждого
    for uid in data.membersId:
        role = id_to_role.get(uid)
        if role is None:
            items.append(MemberBatchItemResult(memberId=uid, status="error", code="USER_NOT_FOUND"))
            continue
        if role not in ("APPROVER", "ADMIN"):
            items.append(
                MemberBatchItemResult(memberId=uid, status="error", code="NOT_APPROVER_OR_ADMIN")
            )
            continue
        to_insert.append({"teamId": data.teamId, "userId": uid})

    if not to_insert:
        return MembersBatchResultSchema(items=items)

    # bulk insert + ON CONFLICT DO NOTHING
    stmt = (
        pg_insert(MembersModel)
        .values(to_insert)
        .on_conflict_do_nothing(index_elements=["teamId", "userId"])
        .returning(MembersModel.userId)
    )
    res = await db.execute(stmt)
    inserted_user_ids = set(res.scalars().all())

    valid_ids = [row["userId"] for row in to_insert]
    for uid in valid_ids:
        if uid in inserted_user_ids:
            items.append(MemberBatchItemResult(memberId=uid, status="success"))
        else:
            items.append(
                MemberBatchItemResult(
                    memberId=uid, status="error", code="MEMBERSHIP_ALREADY_EXISTS"
                )
            )

    if inserted_user_ids:
        experimenter_ids = await db.scalars(
            select(ApprovalGroupsModel.experimenterId).where(
                ApprovalGroupsModel.teamId == data.teamId
            )
        )
        experimenter_ids = list(set(experimenter_ids.all()))

        if experimenter_ids:
            await db.execute(
                update(ExperimentModel)
                .where(
                    ExperimentModel.creatorId.in_(experimenter_ids),
                    ExperimentModel.status == Status.REVIEW,
                )
                .values(status=Status.DRAFT, approverComment=SYSTEM_REVIEW_RESET_COMMENT)
            )

    await db.commit()
    return MembersBatchResultSchema(items=items)


@router.post(
    "/members/delete",
    status_code=status.HTTP_200_OK,
    response_model=MembersBatchResultSchema,
    summary="Delete member",
    description=(
        "Удаление участника команды\n"
        "- Доступно для ADMIN\n"
        "- Все эксперименты с командой закрепленной в качестве approver group отправляются в статус DRAFT для повторного ревью"
    ),
    responses={
        400: {"description": "Невалидный JSON", "model": ApiErrorResponse},
        401: {"description": "Пользователь не авторизован", "model": ApiErrorResponse},
        403: {"description": "Недостаточно прав", "model": ApiErrorResponse},
        404: {"description": "Объект не найден", "model": ApiErrorResponse},
        409: {"description": "Конфликт. Ресурс уже существует", "model": ApiErrorResponse},
    },
)
async def delete_members_batch(
    data: AddDeleteMembersSchema,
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

    current_member_ids = await db.scalars(
        select(MembersModel.userId).where(MembersModel.teamId == data.teamId)
    )
    current_member_ids = set(current_member_ids.all())

    requested_ids = list(dict.fromkeys(data.membersId))  # дедуп входа, сохраняя порядок
    in_team = [uid for uid in requested_ids if uid in current_member_ids]
    not_in_team = [uid for uid in requested_ids if uid not in current_member_ids]

    items: list[MemberBatchItemResult] = [
        MemberBatchItemResult(memberId=uid, status="error", code="MEMBERSHIP_NOT_FOUND")
        for uid in not_in_team
    ]

    if not in_team:
        return MembersBatchResultSchema(items=items)

    # защита после удаления размер команды >= max(threshold) среди approval_groups этой команды
    team_size = len(current_member_ids)

    max_threshold = await db.scalar(
        select(func.max(ApprovalGroupsModel.approvalThreshold)).where(
            ApprovalGroupsModel.teamId == data.teamId
        )
    )
    max_threshold = max_threshold or 0

    remaining = team_size - len(in_team)
    if max_threshold and remaining < max_threshold:
        items.extend(
            MemberBatchItemResult(memberId=uid, status="error", code="THRESHOLD_WOULD_BREAK")
            for uid in in_team
        )
        return MembersBatchResultSchema(items=items)

    # удаляем
    await db.execute(
        delete(MembersModel).where(
            MembersModel.teamId == data.teamId, MembersModel.userId.in_(in_team)
        )
    )

    experimenter_ids = await db.scalars(
        select(ApprovalGroupsModel.experimenterId).where(ApprovalGroupsModel.teamId == data.teamId)
    )
    experimenter_ids = list(set(experimenter_ids.all()))

    if experimenter_ids:
        await db.execute(
            update(ExperimentModel)
            .where(
                ExperimentModel.creatorId.in_(experimenter_ids),
                ExperimentModel.status == Status.REVIEW,  # замени на свой enum/строку
            )
            .values(
                status=Status.DRAFT,  # замени на свой enum/строку
                reviewComment=SYSTEM_REVIEW_RESET_COMMENT,  # убери/замени если нет поля
            )
        )

    await db.commit()

    items.extend(MemberBatchItemResult(memberId=uid, status="success") for uid in in_team)
    return MembersBatchResultSchema(items=items)
