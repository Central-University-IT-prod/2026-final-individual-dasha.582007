from __future__ import annotations

from datetime import datetime
from typing import Any

import sqlalchemy
from sqlalchemy import Float, ForeignKey, Index, UniqueConstraint, func
from sqlalchemy.dialects.postgresql import JSONB, TSVECTOR
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship
from sqlalchemy.types import Boolean, DateTime, Integer, String


class Base(DeclarativeBase):
    pass


class UserModel(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)

    email: Mapped[str] = mapped_column(String(254), unique=True, nullable=False)
    login: Mapped[str] = mapped_column(
        String(100), nullable=False
    )  # удобно для имен в команде например

    hashedPassword: Mapped[str] = mapped_column(String, nullable=False)

    role: Mapped[str] = mapped_column(String, nullable=False)
    isActive: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)

    createdAt: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updatedAt: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
        onupdate=func.now(),
    )

    featureFlags = relationship("FeatureFlagModel", back_populates="creator")
    experiments = relationship("ExperimentModel", back_populates="creator")
    memberships = relationship("MembersModel", back_populates="user")
    actions = relationship("ActionsModel", back_populates="approver")
    approvalGroups = relationship("ApprovalGroupsModel", back_populates="experimenter")


class FeatureFlagModel(Base):
    __tablename__ = "feature_flags"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    isActive: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    key: Mapped[str] = mapped_column(String(254), nullable=False, unique=True)
    defaultValue: Mapped[Any] = mapped_column(JSONB, nullable=False)
    type: Mapped[str] = mapped_column(String, nullable=False)
    description: Mapped[str] = mapped_column(String(1000), nullable=False)
    meta: Mapped[Any] = mapped_column(JSONB, nullable=True)
    creatorId: Mapped[int] = mapped_column(ForeignKey("users.id"), nullable=False)

    createdAt: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )

    creator = relationship("UserModel", back_populates="featureFlags")
    experiments = relationship("ExperimentModel", back_populates="flag")


class ExperimentModel(Base):
    __tablename__ = "experiments"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    isActive: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="true")
    name: Mapped[str] = mapped_column(String(254), nullable=False)

    hypothesis: Mapped[str] = mapped_column(String(2000), nullable=False)
    startAt: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=True)
    endAt: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=True)

    creatorId: Mapped[int] = mapped_column(ForeignKey("users.id"), nullable=False)
    flagId: Mapped[int] = mapped_column(ForeignKey("feature_flags.id"), nullable=False)

    status: Mapped[str] = mapped_column(String, nullable=False)
    approverComment: Mapped[str] = mapped_column(String(2000), nullable=True, default=None)

    version: Mapped[int] = mapped_column(Integer, nullable=False)
    traffic: Mapped[float] = mapped_column(Float, nullable=False)
    targetRule: Mapped[str] = mapped_column(String(1000), nullable=True)
    priority: Mapped[int] = mapped_column(Integer, nullable=False, default=100)
    domain: Mapped[str] = mapped_column(String(254), nullable=False)

    outcome: Mapped[str] = mapped_column(String, nullable=True)
    results: Mapped[Any] = mapped_column(JSONB, nullable=True)

    creator = relationship("UserModel", back_populates="experiments")
    flag = relationship("FeatureFlagModel", back_populates="experiments")

    options = relationship(
        "OptionModel",
        back_populates="experiment",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )

    metrics = relationship(
        "ExperimentMetricModel",
        back_populates="experiment",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )

    guardrails = relationship(
        "GuardRailModel",
        back_populates="experiment",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )

    actions = relationship("ActionsModel", back_populates="experiment")


class OptionModel(Base):
    __tablename__ = "options"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    experimentId: Mapped[int] = mapped_column(
        ForeignKey("experiments.id", ondelete="CASCADE"), nullable=False
    )

    key: Mapped[str] = mapped_column(String(254), nullable=False)
    weight: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    value: Mapped[Any] = mapped_column(JSONB, nullable=False)
    isControl: Mapped[bool] = mapped_column(Boolean, nullable=False)

    experiment = relationship("ExperimentModel", back_populates="options", passive_deletes=True)


class MetricsCatalogueModel(Base):
    __tablename__ = "metrics_catalogue"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    key: Mapped[str] = mapped_column(String(254), nullable=False, unique=True)
    aggregation: Mapped[dict] = mapped_column(JSONB, nullable=False)
    isActive: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True, server_default="true"
    )

    experiments = relationship("ExperimentMetricModel", back_populates="metric")
    guardRails = relationship("GuardRailModel", back_populates="metric")


class ExperimentMetricModel(Base):
    __tablename__ = "experiment_metrics"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)

    metricId: Mapped[int] = mapped_column(ForeignKey("metrics_catalogue.id"), nullable=False)

    experimentId: Mapped[int] = mapped_column(
        ForeignKey("experiments.id", ondelete="CASCADE"), nullable=False
    )

    role: Mapped[str] = mapped_column(String, nullable=False)
    value: Mapped[float] = mapped_column(Float, nullable=True)

    experiment = relationship("ExperimentModel", back_populates="metrics", passive_deletes=True)

    metric = relationship("MetricsCatalogueModel", back_populates="experiments")


class GuardRailModel(Base):
    __tablename__ = "guard_rails"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)

    metricId: Mapped[int] = mapped_column(ForeignKey("metrics_catalogue.id"), nullable=False)

    experimentId: Mapped[int] = mapped_column(
        ForeignKey("experiments.id", ondelete="CASCADE"), nullable=False
    )

    threshold: Mapped[float] = mapped_column(Float, nullable=False)
    comparison: Mapped[str] = mapped_column(String, nullable=False)
    windowMinutes: Mapped[int] = mapped_column(Integer, nullable=False, default=10)
    action: Mapped[str] = mapped_column(String, nullable=False)

    metric = relationship("MetricsCatalogueModel", back_populates="guardRails")
    experiment = relationship("ExperimentModel", back_populates="guardrails", passive_deletes=True)


class GuardRailTriggerModel(Base):
    __tablename__ = "guardrail_triggers"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)

    guardRailId: Mapped[int] = mapped_column(ForeignKey("guard_rails.id"), nullable=False)

    expId: Mapped[int] = mapped_column(Integer, nullable=False)
    expVersion: Mapped[int] = mapped_column(Integer, nullable=False)

    metricKey: Mapped[str] = mapped_column(String(254), nullable=False)

    comparison: Mapped[str] = mapped_column(String, nullable=False)
    threshold: Mapped[float] = mapped_column(Float, nullable=False)
    windowMinutes: Mapped[int] = mapped_column(Integer, nullable=False)
    action: Mapped[str] = mapped_column(String, nullable=False)

    actualValue: Mapped[float] = mapped_column(Float, nullable=False)

    context: Mapped[dict] = mapped_column(JSONB, nullable=True)

    triggeredAt: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )

    guardrail = relationship("GuardRailModel")

    __table_args__ = (
        Index("ix_gr_triggers_exp", "expId", "expVersion"),
        Index("ix_gr_triggers_guardrail", "guardRailId", "triggeredAt"),
        Index("ix_gr_triggers_metric_time", "metricKey", "triggeredAt"),
    )


class TeamModel(Base):
    __tablename__ = "teams"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String, nullable=False, unique=True)

    memberships = relationship("MembersModel", back_populates="team")
    approvalGroups = relationship("ApprovalGroupsModel", back_populates="team")


class MembersModel(Base):
    __tablename__ = "members"
    __table_args__ = (sqlalchemy.UniqueConstraint("teamId", "userId", name="uq_members_team_user"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)

    teamId: Mapped[int] = mapped_column(ForeignKey("teams.id"), nullable=False)
    userId: Mapped[int] = mapped_column(ForeignKey("users.id"), nullable=False)

    team = relationship("TeamModel", back_populates="memberships")
    user = relationship("UserModel", back_populates="memberships")


class ApprovalGroupsModel(Base):
    __tablename__ = "approval_groups"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)

    experimenterId: Mapped[int] = mapped_column(ForeignKey("users.id"), nullable=False, unique=True)
    teamId: Mapped[int] = mapped_column(ForeignKey("teams.id"), nullable=False)

    approvalThreshold: Mapped[int] = mapped_column(Integer, nullable=False)

    experimenter = relationship("UserModel", back_populates="approvalGroups")
    team = relationship("TeamModel", back_populates="approvalGroups")


class ActionsModel(Base):
    __tablename__ = "actions"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)

    approverId: Mapped[int] = mapped_column(ForeignKey("users.id"), nullable=False)
    expId: Mapped[int] = mapped_column(ForeignKey("experiments.id"), nullable=False)
    version: Mapped[int] = mapped_column(Integer, nullable=False)

    status: Mapped[str] = mapped_column(String, nullable=False)
    comment: Mapped[str] = mapped_column(String, nullable=True)

    experiment = relationship("ExperimentModel", back_populates="actions")
    approver = relationship("UserModel", back_populates="actions")

    __table_args__ = (
        # один аппрувер может оставить только одно действие на конкретную версию эксперимента
        UniqueConstraint("expId", "approverId", "version", name="uq_action_exp_approver_version"),
        Index("ix_action_expId", "expId"),
        Index("ix_action_approverId", "approverId"),
    )


class DecisionsModel(Base):
    __tablename__ = "decisions"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)

    userId: Mapped[str] = mapped_column(String, nullable=False)
    expId: Mapped[int] = mapped_column(Integer, nullable=False)
    version: Mapped[int] = mapped_column(Integer, nullable=False)
    conflict: Mapped[list] = mapped_column(JSONB, nullable=True)
    optionId: Mapped[int] = mapped_column(Integer, nullable=False)
    value: Mapped[Any] = mapped_column(JSONB, nullable=True)
    exposedAt: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class EventCatalogueModel(Base):
    __tablename__ = "event_catalogue"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)

    key: Mapped[str] = mapped_column(String(254), unique=True, nullable=False)
    description: Mapped[str] = mapped_column(String(1000), nullable=False)
    category: Mapped[str] = mapped_column(String, nullable=True)
    requiresExposure: Mapped[bool] = mapped_column(Boolean, nullable=False)
    requiredFields: Mapped[list] = mapped_column(JSONB, nullable=True)

    status: Mapped[str] = mapped_column(String, nullable=False)


class EventsModel(Base):
    __tablename__ = "events"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)

    eventId: Mapped[str] = mapped_column(String, nullable=False, unique=True)
    decisionId: Mapped[int] = mapped_column(ForeignKey("decisions.id"), nullable=False)
    eventKey: Mapped[str] = mapped_column(ForeignKey("event_catalogue.key"), nullable=False)
    expId: Mapped[int] = mapped_column(Integer, nullable=False)
    expVersion: Mapped[int] = mapped_column(Integer, nullable=False)
    optionId: Mapped[int] = mapped_column(Integer, nullable=False)
    props: Mapped[dict] = mapped_column(JSONB, nullable=True)
    isAttributed: Mapped[bool] = mapped_column(Boolean, nullable=False)

    occurredAt: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)

    __table_args__ = (
        Index("ix_events_exp_ver_time", "expId", "expVersion", "occurredAt"),
        Index(
            "ix_events_exp_ver_key_time",
            "expId",
            "expVersion",
            "eventKey",
            "occurredAt",
        ),
        Index("ix_events_decision", "decisionId"),
    )


class ExperimentHistoryModel(Base):
    __tablename__ = "experiment_history"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    isActive: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="true")

    expId: Mapped[int] = mapped_column(Integer, nullable=False)
    version: Mapped[int] = mapped_column(Integer, nullable=False)
    name: Mapped[str] = mapped_column(String, nullable=False)
    hypothesis: Mapped[str] = mapped_column(String, nullable=False)
    creatorId: Mapped[int] = mapped_column(Integer, nullable=False)
    flagId: Mapped[int] = mapped_column(Integer, nullable=False)
    status: Mapped[str] = mapped_column(String, nullable=False)
    config: Mapped[dict] = mapped_column(JSONB, nullable=False)

    createdAt: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=True, server_default=func.now()
    )


class ExperimentLibraryModel(Base):
    __tablename__ = "experiment_library"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    isActive: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="true")

    expId: Mapped[int] = mapped_column(Integer, nullable=False)
    version: Mapped[int] = mapped_column(Integer, nullable=False)
    name: Mapped[str] = mapped_column(String, nullable=False)
    hypothesis: Mapped[str] = mapped_column(String, nullable=False)
    summary: Mapped[str] = mapped_column(String, nullable=True)

    creatorId: Mapped[int] = mapped_column(Integer, nullable=False)
    flagKey: Mapped[str] = mapped_column(String, nullable=False)
    outcome: Mapped[str] = mapped_column(String, nullable=False)
    targetMetricId: Mapped[int] = mapped_column(Integer, nullable=False)
    targetMetricValue: Mapped[float] = mapped_column(Float, nullable=False)
    guardRailTriggered: Mapped[bool] = mapped_column(Boolean, nullable=False)
    triggeredMetrics: Mapped[list] = mapped_column(JSONB, nullable=True)
    tags: Mapped[list] = mapped_column(JSONB, nullable=True)
    platforms: Mapped[list] = mapped_column(JSONB, nullable=True)
    countries: Mapped[list] = mapped_column(JSONB, nullable=True)
    targetRule: Mapped[str] = mapped_column(String, nullable=True)
    domain: Mapped[str] = mapped_column(String, nullable=False)
    links: Mapped[dict] = mapped_column(JSONB, nullable=True)

    config: Mapped[dict] = mapped_column(JSONB, nullable=False)
    completedAt: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=True)

    searchVector: Mapped[object] = mapped_column(TSVECTOR, nullable=True)

    __table_args__ = (
        UniqueConstraint("expId", "version", name="uq_experiment_library_expid_version"),
        # быстрые фильтры
        Index("ix_lib_flagKey", "flagKey"),
        Index("ix_lib_creatorId", "creatorId"),
        Index("ix_lib_outcome", "outcome"),
        Index("ix_lib_targetMetricId", "targetMetricId"),
        Index("ix_lib_completedAt", "completedAt"),
        # частые запросы фильтр + сортировка по времени
        Index("ix_lib_flagKey_completedAt", "flagKey", "completedAt"),
        Index("ix_lib_creator_completedAt", "creatorId", "completedAt"),
        Index("ix_lib_metric_completedAt", "targetMetricId", "completedAt"),
        Index("ix_lib_domain", "domain"),
        Index("ix_lib_domain_completedAt", "domain", "completedAt"),
        # фильтр по наличию элемента в country/platform/tag
        Index("ix_lib_tags_gin", "tags", postgresql_using="gin"),
        Index("ix_lib_platforms_gin", "platforms", postgresql_using="gin"),
        Index("ix_lib_countries_gin", "countries", postgresql_using="gin"),
        # tsvector
        Index("ix_experiment_library_search_gin", "searchVector", postgresql_using="gin"),
    )


class LibraryHistoryModel(Base):
    __tablename__ = "library_history"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    libId: Mapped[int] = mapped_column(Integer, nullable=False)
    editorId: Mapped[int] = mapped_column(Integer, nullable=False)
    editedAt: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    reason: Mapped[str] = mapped_column(String, nullable=True)
