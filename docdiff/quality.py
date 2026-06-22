"""
差异质量分析模块 - 多维度计算风险优先级，识别高风险差异
"""
from typing import List, Dict, Any, Optional
from .db import Database
from .review import VALID_REVIEW_STATUSES


RISK_LEVELS = {"critical", "high", "medium", "low"}
RISK_LABELS = {
    "critical": "严重风险",
    "high": "高风险",
    "medium": "中等风险",
    "low": "低风险"
}


DIFF_TYPE_WEIGHTS = {
    "deleted": 40,
    "modified": 30,
    "level_changed": 25,
    "added": 15,
    "moved": 10,
    "unchanged": 0
}


HIGH_RISK_DIRECTORIES = [
    "api/",
    "apireference/",
    "api_reference/",
    "deployment/",
    "deploy/",
    "production/",
    "prod/",
    "security/",
    "auth/",
    "database/",
    "db/"
]

MEDIUM_RISK_DIRECTORIES = [
    "guide/",
    "user_guide/",
    "tutorial/",
    "usage/",
    "config/",
    "configuration/"
]


def _get_directory_weight(file_path: str) -> int:
    fp_lower = file_path.lower()
    for d in HIGH_RISK_DIRECTORIES:
        if fp_lower.startswith(d) or "/" + d in fp_lower:
            return 30
    for d in MEDIUM_RISK_DIRECTORIES:
        if fp_lower.startswith(d) or "/" + d in fp_lower:
            return 15
    return 5


def _get_content_length_change_ratio(old_content: Optional[str],
                                     new_content: Optional[str]) -> float:
    old_len = len(old_content) if old_content else 0
    new_len = len(new_content) if new_content else 0

    if old_len == 0 and new_len == 0:
        return 0.0
    if old_len == 0:
        return 1.0
    if new_len == 0:
        return 1.0

    ratio = abs(new_len - old_len) / max(old_len, new_len)
    return min(ratio, 1.0)


def _is_cross_file_move(diff: Dict) -> bool:
    if diff.get("diff_type") != "moved":
        return False
    old_section = diff.get("old_section_path") or ""
    new_section = diff.get("new_section_path") or ""
    if not old_section or not new_section:
        return False
    old_file = old_section.split("#")[0] if "#" in old_section else old_section
    new_file = new_section.split("#")[0] if "#" in new_section else new_section
    return old_file != new_file


def _get_level_change_weight(old_level: Optional[int],
                             new_level: Optional[int]) -> int:
    if old_level is None or new_level is None:
        return 0
    if old_level <= 0 or new_level <= 0:
        return 0
    return abs(old_level - new_level) * 5


def _calculate_risk_score(diff: Dict) -> Dict[str, Any]:
    diff_type = diff.get("diff_type", "unknown")
    file_path = diff.get("file_path", "")
    old_content = diff.get("old_content")
    new_content = diff.get("new_content")
    old_level = diff.get("old_heading_level")
    new_level = diff.get("new_heading_level")
    assignee = diff.get("assignee")

    type_weight = DIFF_TYPE_WEIGHTS.get(diff_type, 5)
    directory_weight = _get_directory_weight(file_path)
    content_length_ratio = _get_content_length_change_ratio(old_content, new_content)
    length_change_weight = int(content_length_ratio * 20)
    cross_file_move = _is_cross_file_move(diff)
    cross_file_weight = 15 if cross_file_move else 0
    level_change_weight = _get_level_change_weight(old_level, new_level)
    no_assignee_weight = 10 if (not assignee or not assignee.strip()) else 0

    total_score = (
        type_weight
        + directory_weight
        + length_change_weight
        + cross_file_weight
        + level_change_weight
        + no_assignee_weight
    )

    if total_score >= 80:
        risk_level = "critical"
    elif total_score >= 55:
        risk_level = "high"
    elif total_score >= 30:
        risk_level = "medium"
    else:
        risk_level = "low"

    return {
        "risk_score": total_score,
        "risk_level": risk_level,
        "content_length_change_ratio": content_length_ratio,
        "is_cross_file_move": 1 if cross_file_move else 0,
        "has_no_assignee": 1 if (not assignee or not assignee.strip()) else 0,
        "directory_weight": directory_weight,
        "type_weight": type_weight,
        "level_change_weight": level_change_weight
    }


def analyze_diff_quality(db: Database, diff_id: int) -> Dict[str, Any]:
    diff = db.get_diff_by_id(diff_id)
    if not diff:
        raise ValueError(f"差异项不存在: {diff_id}")

    result = _calculate_risk_score(diff)
    db.upsert_quality(diff_id, **result)
    return result


def analyze_all_quality(db: Database, new_version_id: int,
                        old_version_id: Optional[int] = None) -> List[Dict[str, Any]]:
    diffs = db.get_diffs(new_version_id=new_version_id, old_version_id=old_version_id)
    results = []
    for diff in diffs:
        result = _calculate_risk_score(diff)
        db.upsert_quality(diff["id"], **result)
        result["diff_id"] = diff["id"]
        result["file_path"] = diff.get("file_path", "")
        result["diff_type"] = diff.get("diff_type", "")
        results.append(result)
    return results


def get_high_risk_diffs(db: Database,
                        new_version_id: Optional[int] = None,
                        old_version_id: Optional[int] = None,
                        batch_id: Optional[int] = None,
                        directory: Optional[str] = None,
                        risk_level: Optional[str] = None,
                        no_assignee: bool = False,
                        min_risk_score: int = 55) -> List[Dict]:
    if risk_level is None:
        risk_level = "high"

    quality_list = db.list_quality(
        new_version_id=new_version_id,
        old_version_id=old_version_id,
        batch_id=batch_id,
        directory=directory,
        risk_level=risk_level,
        no_assignee=no_assignee
    )

    return [q for q in quality_list if q.get("risk_score", 0) >= min_risk_score]


def get_quality_summary(db: Database,
                        new_version_id: Optional[int] = None,
                        old_version_id: Optional[int] = None,
                        batch_id: Optional[int] = None) -> Dict[str, Any]:
    quality_list = db.list_quality(
        new_version_id=new_version_id,
        old_version_id=old_version_id,
        batch_id=batch_id
    )

    summary = {
        "total": len(quality_list),
        "by_risk_level": {
            "critical": 0,
            "high": 0,
            "medium": 0,
            "low": 0
        },
        "by_directory": {},
        "cross_file_moves": 0,
        "no_assignee": 0,
        "avg_risk_score": 0.0
    }

    total_score = 0
    for q in quality_list:
        level = q.get("risk_level", "low")
        summary["by_risk_level"][level] = summary["by_risk_level"].get(level, 0) + 1

        fp = q.get("file_path", "")
        if "/" in fp:
            dir_name = fp.split("/")[0] + "/"
        else:
            dir_name = "root/"
        summary["by_directory"][dir_name] = summary["by_directory"].get(dir_name, 0) + 1

        if q.get("is_cross_file_move"):
            summary["cross_file_moves"] += 1

        if q.get("has_no_assignee"):
            summary["no_assignee"] += 1

        total_score += q.get("risk_score", 0)

    if summary["total"] > 0:
        summary["avg_risk_score"] = total_score / summary["total"]

    summary["high_risk_count"] = (
        summary["by_risk_level"]["critical"] + summary["by_risk_level"]["high"]
    )

    return summary
