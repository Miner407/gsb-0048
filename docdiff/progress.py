"""
审阅进度报告模块 - 生成 Markdown / CSV / JSON 格式的进度报告
"""
import json
import csv
import os
from io import StringIO
from typing import List, Dict, Any, Optional
from .db import Database
from .batch import get_batch_progress
from .quality import get_high_risk_diffs, RISK_LABELS
from .export import DIFF_TYPE_LABELS, IMPACT_LABELS, STATUS_LABELS, _fmt, _md_escape


def _get_batch_high_risk_diffs(db: Database, batch_id: int) -> List[Dict]:
    return get_high_risk_diffs(db, batch_id=batch_id, min_risk_score=55)


def generate_progress_report(db: Database, batch_id: int) -> Dict[str, Any]:
    batch = db.get_batch(batch_id)
    if not batch:
        raise ValueError(f"批次不存在: {batch_id}")

    progress = get_batch_progress(db, batch_id)
    high_risk_diffs = _get_batch_high_risk_diffs(db, batch_id)

    assignee_workload = []
    for assignee, count in progress["by_assignee"].items():
        assignee_diffs = [
            d for d in db.get_batch_diffs(batch_id)
            if (d.get("assignee") or "未分配") == assignee
        ]
        status_counts = {}
        for d in assignee_diffs:
            status = d.get("review_status") or "pending"
            status_counts[status] = status_counts.get(status, 0) + 1
        completed = status_counts.get("approved", 0) + status_counts.get("resolved", 0)
        assignee_workload.append({
            "assignee": assignee,
            "total": count,
            "pending": status_counts.get("pending", 0),
            "reviewing": status_counts.get("reviewing", 0),
            "approved": status_counts.get("approved", 0),
            "rejected": status_counts.get("rejected", 0),
            "resolved": status_counts.get("resolved", 0),
            "completed": completed,
            "completion_rate": completed / count if count > 0 else 0.0
        })

    report = {
        "batch_info": {
            "id": batch["id"],
            "name": batch["name"],
            "description": batch.get("description", ""),
            "owner": batch["owner"],
            "deadline": batch.get("deadline", ""),
            "status": batch.get("status", "active"),
            "old_version_id": batch.get("old_version_id"),
            "old_version_name": batch.get("old_version_name", ""),
            "new_version_id": batch["new_version_id"],
            "new_version_name": batch.get("new_version_name", ""),
            "target_completion_rate": batch.get("target_completion_rate", 1.0),
            "created_at": batch.get("created_at", ""),
            "updated_at": batch.get("updated_at", "")
        },
        "progress": {
            "total": progress["total"],
            "pending": progress["pending"],
            "reviewing": progress["reviewing"],
            "approved": progress["approved"],
            "rejected": progress["rejected"],
            "resolved": progress["resolved"],
            "completed_count": progress["completed_count"],
            "current_completion_rate": progress["current_completion_rate"],
            "is_target_achieved": progress["is_target_achieved"]
        },
        "by_type": progress["by_type"],
        "assignee_workload": assignee_workload,
        "high_risk_diffs": [
            {
                "diff_id": d["id"],
                "diff_type": d["diff_type"],
                "diff_type_cn": DIFF_TYPE_LABELS.get(d["diff_type"], d["diff_type"]),
                "file_path": d.get("file_path", ""),
                "section_path": d.get("new_section_path") or d.get("old_section_path") or "",
                "risk_score": d.get("risk_score", 0),
                "risk_level": d.get("risk_level", "low"),
                "risk_level_cn": RISK_LABELS.get(d.get("risk_level", "low"), d.get("risk_level", "low")),
                "impact_level": d.get("impact_level", ""),
                "impact_cn": IMPACT_LABELS.get(d.get("impact_level", ""), d.get("impact_level", "")),
                "review_status": d.get("review_status", "pending"),
                "status_cn": STATUS_LABELS.get(d.get("review_status", "pending"), d.get("review_status", "pending")),
                "assignee": d.get("assignee", ""),
                "content_summary": (d.get("new_content") or d.get("old_content") or "")[:100]
            }
            for d in high_risk_diffs
        ]
    }

    return report


def generate_overall_progress_report(db: Database) -> Dict[str, Any]:
    batches = db.list_batches()
    batch_reports = []
    total_diffs = 0
    total_completed = 0
    total_high_risk = 0

    for batch in batches:
        try:
            report = generate_progress_report(db, batch["id"])
            batch_reports.append(report)
            total_diffs += report["progress"]["total"]
            total_completed += report["progress"]["completed_count"]
            total_high_risk += len(report["high_risk_diffs"])
        except Exception:
            continue

    overall = {
        "total_batches": len(batch_reports),
        "total_diffs": total_diffs,
        "total_completed": total_completed,
        "total_high_risk": total_high_risk,
        "overall_completion_rate": total_completed / total_diffs if total_diffs > 0 else 0.0,
        "batches": batch_reports
    }

    return overall


def export_progress_markdown(report: Dict[str, Any], output_path: Optional[str] = None) -> str:
    lines = []
    batch_info = report["batch_info"]
    progress = report["progress"]

    lines.append(f"# 审阅进度报告")
    lines.append("")
    lines.append(f"## 批次基础信息")
    lines.append("")
    lines.append(f"- **批次名称**：{_md_escape(_fmt(batch_info['name']))}")
    lines.append(f"- **批次ID**：{_fmt(batch_info['id'])}")
    lines.append(f"- **批次状态**：{_fmt(batch_info['status'])}")
    lines.append(f"- **负责人**：{_md_escape(_fmt(batch_info['owner']))}")
    lines.append(f"- **截止日期**：{_fmt(batch_info.get('deadline', '-'))}")
    lines.append(f"- **旧版本**：{_md_escape(_fmt(batch_info.get('old_version_name', '-')))}")
    lines.append(f"- **新版本**：{_md_escape(_fmt(batch_info.get('new_version_name', '-')))}")
    lines.append(f"- **目标完成率**：{_fmt(batch_info.get('target_completion_rate', 1.0) * 100)}%")
    lines.append(f"- **创建时间**：{_fmt(batch_info.get('created_at', '-'))}")
    if batch_info.get('description'):
        lines.append(f"- **描述**：{_md_escape(_fmt(batch_info['description']))}")
    lines.append("")

    lines.append(f"## 审阅进度统计")
    lines.append("")
    lines.append(f"| 指标 | 数量 | 占比 |")
    lines.append("|------|------|------|")
    total = progress["total"]
    for key in ["total", "pending", "reviewing", "approved", "rejected", "resolved"]:
        label = STATUS_LABELS.get(key, key) if key != "total" else "总计"
        count = progress[key]
        ratio = (count / total * 100) if total > 0 else 0
        lines.append(f"| {label} | {count} | {ratio:.1f}% |")
    lines.append("")

    target_rate = batch_info.get("target_completion_rate", 1.0) * 100
    current_rate = progress["current_completion_rate"] * 100
    achieved = "[OK] 已达成" if progress["is_target_achieved"] else "[!] 未达成"
    lines.append(f"**当前完成率**：{current_rate:.1f}% / 目标 {target_rate:.1f}% - {achieved}")
    lines.append("")

    lines.append(f"## 按差异类型统计")
    lines.append("")
    lines.append("| 类型 | 数量 |")
    lines.append("|------|------|")
    for dtype, count in sorted(report["by_type"].items(), key=lambda x: -x[1]):
        label = DIFF_TYPE_LABELS.get(dtype, dtype)
        lines.append(f"| {label} | {count} |")
    lines.append("")

    lines.append(f"## 负责人工作量统计")
    lines.append("")
    lines.append("| 负责人 | 总计 | 待审阅 | 审阅中 | 已通过 | 已退回 | 已解决 | 完成率 |")
    lines.append("|--------|------|--------|--------|--------|--------|--------|--------|")
    for item in report["assignee_workload"]:
        lines.append(
            f"| {_md_escape(_fmt(item['assignee']))} "
            f"| {item['total']} "
            f"| {item['pending']} "
            f"| {item['reviewing']} "
            f"| {item['approved']} "
            f"| {item['rejected']} "
            f"| {item['resolved']} "
            f"| {item['completion_rate'] * 100:.1f}% |"
        )
    lines.append("")

    lines.append(f"## 高风险差异清单（共 {len(report['high_risk_diffs'])} 条）")
    lines.append("")
    if report["high_risk_diffs"]:
        lines.append("| # | 差异ID | 风险等级 | 类型 | 文件 | 章节 | 状态 | 负责人 |")
        lines.append("|---|--------|----------|------|------|------|------|--------|")
        for i, d in enumerate(report["high_risk_diffs"], 1):
            lines.append(
                f"| {i} "
                f"| {d['diff_id']} "
                f"| {_md_escape(_fmt(d['risk_level_cn']))} "
                f"| {_md_escape(_fmt(d['diff_type_cn']))} "
                f"| {_md_escape(_fmt(d['file_path']))} "
                f"| {_md_escape(_fmt(d['section_path']))} "
                f"| {_md_escape(_fmt(d['status_cn']))} "
                f"| {_md_escape(_fmt(d['assignee'] or '-'))} |"
            )
        lines.append("")

        lines.append("### 高风险差异详情")
        lines.append("")
        for i, d in enumerate(report["high_risk_diffs"], 1):
            lines.append(f"#### [{i}] 差异 #{d['diff_id']} - {_md_escape(_fmt(d['risk_level_cn']))}")
            lines.append("")
            lines.append(f"- **类型**：{_md_escape(_fmt(d['diff_type_cn']))}")
            lines.append(f"- **风险评分**：{d['risk_score']}")
            lines.append(f"- **文件**：{_md_escape(_fmt(d['file_path']))}")
            lines.append(f"- **章节**：{_md_escape(_fmt(d['section_path']))}")
            lines.append(f"- **状态**：{_md_escape(_fmt(d['status_cn']))}")
            lines.append(f"- **负责人**：{_md_escape(_fmt(d['assignee'] or '-'))}")
            if d.get('content_summary'):
                lines.append(f"- **内容摘要**：{_md_escape(_fmt(d['content_summary']))}")
            lines.append("")
    else:
        lines.append("_暂无高风险差异_")
        lines.append("")

    content = "\n".join(lines)
    if output_path:
        with open(output_path, "w", encoding="utf-8") as f:
            f.write(content)
    return content


def export_progress_csv(report: Dict[str, Any], output_path: Optional[str] = None) -> str:
    buf = StringIO()
    writer = csv.writer(buf)

    batch_info = report["batch_info"]
    progress = report["progress"]

    writer.writerow(["=== 批次基础信息 ==="])
    writer.writerow(["字段", "值"])
    writer.writerow(["批次ID", batch_info["id"]])
    writer.writerow(["批次名称", batch_info["name"]])
    writer.writerow(["批次状态", batch_info["status"]])
    writer.writerow(["负责人", batch_info["owner"]])
    writer.writerow(["截止日期", batch_info.get("deadline", "")])
    writer.writerow(["旧版本", batch_info.get("old_version_name", "")])
    writer.writerow(["新版本", batch_info.get("new_version_name", "")])
    writer.writerow(["目标完成率", batch_info.get("target_completion_rate", 1.0)])
    writer.writerow(["创建时间", batch_info.get("created_at", "")])
    writer.writerow(["描述", batch_info.get("description", "")])
    writer.writerow([])

    writer.writerow(["=== 审阅进度统计 ==="])
    writer.writerow(["指标", "数量", "占比"])
    total = progress["total"]
    for key in ["total", "pending", "reviewing", "approved", "rejected", "resolved"]:
        label = STATUS_LABELS.get(key, key) if key != "total" else "总计"
        count = progress[key]
        ratio = (count / total * 100) if total > 0 else 0
        writer.writerow([label, count, f"{ratio:.1f}%"])
    writer.writerow(["当前完成率", f"{progress['current_completion_rate'] * 100:.1f}%", ""])
    writer.writerow(["目标完成率", f"{batch_info.get('target_completion_rate', 1.0) * 100:.1f}%", ""])
    writer.writerow(["是否达成目标", "是" if progress["is_target_achieved"] else "否", ""])
    writer.writerow([])

    writer.writerow(["=== 按差异类型统计 ==="])
    writer.writerow(["类型", "数量"])
    for dtype, count in sorted(report["by_type"].items(), key=lambda x: -x[1]):
        label = DIFF_TYPE_LABELS.get(dtype, dtype)
        writer.writerow([label, count])
    writer.writerow([])

    writer.writerow(["=== 负责人工作量统计 ==="])
    writer.writerow(["负责人", "总计", "待审阅", "审阅中", "已通过", "已退回", "已解决", "完成率"])
    for item in report["assignee_workload"]:
        writer.writerow([
            item["assignee"],
            item["total"],
            item["pending"],
            item["reviewing"],
            item["approved"],
            item["rejected"],
            item["resolved"],
            f"{item['completion_rate'] * 100:.1f}%"
        ])
    writer.writerow([])

    writer.writerow(["=== 高风险差异清单 ==="])
    writer.writerow([
        "序号", "差异ID", "风险等级", "风险评分", "类型", "类型(中文)",
        "文件", "章节", "状态", "状态(中文)", "负责人", "内容摘要"
    ])
    for i, d in enumerate(report["high_risk_diffs"], 1):
        writer.writerow([
            i,
            d["diff_id"],
            d["risk_level"],
            d["risk_score"],
            d["diff_type"],
            d["diff_type_cn"],
            d["file_path"],
            d["section_path"],
            d["review_status"],
            d["status_cn"],
            d.get("assignee", ""),
            d.get("content_summary", "")
        ])

    content = buf.getvalue()
    if output_path:
        with open(output_path, "w", encoding="utf-8-sig", newline="") as f:
            f.write(content)
    return content


def export_progress_json(report: Dict[str, Any], output_path: Optional[str] = None) -> str:
    content = json.dumps(report, ensure_ascii=False, indent=2)
    if output_path:
        with open(output_path, "w", encoding="utf-8") as f:
            f.write(content)
    return content
