from core.authorization import hash_password
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from models.models import (
    UserModel,
    FeatureFlagModel,
    MetricsCatalogueModel,
    ExperimentMetricModel,
    EventCatalogueModel,
    TeamModel,
    MembersModel,
    ApprovalGroupsModel,
    ExperimentModel,
    OptionModel,
    GuardRailModel,
)


async def create_seed_data(db: AsyncSession) -> None:
    exists = await db.scalar(select(UserModel.id).where(UserModel.email == "user@example.com"))
    if exists:
        return
    pw = hash_password("123321123")
    experimenter = UserModel(
        email="user@example.com",
        hashedPassword=pw,
        login="experimenter",
        role="EXPERIMENTER",
    )
    db.add(experimenter)

    pw = hash_password("TheHardestWorker2026")
    approver1 = UserModel(
        email="app1@example.com",
        hashedPassword=pw,
        login="BOB",
        role="APPROVER",
    )

    db.add(approver1)

    pw = hash_password("notTheHardestWorker2026")
    approver2 = UserModel(
        email="app2@example.com",
        hashedPassword=pw,
        login="steve",
        role="APPROVER",
    )

    db.add(approver2)

    await db.flush()

    flag1 = FeatureFlagModel(
        key="NewColorButton",
        defaultValue="blue",
        type="string",
        description="New Feature Flag",
        creatorId=experimenter.id,
    )

    flag2 = FeatureFlagModel(
        key="NewPreview",
        defaultValue="old",
        type="string",
        description="New Preview",
        creatorId=experimenter.id,
    )

    flag3 = FeatureFlagModel(
        key="NewLife",
        defaultValue="life",
        type="string",
        description="New Life",
        creatorId=experimenter.id,
    )

    flag4 = FeatureFlagModel(
        key="New",
        defaultValue="just new",
        type="string",
        description="New",
        creatorId=experimenter.id,
    )

    metric1 = MetricsCatalogueModel(
        key="conversion",
        aggregation={
            "inputs": {
                "exp": {"agg": "COUNT", "eventKey": "EXPOSURE"},
                "buy": {"agg": "COUNT", "eventKey": "BUY"},
            },
            "expr": "buy/exp",
        },
    )

    metric2 = MetricsCatalogueModel(
        key="error",
        aggregation={
            "inputs": {
                "exp": {"agg": "COUNT", "eventKey": "EXPOSURE"},
                "error": {"agg": "COUNT", "eventKey": "ERROR"},
            },
            "expr": "error/exp",
        },
    )

    exposure = EventCatalogueModel(
        key="EXPOSURE",
        description="Exposure",
        category="EXPOSURE",
        requiresExposure=False,
        status="ACTIVE",
    )

    buy = EventCatalogueModel(
        key="BUY", description="buy", category="CONVERSION", requiresExposure=True, status="ACTIVE"
    )

    error = EventCatalogueModel(
        key="ERROR",
        description="ERROR OMG",
        category="ERROR",
        requiresExposure=False,
        status="ACTIVE",
    )

    db.add(flag1)
    db.add(flag2)
    db.add(flag3)
    db.add(flag4)
    db.add(metric1)
    db.add(metric2)
    db.add(exposure)
    db.add(buy)
    db.add(error)

    team = TeamModel(
        name="Team 1",
    )

    db.add(team)

    await db.flush()

    member1 = MembersModel(
        teamId=team.id,
        userId=approver1.id,
    )

    member2 = MembersModel(
        teamId=team.id,
        userId=approver2.id,
    )

    approver_group = ApprovalGroupsModel(
        experimenterId=experimenter.id, teamId=team.id, approvalThreshold=1
    )

    db.add(member1)
    db.add(member2)
    db.add(approver_group)

    experiment1 = ExperimentModel(
        name="Pink Button",
        hypothesis="Pink Button will raise our conversion",
        creatorId=experimenter.id,
        flagId=flag1.id,
        status="APPROVED",
        version=1,
        traffic=0.8,
        targetRule="age >= 18",
        priority=5,
        domain="screen",
    )

    experiment2 = ExperimentModel(
        name="Pink Preview",
        hypothesis="Pink preview will raise our conversion",
        creatorId=experimenter.id,
        flagId=flag2.id,
        status="APPROVED",
        version=1,
        traffic=0.8,
        targetRule="age >= 18",
        priority=6,
        domain="screen",
    )

    experiment3 = ExperimentModel(
        name="Pink Life",
        hypothesis="Pink life",
        creatorId=experimenter.id,
        flagId=flag3.id,
        status="APPROVED",
        version=1,
        traffic=0.8,
        targetRule="age >= 18",
        priority=3,
        domain="home",
    )

    experiment4 = ExperimentModel(
        name="Pink",
        hypothesis="Pink",
        creatorId=experimenter.id,
        flagId=flag4.id,
        status="APPROVED",
        version=1,
        traffic=0.8,
        targetRule="age >= 18",
        priority=4,
        domain="menu",
    )

    db.add(experiment1)
    db.add(experiment2)
    db.add(experiment3)
    db.add(experiment4)

    await db.flush()

    option_a_1 = OptionModel(
        experimentId=experiment1.id, key="Blue", weight=0.4, value="blue", isControl=True
    )

    option_b_1 = OptionModel(
        experimentId=experiment1.id, key="Pink", weight=0.4, value="pink", isControl=False
    )

    exp_1_metric = ExperimentMetricModel(
        metricId=metric1.id, experimentId=experiment1.id, role="TARGET"
    )

    exp_1_guard = GuardRailModel(
        metricId=metric2.id,
        experimentId=experiment1.id,
        threshold=0.4,
        comparison=">",
        windowMinutes=1,
        action="ROLLBACK",
    )

    option_a_2 = OptionModel(
        experimentId=experiment2.id, key="old", weight=0.4, value="old", isControl=True
    )

    option_b_2 = OptionModel(
        experimentId=experiment2.id, key="pink", weight=0.4, value="pink", isControl=False
    )

    exp_2_metric = ExperimentMetricModel(
        metricId=metric1.id, experimentId=experiment2.id, role="TARGET"
    )

    exp_2_guard = GuardRailModel(
        metricId=metric2.id,
        experimentId=experiment2.id,
        threshold=0.4,
        comparison=">",
        windowMinutes=1,
        action="ROLLBACK",
    )

    option_a_3 = OptionModel(
        experimentId=experiment3.id, key="old", weight=0.4, value="blue", isControl=True
    )

    option_b_3 = OptionModel(
        experimentId=experiment3.id, key="pink", weight=0.4, value="pink", isControl=False
    )

    exp_3_metric = ExperimentMetricModel(
        metricId=metric1.id, experimentId=experiment3.id, role="TARGET"
    )

    exp_3_guard = GuardRailModel(
        metricId=metric2.id,
        experimentId=experiment3.id,
        threshold=0.4,
        comparison=">",
        windowMinutes=1,
        action="ROLLBACK",
    )

    option_a_4 = OptionModel(
        experimentId=experiment4.id, key="old", weight=0.4, value="help", isControl=True
    )

    option_b_4 = OptionModel(
        experimentId=experiment4.id, key="pink", weight=0.4, value="pink", isControl=False
    )

    exp_4_metric = ExperimentMetricModel(
        metricId=metric1.id, experimentId=experiment4.id, role="TARGET"
    )

    exp_4_guard = GuardRailModel(
        metricId=metric2.id,
        experimentId=experiment4.id,
        threshold=0.4,
        comparison=">",
        windowMinutes=1,
        action="ROLLBACK",
    )

    db.add(option_a_1)
    db.add(option_b_1)
    db.add(exp_1_metric)
    db.add(exp_1_guard)
    db.add(option_a_2)
    db.add(option_b_2)
    db.add(exp_2_metric)
    db.add(exp_2_guard)
    db.add(option_a_3)
    db.add(option_b_3)
    db.add(exp_3_metric)
    db.add(exp_3_guard)
    db.add(option_a_4)
    db.add(option_b_4)
    db.add(exp_4_metric)
    db.add(exp_4_guard)

    await db.commit()
