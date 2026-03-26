from fastapi import HTTPException

from api.schemas.users import Role


def admin_only(user):
    if user.role != Role.ADMIN:
        raise HTTPException(status_code=403)


def admin_experimenter_only(user):
    if user.role != Role.ADMIN and user.role != Role.EXPERIMENTER:
        raise HTTPException(status_code=403)


def user_not_allowed(user):
    if user.role == Role.USER:
        raise HTTPException(status_code=403)


def running_experiments_not_allowed(status):
    if status:
        raise HTTPException(
            status_code=409,
            detail={
                "code": "FLAG_IN_RUNNING_EXPERIMENT",
                "message": "Has running or paused experiments",
            },
        )


def only_archived_experiments(status):
    if status:
        raise HTTPException(
            status_code=409,
            detail={
                "code": "METRIC_IN_ACTIVE_EXPERIMENT",
                "message": "Has non archived experiments",
            },
        )


def experimenter_only(user):
    if user.role != Role.EXPERIMENTER:
        raise HTTPException(status_code=403)


def approver_only(user):
    if user.role != Role.APPROVER:
        raise HTTPException(status_code=403)


def admin_approver_only(user):
    if user.role != Role.ADMIN and user.role != Role.APPROVER:
        raise HTTPException(status_code=403)
