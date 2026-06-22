"""
审阅批次管理模块 - 创建批次、分配差异项、跟踪进度
"""
from typing import List, Dict, Any, Optional
from .db import Database
from .filter import filter_differences


VALID_BATCH_STATUSES = {"active", "paused", "completed", "archived"}


def validate_batch_status(status: str):
    if status not in VALID_BATCH_STATUSES:
        raise ValueError(
            f"无效批次状态: {status}. 可选值: {sorted(VALID_BATCH_STATUSES)}"
        )


def create_batch(db: Database, name: str, new_version_id: int, owner: str,
                 old_version_id: Optional[int] = None,
                 deadline: Optional[str] = None,
                 target_completion_rate: float = 1.0,
                 status: str = "active",
                 description: str = "") -> int:
    validate_batch_status(status)
    if not name.strip():
        raise ValueError("批次名称不能为空")
    if not owner.strip():
        raise ValueError("负责人不能为空")
    if target_completion_rate < 0 or target_completion_rate > 1:
        raise ValueError("目标完成率必须在 0 到 1 之间")

    existing = db.get_batch_by_name(name)
    if existing:
        raise ValueError(f"批次名称已存在: {name}")

    new_version = db.get_version(new_version_id)
    if not new_version:
        raise ValueError(f"新版本不存在: {new_version_id}")

    if old_version_id is not None:
        old_version = db.get_version(old_version_id)
        if not old_version:
            raise ValueError(f"旧版本不存在: {old_version_id}")

    return db.create_batch(
        name=name,
        new_version_id=new_version_id,
        owner=owner,
        old_version_id=old_version_id,
        deadline=deadline,
        target_completion_rate=target_completion_rate,
        status=status,
        description=description
    )


def assign_diffs_to_batch(db: Database, batch_id: int, diff_ids: List[int]) -> int:
    batch = db.get_batch(batch_id)
    if not batch:
        raise ValueError(f"批次不存在: {batch_id}")

    count = 0
    for diff_id in diff_ids:
        diff = db.get_diff_by_id(diff_id)
        if not diff:
            raise ValueError(f"差异项不存在: {diff_id}")
        if (diff["new_version_id"] != batch["new_version_id"]
                or diff.get("old_version_id") != batch.get("old_version_id")):
            raise ValueError(
                f"差异项 {diff_id} 的版本与批次不匹配: "
                f"批次版本 old={batch.get('old_version_id')} new={batch['new_version_id']}, "
                f"差异版本 old={diff.get('old_version_id')} new={diff['new_version_id']}"
            )
        db.assign_diff_to_batch(batch_id, diff_id)
        count += 1
    return count


def assign_diffs_by_directory(db: Database, batch_id: int, directory: str,
                              new_version_id: int,
                              old_version_id: Optional[int] = None) -> int:
    batch = db.get_batch(batch_id)
    if not batch:
        raise ValueError(f"批次不存在: {batch_id}")

    diffs = filter_differences(
        db, new_version_id=new_version_id, old_version_id=old_version_id,
        directory=directory
    )
    diff_ids = [d["id"] for d in diffs]
    return assign_diffs_to_batch(db, batch_id, diff_ids)


def unassign_diffs_from_batch(db: Database, batch_id: int, diff_ids: List[int]) -> int:
    batch = db.get_batch(batch_id)
    if not batch:
        raise ValueError(f"批次不存在: {batch_id}")

    count = 0
    for diff_id in diff_ids:
        db.unassign_diff_from_batch(batch_id, diff_id)
        count += 1
    return count


def get_batch_progress(db: Database, batch_id: int) -> Dict[str, Any]:
    batch = db.get_batch(batch_id)
    if not batch:
        raise ValueError(f"批次不存在: {batch_id}")

    stats = db.get_batch_stats(batch_id)
    target_rate = batch.get("target_completion_rate", 1.0)
    current_rate = stats.get("completion_rate", 0.0)

    return {
        "batch_id": batch_id,
        "batch_name": batch["name"],
        "target_completion_rate": target_rate,
        "current_completion_rate": current_rate,
        "is_target_achieved": current_rate >= target_rate,
        "total": stats["total"],
        "pending": stats["pending"],
        "reviewing": stats["reviewing"],
        "approved": stats["approved"],
        "rejected": stats["rejected"],
        "resolved": stats["resolved"],
        "completed_count": stats["approved"] + stats["resolved"],
        "by_type": stats["by_type"],
        "by_assignee": stats["by_assignee"]
    }


def list_batches(db: Database) -> List[Dict]:
    return db.list_batches()


def get_batch_detail(db: Database, batch_id: int) -> Dict[str, Any]:
    batch = db.get_batch(batch_id)
    if not batch:
        raise ValueError(f"批次不存在: {batch_id}")

    diffs = db.get_batch_diffs(batch_id)
    stats = get_batch_progress(db, batch_id)

    return {
        "batch": batch,
        "diffs": diffs,
        "progress": stats
    }
