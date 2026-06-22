"""
筛选模块 - 按目录、标签、影响等级、审阅状态、差异类型筛选
"""
from typing import List, Dict, Optional
from .db import Database


def filter_differences(db: Database,
                       new_version_id: int,
                       old_version_id: Optional[int] = None,
                       directory: Optional[str] = None,
                       tags: Optional[List[str]] = None,
                       impact_level: Optional[str] = None,
                       review_status: Optional[str] = None,
                       diff_type: Optional[str] = None) -> List[Dict]:
    return db.filter_diffs(
        new_version_id=new_version_id,
        old_version_id=old_version_id,
        directory=directory,
        tags=tags,
        impact_level=impact_level,
        review_status=review_status,
        diff_type=diff_type
    )
