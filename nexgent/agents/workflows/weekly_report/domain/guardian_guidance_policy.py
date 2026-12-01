"""Deterministic guardian action guides selected from verified report statuses."""

from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Literal

from ax_contracts import WardWeeklyMetrics

from .activity_policy import ActivityAssessment, assess_activity
from .device_reception_policy import (
    DeviceReceptionKind,
    DeviceReceptionStatus,
    assess_device_reception,
)
from .environment_policy import EnvironmentStatus, assess_environment
from .risk_score_policy import RiskScoreStatus, assess_risk_score
from .sleep_policy import assess_sleep

GuideType = Literal[
    "guide_sleep",
    "guide_activity",
    "guide_env",
    "guide_device_power",
    "guide_device_pos",
    "guide_device_no_data",
    "guide_stable",
]
GuideStatus = Literal["GOOD", "RISK", "CAUTION"]


@dataclass(frozen=True, slots=True)
class GuardianGuide:
    guide_type: GuideType
    source: str
    status: GuideStatus
    variant: int
    condition_label: str
    title: str
    description: str
    tag: str
    template_id: str | None


def build_guardian_guides(metrics: WardWeeklyMetrics) -> list[GuardianGuide]:
    """Return at most three approved guides in product-priority order."""

    reception = assess_device_reception(metrics.current)
    environment = assess_environment(metrics)
    sleep = assess_sleep(metrics.current.sleep, metrics.previous.sleep)
    return select_guardian_guides(
        sleep_status=sleep.status if sleep else None,
        activity=assess_activity(metrics),
        environment_status=environment.status,
        environment_variant=environment.variant,
        reception_status=reception.status,
        reception_kind=reception.kind,
        risk_score_status=assess_risk_score(metrics.current.risk_score_avg).status,
        risk_detected_count=metrics.current.risk_detected_count,
    )


def select_guardian_guides(
    *,
    activity: ActivityAssessment,
    environment_status: EnvironmentStatus,
    environment_variant: int | None,
    reception_status: DeviceReceptionStatus,
    reception_kind: DeviceReceptionKind,
    risk_score_status: RiskScoreStatus,
    risk_detected_count: int,
    sleep_status: str | None = None,
) -> list[GuardianGuide]:
    """Select approved cards from assessed conditions, including historical reports."""
    guides: list[GuardianGuide] = []
    if reception_kind == "device_no_data":
        guides.append(_GUIDES[("guide_device_no_data", "device_data", 1)])
    elif reception_status == "CAUTION" and reception_kind == "device_power":
        guides.append(_GUIDES[("guide_device_power", "device_data", 1)])
    elif reception_status == "CAUTION" and reception_kind == "device_position":
        guides.append(_GUIDES[("guide_device_pos", "device_data", 1)])

    if sleep_status in {"CAUTION", "RISK"}:
        variant = 2 if sleep_status == "RISK" else 1
        guides.append(_GUIDES[("guide_sleep", "sleep", variant)])

    if activity.movement.status == "RISK" and activity.movement.trend == "decrease":
        variant = 1
        guides.append(_GUIDES[("guide_activity", "movement_count", variant)])
    elif (
        activity.movement.status == "CAUTION" and activity.movement.trend == "increase"
    ):
        guides.append(_GUIDES[("guide_activity", "movement_count", 2)])
    if (
        activity.remote_control.status == "RISK"
        and activity.remote_control.trend == "decrease"
    ):
        guides.append(_GUIDES[("guide_activity", "remote_control_count", 4)])
    elif (
        activity.remote_control.status == "CAUTION"
        and activity.remote_control.trend == "increase"
    ):
        guides.append(_GUIDES[("guide_activity", "remote_control_count", 5)])

    if environment_variant is not None and (
        environment_status in {"CAUTION", "RISK"}
        and environment_variant in {1, 2, 3, 4}
        or environment_status == "RISK"
        and environment_variant in {5, 6, 7, 8}
    ):
        environment_guide = _GUIDES[("guide_env", "environment", environment_variant)]
        guides.append(replace(environment_guide, status=environment_status))

    report_area_statuses = (
        activity.movement.status,
        activity.remote_control.status,
        environment_status,
        reception_status,
    )
    if (
        not guides
        and risk_score_status == "GOOD"
        and not any(status in {"CAUTION", "RISK"} for status in report_area_statuses)
        and risk_detected_count == 0
    ):
        guides.append(_GUIDES[("guide_stable", "overall", 1)])

    return guides[:3]


_GUIDES: dict[tuple[GuideType, str, int], GuardianGuide] = {
    ("guide_sleep", "sleep", 1): GuardianGuide(
        "guide_sleep", "sleep", "CAUTION", 1, "수면 변화", "수면 패턴이 달라졌어요",
        "수면 시간이 평소와 조금 달라졌어요.", "생활 확인하기", "GUI_SLEEP_01",
    ),
    ("guide_sleep", "sleep", 2): GuardianGuide(
        "guide_sleep", "sleep", "RISK", 2, "수면 변화", "수면 패턴에 큰 변화가 있어요",
        "수면 시간이 평소와 크게 달라졌어요.", "안부 전화하기", "GUI_SLEEP_02",
    ),
    ("guide_activity", "movement_count", 1): GuardianGuide(
        guide_type="guide_activity",
        source="movement_count",
        status="RISK",
        variant=1,
        condition_label="활동 감소",
        title="활동이 줄었어요",
        description="활동이 평소보다 많이 줄어든 모습이에요.",
        tag="안부 전화하기",
        template_id="GUI_ACT_RISK_01",
    ),
    ("guide_activity", "movement_count", 2): GuardianGuide(
        guide_type="guide_activity",
        source="movement_count",
        status="CAUTION",
        variant=2,
        condition_label="활동 증가",
        title="활동이 늘었어요",
        description="활동이 평소보다 많이 늘어난 모습이에요.",
        tag="생활 확인하기",
        template_id="GUI_ACT_RISK_02",
    ),
    ("guide_activity", "remote_control_count", 4): GuardianGuide(
        guide_type="guide_activity",
        source="remote_control_count",
        status="RISK",
        variant=4,
        condition_label="생활 패턴 감소",
        title="생활 패턴이 줄었어요",
        description="TV 이용 등 일상적인 생활 패턴이 많이 줄었어요.",
        tag="안부 전화하기",
        template_id="GUI_ACT_RISK_03",
    ),
    ("guide_activity", "remote_control_count", 5): GuardianGuide(
        guide_type="guide_activity",
        source="remote_control_count",
        status="CAUTION",
        variant=5,
        condition_label="생활 패턴 증가",
        title="생활 패턴이 늘었어요",
        description="TV 이용 등 일상적인 생활 패턴이 많이 늘었어요.",
        tag="생활 확인하기",
        template_id="GUI_ACT_RISK_04",
    ),
    ("guide_env", "environment", 1): GuardianGuide(
        guide_type="guide_env",
        source="environment",
        status="CAUTION",
        variant=1,
        condition_label="더운 환경",
        title="더운 환경에서 지내셨어요",
        description="집 안이 조금 더운 날이 있었어요.",
        tag="환경 확인하기",
        template_id="GUI_ENV_CAUTION_01",
    ),
    ("guide_env", "environment", 2): GuardianGuide(
        guide_type="guide_env",
        source="environment",
        status="CAUTION",
        variant=2,
        condition_label="추운 환경",
        title="추운 환경에서 지내셨어요",
        description="집 안이 조금 추운 날이 있었어요.",
        tag="환경 확인하기",
        template_id="GUI_ENV_CAUTION_02",
    ),
    ("guide_env", "environment", 3): GuardianGuide(
        guide_type="guide_env",
        source="environment",
        status="CAUTION",
        variant=3,
        condition_label="습한 환경",
        title="습한 환경에서 지내셨어요",
        description="집 안이 습한 날이 있었어요.",
        tag="환경 확인하기",
        template_id="GUI_ENV_CAUTION_03",
    ),
    ("guide_env", "environment", 4): GuardianGuide(
        guide_type="guide_env",
        source="environment",
        status="CAUTION",
        variant=4,
        condition_label="건조한 환경",
        title="건조한 환경에서 지내셨어요",
        description="집 안이 건조한 날이 있었어요.",
        tag="환경 확인하기",
        template_id="GUI_ENV_CAUTION_04",
    ),
    ("guide_env", "environment", 5): GuardianGuide(
        guide_type="guide_env",
        source="environment",
        status="RISK",
        variant=5,
        condition_label="덥고 습한 환경",
        title="덥고 습한 환경에서 지내셨어요",
        description="덥고 습한 날이 여러 번 이어졌어요.",
        tag="환경 확인하기",
        template_id="GUI_ENV_RISK_05",
    ),
    ("guide_env", "environment", 6): GuardianGuide(
        guide_type="guide_env",
        source="environment",
        status="RISK",
        variant=6,
        condition_label="덥고 건조한 환경",
        title="덥고 건조한 환경에서 지내셨어요",
        description="덥고 건조한 날이 여러 번 이어졌어요.",
        tag="환경 확인하기",
        template_id="GUI_ENV_RISK_06",
    ),
    ("guide_env", "environment", 7): GuardianGuide(
        guide_type="guide_env",
        source="environment",
        status="RISK",
        variant=7,
        condition_label="춥고 습한 환경",
        title="춥고 습한 환경에서 지내셨어요",
        description="춥고 습한 날이 여러 번 이어졌어요.",
        tag="환경 확인하기",
        template_id="GUI_ENV_RISK_07",
    ),
    ("guide_env", "environment", 8): GuardianGuide(
        guide_type="guide_env",
        source="environment",
        status="RISK",
        variant=8,
        condition_label="춥고 건조한 환경",
        title="춥고 건조한 환경에서 지내셨어요",
        description="춥고 건조한 날이 여러 번 이어졌어요.",
        tag="환경 확인하기",
        template_id="GUI_ENV_RISK_08",
    ),
    ("guide_device_power", "device_data", 1): GuardianGuide(
        guide_type="guide_device_power",
        source="device_data",
        status="CAUTION",
        variant=1,
        condition_label="전원 확인",
        title="기기 전원 확인이 필요해요",
        description="생활 정보가 들어오지 않은 날이 있었어요.",
        tag="기기 확인하기",
        template_id="GUI_DEV_POWER_01",
    ),
    ("guide_device_pos", "device_data", 1): GuardianGuide(
        guide_type="guide_device_pos",
        source="device_data",
        status="CAUTION",
        variant=1,
        condition_label="위치 확인",
        title="기기 위치 확인이 필요해요",
        description="생활 정보가 적게 들어온 날이 있었어요.",
        tag="기기 확인하기",
        template_id="GUI_DEV_POS_01",
    ),
    ("guide_device_no_data", "device_data", 1): GuardianGuide(
        guide_type="guide_device_no_data",
        source="device_data",
        status="CAUTION",
        variant=1,
        condition_label="센서 자료 부족",
        title="기기 전원이 연결되어 있는지 확인해 주세요",
        description="지난 한 주 기기 데이터 수신이 확인되지 않았어요.",
        tag="기기 확인하기",
        template_id=None,
    ),
    ("guide_stable", "overall", 1): GuardianGuide(
        guide_type="guide_stable",
        source="overall",
        status="GOOD",
        variant=1,
        condition_label="상태 양호",
        title="평소와 비슷하게 지내셨어요",
        description="평소와 비슷한 생활 흐름이 이어지고 있어요.",
        tag="안부 전화하기",
        template_id="GUI_GOOD_01",
    ),
}
