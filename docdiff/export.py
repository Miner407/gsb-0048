"""
导出模块 - 导出 Markdown / CSV / JSON 三种格式报告
"""
import json
import csv
import os
from io import StringIO
from typing import List, Dict, Any, Optional


DIFF_TYPE_LABELS = {
    "added": "新增",
    "deleted": "删除",
    "moved": "移动",
    "modified": "改写",
    "level_changed": "标题层级变化"
}

IMPACT_LABELS = {
    "critical": "严重",
    "high": "高",
    "medium": "中",
    "low": "低"
}

STATUS_LABELS = {
    "pending": "待审阅",
    "reviewing": "审阅中",
    "approved": "已通过",
    "rejected": "已拒绝",
    "resolved": "已解决"
}


def _fmt(v, default="-"):
    if v is None or v == "":
        return default
    return str(v)


def _md_escape(text: str) -> str:
    return (text.replace("\\", "\\\\")
                .replace("|", "\\|")
                .replace("\n", "<br>")
                .replace("`", "\\`"))


def export_markdown(diffs: List[Dict], output_path: Optional[str] = None,
                    old_version: str = "", new_version: str = "") -> str:
    by_type: Dict[str, List[Dict]] = {}
    for d in diffs:
        t = d["diff_type"]
        by_type.setdefault(t, []).append(d)

    lines = []
    lines.append(f"# 文档差异审阅报告")
    lines.append("")
    if old_version or new_version:
        lines.append(f"- 旧版本：{_fmt(old_version)}")
        lines.append(f"- 新版本：{_fmt(new_version)}")
        lines.append("")
    lines.append(f"**总差异数：{len(diffs)}**")
    lines.append("")
    summary_rows = []
    for t in ["added", "deleted", "moved", "modified", "level_changed"]:
        c = len(by_type.get(t, []))
        summary_rows.append(f"- {DIFF_TYPE_LABELS.get(t, t)}：{c}")
    lines.extend(summary_rows)
    lines.append("")

    for t in ["added", "deleted", "moved", "modified", "level_changed"]:
        items = by_type.get(t, [])
        if not items:
            continue
        lines.append(f"## {DIFF_TYPE_LABELS.get(t, t)}（{len(items)}）")
        lines.append("")
        lines.append("| # | 文件 | 章节 | 影响 | 状态 | 负责人 | 意见 |")
        lines.append("|---|------|------|------|------|--------|------|")
        for i, d in enumerate(items, 1):
            section = d.get("new_section_path") or d.get("old_section_path") or ""
            impact = IMPACT_LABELS.get(d.get("impact_level", ""), _fmt(d.get("impact_level")))
            status = STATUS_LABELS.get(d.get("review_status", ""), _fmt(d.get("review_status")))
            lines.append(
                f"| {i} | {_md_escape(_fmt(d.get('file_path', '')))} "
                f"| {_md_escape(_fmt(section))} "
                f"| {impact} | {status} "
                f"| {_md_escape(_fmt(d.get('assignee', '')))} "
                f"| {_md_escape(_fmt(d.get('comment', '')))} |"
            )
        lines.append("")
        # 详细内容
        lines.append("### 详细内容")
        lines.append("")
        for i, d in enumerate(items, 1):
            lines.append(f"#### [{i}] {_fmt(d.get('file_path', ''))}")
            lines.append("")
            if d.get("old_content"):
                lines.append("**旧内容：**")
                lines.append("")
                lines.append("```text")
                lines.append(d["old_content"])
                lines.append("```")
                lines.append("")
            if d.get("new_content"):
                lines.append("**新内容：**")
                lines.append("")
                lines.append("```text")
                lines.append(d["new_content"])
                lines.append("```")
                lines.append("")
            if d.get("diff_type") == "moved":
                lines.append(
                    f"- 旧位置：`{_fmt(d.get('old_section_path', ''))} #{_fmt(d.get('old_paragraph_number', ''))}`"
                )
                lines.append(
                    f"- 新位置：`{_fmt(d.get('new_section_path', ''))} #{_fmt(d.get('new_paragraph_number', ''))}`"
                )
                lines.append("")
            if d.get("diff_type") == "level_changed":
                lines.append(
                    f"- 旧层级：H{_fmt(d.get('old_heading_level', ''))}"
                )
                lines.append(
                    f"- 新层级：H{_fmt(d.get('new_heading_level', ''))}"
                )
                lines.append("")
    content = "\n".join(lines)
    if output_path:
        with open(output_path, "w", encoding="utf-8") as f:
            f.write(content)
    return content


def export_csv(diffs: List[Dict], output_path: Optional[str] = None) -> str:
    headers = [
        "diff_id", "diff_type", "diff_type_cn",
        "file_path",
        "old_section_path", "new_section_path",
        "old_heading_level", "new_heading_level",
        "old_paragraph_number", "new_paragraph_number",
        "old_content", "new_content",
        "impact_level", "impact_cn",
        "review_status", "status_cn",
        "assignee", "comment"
    ]
    buf = StringIO()
    writer = csv.writer(buf)
    writer.writerow(headers)
    for d in diffs:
        writer.writerow([
            d.get("id", ""),
            d.get("diff_type", ""),
            DIFF_TYPE_LABELS.get(d.get("diff_type", ""), ""),
            d.get("file_path", ""),
            d.get("old_section_path", ""),
            d.get("new_section_path", ""),
            d.get("old_heading_level", ""),
            d.get("new_heading_level", ""),
            d.get("old_paragraph_number", ""),
            d.get("new_paragraph_number", ""),
            d.get("old_content", ""),
            d.get("new_content", ""),
            d.get("impact_level", ""),
            IMPACT_LABELS.get(d.get("impact_level", ""), ""),
            d.get("review_status", ""),
            STATUS_LABELS.get(d.get("review_status", ""), ""),
            d.get("assignee", ""),
            d.get("comment", ""),
        ])
    content = buf.getvalue()
    if output_path:
        with open(output_path, "w", encoding="utf-8-sig", newline="") as f:
            f.write(content)
    return content


def export_json(diffs: List[Dict], output_path: Optional[str] = None,
                old_version: str = "", new_version: str = "") -> str:
    data = {
        "old_version": old_version,
        "new_version": new_version,
        "total": len(diffs),
        "summary": {},
        "diffs": diffs
    }
    for d in diffs:
        t = d["diff_type"]
        data["summary"][t] = data["summary"].get(t, 0) + 1
    content = json.dumps(data, ensure_ascii=False, indent=2)
    if output_path:
        with open(output_path, "w", encoding="utf-8") as f:
            f.write(content)
    return content
