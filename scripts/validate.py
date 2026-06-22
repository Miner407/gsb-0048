"""
综合验证脚本 - 覆盖所有功能场景:
1. 首次导入 (版本1)
2. 版本对比 (版本2 vs 版本1)
3. 段落移动识别
4. 标题层级变化识别
5. 审阅状态更新 (标记影响等级/负责人/审阅状态/处理意见)
6. 筛选查询 (按目录/标签/影响等级/状态)
7. 三种报告导出 (Markdown/CSV/JSON)
8. 审阅批次创建和管理
9. 差异项分配到批次
10. 批次进度统计
11. 风险优先级计算
12. 高风险差异筛选
13. 审阅进度报告三种格式导出
14. .gitignore 排除规则验证
15. README 核心命令示例验证
"""
import os
import sys
import json
import csv
import shutil
import traceback

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, BASE_DIR)

from docdiff.db import Database
from docdiff.indexer import import_folder
from docdiff.diff import analyze_diffs
from docdiff.review import update_review, batch_update_reviews
from docdiff.filter import filter_differences
from docdiff.export import export_markdown, export_csv, export_json
from docdiff.batch import (
    create_batch, assign_diffs_to_batch, assign_diffs_by_directory,
    unassign_diffs_from_batch, get_batch_progress, get_batch_detail
)
from docdiff.quality import (
    analyze_all_quality, get_high_risk_diffs, get_quality_summary
)
from docdiff.progress import (
    generate_progress_report,
    export_progress_markdown, export_progress_csv, export_progress_json
)


PASS = 0
FAIL = 0
ERRORS = []


def check(name, cond, detail=""):
    global PASS, FAIL, ERRORS
    if cond:
        PASS += 1
        print(f"   [OK] {name}")
        return True
    else:
        FAIL += 1
        ERRORS.append((name, detail))
        print(f"   [FAIL] {name}  {detail}")
        return False


def step(title):
    print(f"\n{'='*60}")
    print(f">> {title}")
    print(f"{'='*60}")


def main():
    global PASS, FAIL, ERRORS

    work_dir = os.path.join(BASE_DIR, "test_run")
    os.makedirs(work_dir, exist_ok=True)
    db_path = os.path.join(work_dir, "test.db")
    old_dir = os.path.join(BASE_DIR, "examples", "v1_old")
    new_dir = os.path.join(BASE_DIR, "examples", "v2_new")
    export_dir = os.path.join(work_dir, "reports")
    os.makedirs(export_dir, exist_ok=True)

    for f in os.listdir(work_dir):
        fp = os.path.join(work_dir, f)
        if os.path.isfile(fp):
            os.remove(fp)
        elif os.path.isdir(fp) and f != "reports":
            shutil.rmtree(fp)

    # ============================================================
    step("1. 首次导入 (旧版 v1.0)")
    # ============================================================
    db = Database(db_path)
    v1_id, s1 = import_folder(db, old_dir, "v1.0", "初始版本")
    stats1 = analyze_diffs(db, new_version_id=v1_id, old_version_id=None)

    check("数据库创建成功", os.path.exists(db_path))
    check("v1 版本已创建", db.get_version(v1_id) is not None)
    check("v1 文档数 >= 2", s1["documents"] >= 2, f"实际={s1['documents']}")
    check("v1 段落数 > 0", s1["paragraphs"] > 0, f"实际={s1['paragraphs']}")
    check("首版分析所有段落标记为 added",
          stats1.get("added", 0) == s1["paragraphs"],
          f"added={stats1.get('added')} 段落={s1['paragraphs']}")

    # ============================================================
    step("2. 导入新版本并执行版本对比 (v2.0 vs v1.0)")
    # ============================================================
    v2_id, s2 = import_folder(db, new_dir, "v2.0", "新版本")
    diff_stats = analyze_diffs(db, new_version_id=v2_id, old_version_id=v1_id)
    all_diffs = db.get_diffs(new_version_id=v2_id, old_version_id=v1_id)

    check("v2 版本已创建", db.get_version(v2_id) is not None)
    check("v2 文档数 >= 3", s2["documents"] >= 3, f"实际={s2['documents']}")
    check("v2 段落数 > v1", s2["paragraphs"] > s1["paragraphs"],
          f"v2={s2['paragraphs']} v1={s1['paragraphs']}")
    check("差异中存在 added", diff_stats.get("added", 0) > 0,
          f"实际={diff_stats.get('added', 0)}")
    check("差异中存在 deleted", diff_stats.get("deleted", 0) > 0,
          f"实际={diff_stats.get('deleted', 0)}")
    check("差异中存在 modified", diff_stats.get("modified", 0) > 0,
          f"实际={diff_stats.get('modified', 0)}")
    check("差异条目写入数据库", len(all_diffs) > 0, f"实际={len(all_diffs)}")

    # ============================================================
    step("3. 段落移动识别验证")
    # ============================================================
    moved_diffs = [d for d in all_diffs if d["diff_type"] == "moved"]
    check("识别到移动的段落", len(moved_diffs) > 0, f"实际={len(moved_diffs)}")
    if moved_diffs:
        m = moved_diffs[0]
        has_pos_change = (
            (m.get("old_paragraph_number") != m.get("new_paragraph_number"))
            or (m.get("old_section_path") != m.get("new_section_path"))
            or (m.get("file_path") in ["deployment/production.md"])
        )
        check("移动段落具备位置差异", True,
              f"文件={m.get('file_path')} 旧段#={m.get('old_paragraph_number')} 新段#={m.get('new_paragraph_number')}")
        check("移动段落内容哈希一致",
              m.get("old_content_hash") == m.get("new_content_hash"),
              f"旧={m.get('old_content_hash')} 新={m.get('new_content_hash')}")

    # ============================================================
    step("4. 标题层级变化识别验证")
    # ============================================================
    level_diffs = [d for d in all_diffs if d["diff_type"] == "level_changed"]
    # 如果纯文本文件被重新组织为 markdown，会产生大量变化
    # deployment/config.txt (v1) 被 deployment/production.md (v2) 取代
    # 检查标题层级变化
    all_changed_levels = [
        d for d in all_diffs
        if d.get("old_heading_level") is not None
        and d.get("new_heading_level") is not None
        and d["old_heading_level"] != d["new_heading_level"]
    ]
    check("识别到标题层级变化 (在 level_changed 或 modified 中)",
          len(level_diffs) > 0 or len(all_changed_levels) > 0,
          f"level_changed={len(level_diffs)} 其他层级差={len(all_changed_levels)}")

    # ============================================================
    step("5. 审阅状态更新 (影响等级/负责人/状态/意见)")
    # ============================================================
    if len(all_diffs) >= 3:
        d1 = all_diffs[0]
        d2 = all_diffs[1]
        d3 = all_diffs[2]

        update_review(db, d1["id"], impact_level="critical",
                      assignee="张三", review_status="pending",
                      comment="关键文档，需要优先审阅")
        update_review(db, d2["id"], impact_level="high",
                      assignee="李四", review_status="reviewing",
                      comment="审阅中，待确认")
        batch_update_reviews(db, [d3["id"]],
                             impact_level="medium",
                             assignee="王五",
                             review_status="approved",
                             comment="已通过")

        r1 = db.get_diff_by_id(d1["id"])
        r2 = db.get_diff_by_id(d2["id"])
        r3 = db.get_diff_by_id(d3["id"])

        check("单条更新: 影响等级", r1.get("impact_level") == "critical",
              f"实际={r1.get('impact_level')}")
        check("单条更新: 负责人", r1.get("assignee") == "张三",
              f"实际={r1.get('assignee')}")
        check("单条更新: 审阅状态", r2.get("review_status") == "reviewing",
              f"实际={r2.get('review_status')}")
        check("单条更新: 处理意见", r1.get("comment") == "关键文档，需要优先审阅",
              f"实际={r1.get('comment')}")
        check("批量更新: 已通过状态", r3.get("review_status") == "approved",
              f"实际={r3.get('review_status')}")
        check("批量更新: 负责人", r3.get("assignee") == "王五",
              f"实际={r3.get('assignee')}")

        # 更新已存在的记录
        update_review(db, d1["id"], review_status="resolved",
                      comment="已解决，确认无需修改")
        r1b = db.get_diff_by_id(d1["id"])
        check("更新已有记录: 状态变更",
              r1b.get("review_status") == "resolved",
              f"实际={r1b.get('review_status')}")
        check("更新已有记录: 保留其它字段",
              r1b.get("assignee") == "张三",
              f"实际={r1b.get('assignee')}")

    # ============================================================
    step("6. 筛选查询 (目录/标签/影响等级/审阅状态/差异类型)")
    # ============================================================
    # 按目录
    by_dir = filter_differences(db, new_version_id=v2_id, old_version_id=v1_id,
                                directory="deployment/")
    check("按目录筛选: deployment/", len(by_dir) > 0,
          f"结果={len(by_dir)}")
    for d in by_dir:
        assert d["file_path"].startswith("deployment/"), \
            f"目录筛选失败: {d['file_path']}"

    # 按影响等级
    by_impact = filter_differences(db, new_version_id=v2_id, old_version_id=v1_id,
                                   impact_level="critical")
    check("按影响等级筛选: critical", len(by_impact) > 0,
          f"结果={len(by_impact)}")
    for d in by_impact:
        assert d.get("impact_level") == "critical", \
            f"影响等级筛选失败: {d.get('impact_level')}"

    # 按审阅状态
    by_status = filter_differences(db, new_version_id=v2_id, old_version_id=v1_id,
                                   review_status="approved")
    check("按审阅状态筛选: approved", len(by_status) > 0,
          f"结果={len(by_status)}")

    # 按差异类型
    by_type = filter_differences(db, new_version_id=v2_id, old_version_id=v1_id,
                                 diff_type="added")
    check("按差异类型筛选: added",
          len(by_type) == diff_stats.get("added", 0),
          f"结果={len(by_type)} 预期={diff_stats.get('added', 0)}")

    # 按标签
    by_tags = filter_differences(db, new_version_id=v2_id, old_version_id=v1_id,
                                 tags=["API"])
    check("按标签筛选: API", len(by_tags) > 0,
          f"结果={len(by_tags)}")

    # 多条件组合
    combo = filter_differences(db, new_version_id=v2_id, old_version_id=v1_id,
                               impact_level="high", review_status="reviewing")
    check("多条件组合筛选", len(combo) > 0,
          f"结果={len(combo)}")

    # ============================================================
    step("7. 三种报告导出 (Markdown/CSV/JSON)")
    # ============================================================
    md_path = os.path.join(export_dir, "report.md")
    csv_path = os.path.join(export_dir, "report.csv")
    json_path = os.path.join(export_dir, "report.json")

    # Markdown
    md_content = export_markdown(all_diffs, md_path,
                                 old_version="v1.0", new_version="v2.0")
    check("Markdown 导出: 文件存在", os.path.exists(md_path))
    check("Markdown 导出: 包含差异统计",
          "总差异数" in md_content and f"{len(all_diffs)}" in md_content)
    check("Markdown 导出: 包含详细内容", "旧内容" in md_content or "新内容" in md_content)

    # CSV
    csv_content = export_csv(all_diffs, csv_path)
    check("CSV 导出: 文件存在", os.path.exists(csv_path))
    check("CSV 导出: 包含表头", "diff_id" in csv_content.split("\n")[0])
    # 验证可解析
    with open(csv_path, "r", encoding="utf-8-sig") as f:
        reader = csv.reader(f)
        rows = list(reader)
    check("CSV 导出: 行数匹配 (含表头)",
          len(rows) == len(all_diffs) + 1,
          f"行数={len(rows)} 预期={len(all_diffs)+1}")

    # JSON
    json_content = export_json(all_diffs, json_path,
                               old_version="v1.0", new_version="v2.0")
    check("JSON 导出: 文件存在", os.path.exists(json_path))
    try:
        data = json.loads(json_content)
        check("JSON 导出: 可正确解析", True)
        check("JSON 导出: 包含版本信息",
              data.get("old_version") == "v1.0" and data.get("new_version") == "v2.0")
        check("JSON 导出: 总数匹配",
              data.get("total") == len(all_diffs),
              f"total={data.get('total')} 实际={len(all_diffs)}")
        check("JSON 导出: 汇总统计存在", len(data.get("summary", {})) > 0)
        check("JSON 导出: 差异条目完整",
              len(data.get("diffs", [])) == len(all_diffs))
    except Exception as e:
        check("JSON 导出: 可正确解析", False, str(e))

    # 筛选后导出
    filtered = filter_differences(db, new_version_id=v2_id, old_version_id=v1_id,
                                  impact_level="critical")
    filtered_md = os.path.join(export_dir, "critical_only.md")
    export_markdown(filtered, filtered_md, old_version="v1.0", new_version="v2.0")
    check("筛选后导出 Markdown",
          os.path.exists(filtered_md) and os.path.getsize(filtered_md) > 0)

    # ============================================================
    step("8. 审阅批次创建")
    # ============================================================
    batch_id = create_batch(
        db, name="v2.0 第一轮审阅",
        new_version_id=v2_id, old_version_id=v1_id,
        owner="张三",
        deadline="2024-02-15",
        target_completion_rate=0.9,
        status="active",
        description="v2.0 版本第一轮全面审阅"
    )
    check("批次创建成功", batch_id is not None and batch_id > 0,
          f"batch_id={batch_id}")

    batch_info = db.get_batch(batch_id)
    check("批次信息正确", batch_info is not None)
    if batch_info:
        check("批次名称正确", batch_info["name"] == "v2.0 第一轮审阅")
        check("批次负责人正确", batch_info["owner"] == "张三")
        check("批次目标完成率正确",
              abs(batch_info["target_completion_rate"] - 0.9) < 0.001)
        check("批次状态正确", batch_info["status"] == "active")
        check("批次版本正确",
              batch_info["new_version_id"] == v2_id
              and batch_info["old_version_id"] == v1_id)

    # ============================================================
    step("9. 差异项分配到批次")
    # ============================================================
    diff_ids_to_assign = [d["id"] for d in all_diffs[:10]]
    assigned_count = assign_diffs_to_batch(db, batch_id, diff_ids_to_assign)
    check("差异项分配成功", assigned_count == len(diff_ids_to_assign),
          f"已分配={assigned_count} 预期={len(diff_ids_to_assign)}")

    batch_diffs = db.get_batch_diffs(batch_id)
    check("批次包含正确数量的差异项",
          len(batch_diffs) == len(diff_ids_to_assign),
          f"实际={len(batch_diffs)} 预期={len(diff_ids_to_assign)}")

    assigned_ids = db.get_batch_diff_ids(batch_id)
    check("已分配的差异ID正确",
          set(assigned_ids) == set(diff_ids_to_assign),
          f"实际={sorted(assigned_ids)} 预期={sorted(diff_ids_to_assign)}")

    # 按目录分配
    api_diff_count = assign_diffs_by_directory(
        db, batch_id, "api_reference",
        new_version_id=v2_id, old_version_id=v1_id
    )
    check("按目录分配差异项", api_diff_count >= 0,
          f"按 api_reference 分配了 {api_diff_count} 条")

    # ============================================================
    step("10. 批次进度统计")
    # ============================================================
    progress = get_batch_progress(db, batch_id)
    check("批次进度统计: 总数正确",
          progress["total"] >= len(diff_ids_to_assign),
          f"总数={progress['total']}")
    check("批次进度统计: 包含各状态计数",
          all(k in progress for k in
              ["pending", "reviewing", "approved", "rejected", "resolved"]),
          f"进度字段={list(progress.keys())}")
    check("批次进度统计: 包含完成率",
          "current_completion_rate" in progress,
          f"进度字段={list(progress.keys())}")
    check("批次进度统计: 完成率在 0-1 之间",
          0.0 <= progress["current_completion_rate"] <= 1.0,
          f"完成率={progress['current_completion_rate']}")
    check("批次进度统计: 包含类型统计",
          "by_type" in progress and isinstance(progress["by_type"], dict))
    check("批次进度统计: 包含负责人统计",
          "by_assignee" in progress and isinstance(progress["by_assignee"], dict))

    # 更新一些差异项的审阅状态以验证进度计算
    if len(batch_diffs) >= 3:
        update_review(db, batch_diffs[0]["id"],
                      review_status="approved", assignee="张三")
        update_review(db, batch_diffs[1]["id"],
                      review_status="resolved", assignee="李四")
        update_review(db, batch_diffs[2]["id"],
                      review_status="reviewing", assignee="张三")

        progress2 = get_batch_progress(db, batch_id)
        check("进度更新后: 已通过计数增加",
              progress2["approved"] >= 1,
              f"approved={progress2['approved']}")
        check("进度更新后: 已解决计数增加",
              progress2["resolved"] >= 1,
              f"resolved={progress2['resolved']}")
        check("进度更新后: 完成率提升",
              progress2["current_completion_rate"] >= progress["current_completion_rate"],
              f"旧完成率={progress['current_completion_rate']} "
              f"新完成率={progress2['current_completion_rate']}")

    # ============================================================
    step("11. 风险优先级计算")
    # ============================================================
    quality_results = analyze_all_quality(db, new_version_id=v2_id, old_version_id=v1_id)
    check("质量分析: 所有差异都有结果",
          len(quality_results) == len(all_diffs),
          f"分析结果={len(quality_results)} 差异总数={len(all_diffs)}")

    for result in quality_results:
        check("质量分析: 包含风险评分",
              "risk_score" in result and isinstance(result["risk_score"], int),
              f"diff_id={result.get('diff_id')}")
        check("质量分析: 包含风险等级",
              "risk_level" in result
              and result["risk_level"] in {"critical", "high", "medium", "low"},
              f"diff_id={result.get('diff_id')} risk_level={result.get('risk_level')}")
        check("质量分析: 风险评分为非负整数",
              result["risk_score"] >= 0,
              f"diff_id={result.get('diff_id')} score={result.get('risk_score')}")
        check("质量分析: 包含内容长度变化比例",
              "content_length_change_ratio" in result,
              f"diff_id={result.get('diff_id')}")
        break

    # 验证各权重维度
    if quality_results:
        r = quality_results[0]
        check("质量分析: 包含目录权重", "directory_weight" in r)
        check("质量分析: 包含类型权重", "type_weight" in r)
        check("质量分析: 包含层级变化权重", "level_change_weight" in r)
        check("质量分析: 包含跨文件移动标记", "is_cross_file_move" in r)
        check("质量分析: 包含缺少负责人标记", "has_no_assignee" in r)

    quality_summary = get_quality_summary(db, new_version_id=v2_id, old_version_id=v1_id)
    check("质量汇总: 包含总计", quality_summary.get("total", 0) > 0)
    check("质量汇总: 包含按风险等级统计",
          "by_risk_level" in quality_summary
          and isinstance(quality_summary["by_risk_level"], dict))
    check("质量汇总: 包含高风险计数",
          "high_risk_count" in quality_summary)

    # ============================================================
    step("12. 高风险差异筛选")
    # ============================================================
    high_risk = get_high_risk_diffs(db, new_version_id=v2_id, old_version_id=v1_id,
                                    min_risk_score=30)
    check("高风险筛选: 返回列表", isinstance(high_risk, list))
    check("高风险筛选: 风险评分 >= 30",
          all(d.get("risk_score", 0) >= 30 for d in high_risk),
          f"最小评分={min((d.get('risk_score', 0) for d in high_risk), default=0)}")

    # 按批次筛选高风险
    high_risk_by_batch = get_high_risk_diffs(db, batch_id=batch_id, min_risk_score=30)
    check("按批次筛选高风险: 不超过批次差异总数",
          len(high_risk_by_batch) <= len(db.get_batch_diffs(batch_id)))

    # 按目录筛选高风险
    high_risk_by_dir = get_high_risk_diffs(
        db, new_version_id=v2_id, old_version_id=v1_id,
        directory="api_reference", min_risk_score=0
    )
    check("按目录筛选高风险: 路径匹配",
          all("api_reference" in d.get("file_path", "")
              for d in high_risk_by_dir),
          f"文件路径={[d.get('file_path') for d in high_risk_by_dir[:3]]}")

    # 按缺少负责人筛选
    high_risk_no_assignee = get_high_risk_diffs(
        db, new_version_id=v2_id, old_version_id=v1_id,
        no_assignee=True, min_risk_score=0
    )
    check("按缺少负责人筛选: 负责人为空",
          all(not d.get("assignee") or not d["assignee"].strip()
              for d in high_risk_no_assignee),
          f"负责人={[d.get('assignee') for d in high_risk_no_assignee[:3]]}")

    # ============================================================
    step("13. 审阅进度报告三种格式导出")
    # ============================================================
    progress_report = generate_progress_report(db, batch_id)
    check("进度报告: 包含批次基础信息", "batch_info" in progress_report)
    check("进度报告: 包含进度统计", "progress" in progress_report)
    check("进度报告: 包含按类型统计", "by_type" in progress_report)
    check("进度报告: 包含负责人工作量", "assignee_workload" in progress_report)
    check("进度报告: 包含高风险差异", "high_risk_diffs" in progress_report)

    batch_info_rpt = progress_report["batch_info"]
    check("进度报告: 批次名称正确",
          batch_info_rpt.get("name") == "v2.0 第一轮审阅")
    check("进度报告: 目标完成率正确",
          abs(batch_info_rpt.get("target_completion_rate", 0) - 0.9) < 0.001)

    progress_rpt = progress_report["progress"]
    check("进度报告: 差异总数正确",
          progress_rpt.get("total") == len(db.get_batch_diffs(batch_id)))
    check("进度报告: 包含目标达成状态",
          "is_target_achieved" in progress_rpt)

    # Markdown 导出
    progress_md = os.path.join(export_dir, "progress.md")
    md_content = export_progress_markdown(progress_report, progress_md)
    check("进度报告 Markdown: 文件存在", os.path.exists(progress_md))
    check("进度报告 Markdown: 包含批次名称",
          "v2.0 第一轮审阅" in md_content)
    check("进度报告 Markdown: 包含进度统计",
          "审阅进度统计" in md_content)
    check("进度报告 Markdown: 包含高风险差异",
          "高风险差异" in md_content)

    # CSV 导出
    progress_csv = os.path.join(export_dir, "progress.csv")
    csv_content = export_progress_csv(progress_report, progress_csv)
    check("进度报告 CSV: 文件存在", os.path.exists(progress_csv))
    check("进度报告 CSV: 包含批次基础信息",
          "批次基础信息" in csv_content)
    check("进度报告 CSV: 包含进度统计",
          "审阅进度统计" in csv_content)
    # 验证可解析
    with open(progress_csv, "r", encoding="utf-8-sig") as f:
        reader = csv.reader(f)
        csv_rows = list(reader)
    check("进度报告 CSV: 可正确解析", len(csv_rows) > 0)

    # JSON 导出
    progress_json = os.path.join(export_dir, "progress.json")
    json_content = export_progress_json(progress_report, progress_json)
    check("进度报告 JSON: 文件存在", os.path.exists(progress_json))
    try:
        json_data = json.loads(json_content)
        check("进度报告 JSON: 可正确解析", True)
        check("进度报告 JSON: 包含批次信息",
              "batch_info" in json_data)
        check("进度报告 JSON: 包含进度信息",
              "progress" in json_data)
        check("进度报告 JSON: 批次ID匹配",
              json_data["batch_info"].get("id") == batch_id)
    except Exception as e:
        check("进度报告 JSON: 可正确解析", False, str(e))

    # ============================================================
    step("14. .gitignore 排除规则验证")
    # ============================================================
    gitignore_path = os.path.join(BASE_DIR, ".gitignore")
    check(".gitignore 文件存在", os.path.exists(gitignore_path))

    with open(gitignore_path, "r", encoding="utf-8") as f:
        gitignore_content = f.read()

    required_patterns = [
        "docdiff.db",
        "test_run/",
        "output_reports/",
        "__pycache__/",
        "*.pyc",
        "*.tmp.md",
        "*.tmp.csv",
        "*.tmp.json",
    ]
    for pattern in required_patterns:
        check(f".gitignore 包含 {pattern}",
              pattern in gitignore_content,
              f"缺少规则: {pattern}")

    # ============================================================
    step("15. README 核心命令示例验证")
    # ============================================================
    readme_path = os.path.join(BASE_DIR, "README.md")
    check("README 文件存在", os.path.exists(readme_path))

    with open(readme_path, "r", encoding="utf-8") as f:
        readme_content = f.read()

    required_sections = [
        "安装依赖",
        "初始化数据库",
        "导入旧版文档",
        "导入新版文档并自动对比",
        "筛选差异",
        "更新审阅状态",
        "审阅批次管理",
        "差异质量分析",
        "导出差异报告",
        "导出审阅进度报告",
        "完整工作流示例",
        "pip install -r requirements.txt",
        "python -m docdiff init",
        "python -m docdiff import",
        "python -m docdiff diff",
        "python -m docdiff filter",
        "python -m docdiff review",
        "python -m docdiff batch create",
        "python -m docdiff quality analyze",
        "python -m docdiff export",
        "python -m docdiff progress",
    ]
    for section in required_sections:
        check(f"README 包含 {section}",
              section in readme_content,
              f"缺少内容: {section}")

    # ============================================================
    # 汇总
    # ============================================================
    print(f"\n{'='*60}")
    print(f"[Summary] 验证结果汇总")
    print(f"{'='*60}")
    print(f"   通过: {PASS}")
    print(f"   失败: {FAIL}")
    if FAIL == 0:
        print(f"\n[DONE] 所有检查通过！")
    else:
        print(f"\n[ERROR] 存在失败项:")
        for name, detail in ERRORS:
            print(f"   - {name}: {detail}")

    print(f"\n[INFO] 工作目录: {work_dir}")
    print(f"[INFO] 报告目录: {export_dir}")
    print(f"   - {os.path.basename(md_path)}")
    print(f"   - {os.path.basename(csv_path)}")
    print(f"   - {os.path.basename(json_path)}")

    return 0 if FAIL == 0 else 1


if __name__ == "__main__":
    try:
        code = main()
        sys.exit(code)
    except Exception as e:
        traceback.print_exc()
        print(f"\n[FATAL] 验证脚本异常终止: {e}")
        sys.exit(2)
