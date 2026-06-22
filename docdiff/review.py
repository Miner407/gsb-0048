"""
审阅管理模块 - 标记差异项的影响等级、负责人、审阅状态、处理意见
"""
from typing import List, Dict, Optional
from .db import Database


VALID_IMPACT_LEVELS = {"critical", "high", "medium", "low"}
VALID_REVIEW_STATUSES = {"pending", "reviewing", "approved", "rejected", "resolved"}


def validate_impact_level(level: str):
    if level not in VALID_IMPACT_LEVELS:
        raise ValueError(
            f"无效影响等级: {level}. 可选值: {sorted(VALID_IMPACT_LEVELS)}"
        )


def validate_review_status(status: str):
    if status not in VALID_REVIEW_STATUSES:
        raise ValueError(
            f"无效审阅状态: {status}. 可选值: {sorted(VALID_REVIEW_STATUSES)}"
        )


def update_review(db: Database, diff_id: int,
                  impact_level: Optional[str] = None,
                  assignee: Optional[str] = None,
                  review_status: Optional[str] = None,
                  comment: Optional[str] = None):
    if impact_level is not None:
        validate_impact_level(impact_level)
    if review_status is not None:
        validate_review_status(review_status)
    diff = db.get_diff_by_id(diff_id)
    if not diff:
        raise ValueError(f"差异项不存在: diff_id={diff_id}")
    db.upsert_review(
        diff_id=diff_id,
        impact_level=impact_level,
        assignee=assignee,
        review_status=review_status,
        comment=comment
    )


def batch_update_reviews(db: Database, diff_ids: List[int],
                         impact_level: Optional[str] = None,
                         assignee: Optional[str] = None,
                         review_status: Optional[str] = None,
                         comment: Optional[str] = None):
    for did in diff_ids:
        update_review(db, did, impact_level, assignee, review_status, comment)
