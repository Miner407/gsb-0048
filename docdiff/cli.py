"""
命令行入口 - docdiff CLI
"""
import click
import sys
import os
from tabulate import tabulate
from typing import Optional

from .db import Database
from .indexer import import_folder
from .diff import analyze_diffs
from .review import (
    update_review, batch_update_reviews,
    VALID_IMPACT_LEVELS, VALID_REVIEW_STATUSES
)
from .filter import filter_differences
from .export import export_markdown, export_csv, export_json
from .export import DIFF_TYPE_LABELS, IMPACT_LABELS, STATUS_LABELS
from .batch import (
    create_batch, assign_diffs_to_batch, assign_diffs_by_directory,
    unassign_diffs_from_batch, get_batch_progress, list_batches,
    get_batch_detail, VALID_BATCH_STATUSES
)
from .quality import (
    analyze_all_quality, analyze_diff_quality, get_high_risk_diffs,
    get_quality_summary, RISK_LABELS
)
from .progress import (
    generate_progress_report, generate_overall_progress_report,
    export_progress_markdown, export_progress_csv, export_progress_json
)


def _get_db(db_path: Optional[str]) -> Database:
    return Database(db_path)


def _resolve_version(db: Database, spec) -> Optional[int]:
    if spec is None:
        return None
    try:
        return int(spec)
    except (ValueError, TypeError):
        v = db.get_version_by_name(spec)
        if not v:
            raise click.BadParameter(f"版本不存在: {spec}")
        return v["id"]


@click.group()
@click.option("--db", "db_path", default=None,
              help="SQLite 数据库文件路径 (默认: ./docdiff.db)")
@click.pass_context
def cli(ctx, db_path):
    """本地知识库文档差异审阅工具"""
    ctx.ensure_object(dict)
    ctx.obj["db_path"] = db_path


# ---------- init ----------
@cli.command()
@click.option("--db", "db_path", default=None, help="数据库文件路径")
@click.option("--force", is_flag=True, help="强制重置（删除已有数据库）")
def init(db_path, force):
    """初始化数据库"""
    path = db_path or os.path.join(os.getcwd(), "docdiff.db")
    if force and os.path.exists(path):
        os.remove(path)
        click.echo(f"已删除旧数据库: {path}")
    db = Database(path)
    click.echo(f"数据库已初始化: {path}")


# ---------- import ----------
@cli.command("import")
@click.argument("folder", type=click.Path(exists=True, file_okay=False))
@click.option("--name", "version_name", required=True, help="版本名称")
@click.option("--desc", "description", default="", help="版本描述")
@click.option("--base", "base_version", default=None, help="基于的版本（id 或名称），用于自动对比")
@click.option("--db", "db_path", default=None, help="数据库文件路径")
@click.pass_context
def import_cmd(ctx, folder, version_name, description, base_version, db_path):
    """导入文件夹作为一个版本"""
    db = _get_db(db_path or ctx.obj.get("db_path"))
    base_id = _resolve_version(db, base_version) if base_version else None
    version_id, stats = import_folder(db, folder, version_name, description, base_id)
    click.echo(f"[OK] 导入完成")
    click.echo(f"   版本ID: {version_id}  名称: {version_name}")
    click.echo(f"   文件: {stats['files']}  文档: {stats['documents']}  段落: {stats['paragraphs']}")
    if base_id is not None:
        diff_stats = analyze_diffs(db, new_version_id=version_id, old_version_id=base_id)
        click.echo(f"[Stats] 差异统计 (相对版本 {base_id}):")
        for k, v in sorted(diff_stats.items()):
            label = DIFF_TYPE_LABELS.get(k, k)
            click.echo(f"   {label}: {v}")
    else:
        diff_stats = analyze_diffs(db, new_version_id=version_id, old_version_id=None)
        click.echo(f"[Stats] 首版统计: 新增 {diff_stats.get('added', 0)} 段落")


# ---------- versions ----------
@cli.command("versions")
@click.option("--db", "db_path", default=None)
@click.pass_context
def versions(ctx, db_path):
    """列出所有版本"""
    db = _get_db(db_path or ctx.obj.get("db_path"))
    vs = db.list_versions()
    if not vs:
        click.echo("(无版本)")
        return
    rows = [[v["id"], v["name"], v["description"], v["created_at"]] for v in vs]
    click.echo(tabulate(rows, headers=["ID", "名称", "描述", "创建时间"], tablefmt="simple"))


# ---------- diff ----------
@cli.command()
@click.option("--new", "new_version", required=True, help="新版本 (id 或 名称)")
@click.option("--old", "old_version", default=None, help="旧版本 (id 或 名称)")
@click.option("--db", "db_path", default=None)
@click.pass_context
def diff(ctx, new_version, old_version, db_path):
    """分析并显示版本差异"""
    db = _get_db(db_path or ctx.obj.get("db_path"))
    new_id = _resolve_version(db, new_version)
    old_id = _resolve_version(db, old_version)
    stats = analyze_diffs(db, new_version_id=new_id, old_version_id=old_id)
    click.echo("[Stats] 差异统计:")
    for k, v in sorted(stats.items()):
        label = DIFF_TYPE_LABELS.get(k, k)
        click.echo(f"   {label}: {v}")
    diffs = db.get_diffs(new_version_id=new_id, old_version_id=old_id)
    if not diffs:
        click.echo("(无差异)")
        return
    rows = []
    for d in diffs[:200]:
        section = d.get("new_section_path") or d.get("old_section_path") or ""
        impact = IMPACT_LABELS.get(d.get("impact_level", ""), d.get("impact_level") or "-")
        status = STATUS_LABELS.get(d.get("review_status", ""), d.get("review_status") or "-")
        tlabel = DIFF_TYPE_LABELS.get(d["diff_type"], d["diff_type"])
        content = ""
        if d.get("new_content"):
            content = d["new_content"][:40].replace("\n", " ")
        elif d.get("old_content"):
            content = d["old_content"][:40].replace("\n", " ")
        rows.append([
            d["id"], tlabel, d["file_path"], section,
            impact, status, d.get("assignee") or "-", content
        ])
    click.echo("")
    click.echo(tabulate(
        rows,
        headers=["ID", "类型", "文件", "章节", "影响", "状态", "负责人", "内容摘要"],
        tablefmt="simple", maxcolwidths=[6, 10, 25, 25, 6, 8, 10, 40]
    ))
    if len(diffs) > 200:
        click.echo(f"\n... 省略 {len(diffs) - 200} 条，使用 filter 或 export 查看完整列表")


# ---------- review ----------
@cli.command()
@click.argument("diff_ids", nargs=-1, type=int)
@click.option("--impact", "impact_level", default=None,
              type=click.Choice(sorted(VALID_IMPACT_LEVELS)),
              help="影响等级")
@click.option("--assignee", default=None, help="负责人")
@click.option("--status", "review_status", default=None,
              type=click.Choice(sorted(VALID_REVIEW_STATUSES)),
              help="审阅状态")
@click.option("--comment", default=None, help="处理意见")
@click.option("--db", "db_path", default=None)
@click.pass_context
def review(ctx, diff_ids, impact_level, assignee, review_status, comment, db_path):
    """更新一个或多个差异项的审阅信息"""
    if not diff_ids:
        raise click.BadParameter("请提供至少一个 diff_id")
    db = _get_db(db_path or ctx.obj.get("db_path"))
    batch_update_reviews(db, list(diff_ids), impact_level, assignee, review_status, comment)
    click.echo(f"[OK] 已更新 {len(diff_ids)} 条审阅记录")


# ---------- filter ----------
@cli.command()
@click.option("--new", "new_version", required=True, help="新版本")
@click.option("--old", "old_version", default=None, help="旧版本")
@click.option("--directory", default=None, help="按目录前缀筛选")
@click.option("--tags", default=None, help="按标签筛选，逗号分隔")
@click.option("--impact", "impact_level", default=None,
              type=click.Choice(sorted(VALID_IMPACT_LEVELS)),
              help="按影响等级筛选")
@click.option("--status", "review_status", default=None,
              type=click.Choice(sorted(VALID_REVIEW_STATUSES)),
              help="按审阅状态筛选")
@click.option("--type", "diff_type", default=None,
              type=click.Choice(sorted(DIFF_TYPE_LABELS.keys())),
              help="按差异类型筛选")
@click.option("--db", "db_path", default=None)
@click.pass_context
def filter_cmd(ctx, new_version, old_version, directory, tags, impact_level,
               review_status, diff_type, db_path):
    """筛选差异清单"""
    db = _get_db(db_path or ctx.obj.get("db_path"))
    new_id = _resolve_version(db, new_version)
    old_id = _resolve_version(db, old_version)
    tag_list = [t.strip() for t in tags.split(",") if t.strip()] if tags else None
    diffs = filter_differences(
        db, new_version_id=new_id, old_version_id=old_id,
        directory=directory, tags=tag_list,
        impact_level=impact_level, review_status=review_status,
        diff_type=diff_type
    )
    click.echo(f"共 {len(diffs)} 条结果")
    if not diffs:
        return
    rows = []
    for d in diffs[:200]:
        section = d.get("new_section_path") or d.get("old_section_path") or ""
        impact = IMPACT_LABELS.get(d.get("impact_level", ""), d.get("impact_level") or "-")
        status = STATUS_LABELS.get(d.get("review_status", ""), d.get("review_status") or "-")
        tlabel = DIFF_TYPE_LABELS.get(d["diff_type"], d["diff_type"])
        rows.append([
            d["id"], tlabel, d["file_path"], section,
            impact, status, d.get("assignee") or "-"
        ])
    click.echo(tabulate(
        rows,
        headers=["ID", "类型", "文件", "章节", "影响", "状态", "负责人"],
        tablefmt="simple"
    ))
    if len(diffs) > 200:
        click.echo(f"... 省略 {len(diffs) - 200} 条")


# ---------- export ----------
@cli.command()
@click.option("--new", "new_version", required=True, help="新版本")
@click.option("--old", "old_version", default=None, help="旧版本")
@click.option("--format", "fmt", required=True,
              type=click.Choice(["markdown", "csv", "json"]), help="导出格式")
@click.option("--output", "-o", "output", required=True,
              type=click.Path(), help="输出文件路径")
@click.option("--directory", default=None, help="按目录前缀筛选")
@click.option("--tags", default=None, help="按标签筛选")
@click.option("--impact", "impact_level", default=None,
              type=click.Choice(sorted(VALID_IMPACT_LEVELS)))
@click.option("--status", "review_status", default=None,
              type=click.Choice(sorted(VALID_REVIEW_STATUSES)))
@click.option("--db", "db_path", default=None)
@click.pass_context
def export(ctx, new_version, old_version, fmt, output, directory, tags,
           impact_level, review_status, db_path):
    """导出差异报告 (markdown/csv/json)"""
    db = _get_db(db_path or ctx.obj.get("db_path"))
    new_id = _resolve_version(db, new_version)
    old_id = _resolve_version(db, old_version)
    tag_list = [t.strip() for t in tags.split(",") if t.strip()] if tags else None
    diffs = filter_differences(
        db, new_version_id=new_id, old_version_id=old_id,
        directory=directory, tags=tag_list,
        impact_level=impact_level, review_status=review_status
    )

    new_v = db.get_version(new_id)
    old_v = db.get_version(old_id) if old_id else None

    if fmt == "markdown":
        export_markdown(diffs, output,
                        old_version=old_v["name"] if old_v else "",
                        new_version=new_v["name"] if new_v else "")
    elif fmt == "csv":
        export_csv(diffs, output)
    else:
        export_json(diffs, output,
                    old_version=old_v["name"] if old_v else "",
                    new_version=new_v["name"] if new_v else "")
    click.echo(f"[OK] 已导出 {len(diffs)} 条记录到: {output}")


# ---------- show ----------
@cli.command()
@click.argument("diff_id", type=int)
@click.option("--db", "db_path", default=None)
@click.pass_context
def show(ctx, diff_id, db_path):
    """显示单条差异的详细内容"""
    db = _get_db(db_path or ctx.obj.get("db_path"))
    d = db.get_diff_by_id(diff_id)
    if not d:
        raise click.BadParameter(f"差异项不存在: {diff_id}")
    click.echo(f"=== 差异 #{d['id']} ===")
    click.echo(f"类型: {DIFF_TYPE_LABELS.get(d['diff_type'], d['diff_type'])} ({d['diff_type']})")
    click.echo(f"文件: {d['file_path']}")
    if d.get("old_section_path"):
        click.echo(f"旧章节: {d['old_section_path']}  (段落 #{d.get('old_paragraph_number')})")
    if d.get("new_section_path"):
        click.echo(f"新章节: {d['new_section_path']}  (段落 #{d.get('new_paragraph_number')})")
    if d.get("old_heading_level") != d.get("new_heading_level"):
        click.echo(f"标题层级: H{d.get('old_heading_level') or '-'} → H{d.get('new_heading_level') or '-'}")
    if d.get("old_content"):
        click.echo("\n--- 旧内容 ---")
        click.echo(d["old_content"])
    if d.get("new_content"):
        click.echo("\n--- 新内容 ---")
        click.echo(d["new_content"])
    click.echo(f"\n审阅: 影响={IMPACT_LABELS.get(d.get('impact_level',''), d.get('impact_level') or '-')}  "
               f"状态={STATUS_LABELS.get(d.get('review_status',''), d.get('review_status') or '-')}  "
               f"负责人={d.get('assignee') or '-'}")
    if d.get("comment"):
        click.echo(f"意见: {d['comment']}")


# ---------- batch 命令组 ----------
@cli.group()
@click.pass_context
def batch(ctx):
    """审阅批次管理"""
    pass


@batch.command("create")
@click.option("--name", required=True, help="批次名称")
@click.option("--new", "new_version", required=True, help="新版本 (id 或名称)")
@click.option("--old", "old_version", default=None, help="旧版本 (id 或名称)")
@click.option("--owner", required=True, help="负责人")
@click.option("--deadline", default=None, help="截止日期 (YYYY-MM-DD)")
@click.option("--target-rate", "target_rate", type=float, default=1.0,
              help="目标完成率 (0.0 - 1.0)")
@click.option("--status", default="active",
              type=click.Choice(sorted(VALID_BATCH_STATUSES)),
              help="批次状态")
@click.option("--desc", "description", default="", help="批次描述")
@click.option("--db", "db_path", default=None)
@click.pass_context
def batch_create(ctx, name, new_version, old_version, owner, deadline,
                 target_rate, status, description, db_path):
    """创建审阅批次"""
    db = _get_db(db_path or ctx.obj.get("db_path"))
    new_id = _resolve_version(db, new_version)
    old_id = _resolve_version(db, old_version) if old_version else None
    batch_id = create_batch(
        db, name=name, new_version_id=new_id, owner=owner,
        old_version_id=old_id, deadline=deadline,
        target_completion_rate=target_rate, status=status,
        description=description
    )
    click.echo(f"[OK] 批次创建成功，ID: {batch_id}")


@batch.command("list")
@click.option("--db", "db_path", default=None)
@click.pass_context
def batch_list(ctx, db_path):
    """列出所有审阅批次"""
    db = _get_db(db_path or ctx.obj.get("db_path"))
    batches = list_batches(db)
    if not batches:
        click.echo("(无批次)")
        return
    rows = []
    for b in batches:
        stats = get_batch_progress(db, b["id"])
        rows.append([
            b["id"], b["name"], b["status"], b["owner"],
            b.get("old_version_name", "-"), b.get("new_version_name", "-"),
            f"{stats['current_completion_rate'] * 100:.1f}%",
            f"{b.get('target_completion_rate', 1.0) * 100:.0f}%",
            b.get("deadline", "-")
        ])
    click.echo(tabulate(
        rows,
        headers=["ID", "名称", "状态", "负责人", "旧版", "新版",
                 "完成率", "目标", "截止日期"],
        tablefmt="simple"
    ))


@batch.command("show")
@click.argument("batch_id", type=int)
@click.option("--db", "db_path", default=None)
@click.pass_context
def batch_show(ctx, batch_id, db_path):
    """查看批次详情"""
    db = _get_db(db_path or ctx.obj.get("db_path"))
    detail = get_batch_detail(db, batch_id)
    b = detail["batch"]
    p = detail["progress"]
    click.echo(f"=== 批次 #{b['id']}: {b['name']} ===")
    click.echo(f"状态: {b['status']}  负责人: {b['owner']}")
    click.echo(f"版本: {b.get('old_version_name', '-')} -> {b.get('new_version_name', '-')}")
    click.echo(f"目标完成率: {b.get('target_completion_rate', 1.0) * 100:.0f}%  "
               f"截止日期: {b.get('deadline', '-')}")
    if b.get("description"):
        click.echo(f"描述: {b['description']}")
    click.echo(f"\n进度: 总计 {p['total']}  "
               f"待审阅 {p['pending']}  "
               f"审阅中 {p['reviewing']}  "
               f"已通过 {p['approved']}  "
               f"已退回 {p['rejected']}  "
               f"已解决 {p['resolved']}")
    click.echo(f"完成率: {p['current_completion_rate'] * 100:.1f}%  "
               f"{'已达成' if p['is_target_achieved'] else '未达成'}目标")

    diffs = detail["diffs"]
    if diffs:
        click.echo(f"\n已分配差异项 ({len(diffs)} 条):")
        rows = []
        for d in diffs[:100]:
            tlabel = DIFF_TYPE_LABELS.get(d["diff_type"], d["diff_type"])
            section = d.get("new_section_path") or d.get("old_section_path") or ""
            status = STATUS_LABELS.get(d.get("review_status", ""), d.get("review_status") or "-")
            risk = RISK_LABELS.get(d.get("risk_level", ""), d.get("risk_level") or "-")
            rows.append([
                d["id"], tlabel, d["file_path"], section,
                risk, status, d.get("assignee") or "-"
            ])
        click.echo(tabulate(
            rows,
            headers=["ID", "类型", "文件", "章节", "风险", "状态", "负责人"],
            tablefmt="simple"
        ))
        if len(diffs) > 100:
            click.echo(f"... 省略 {len(diffs) - 100} 条")


@batch.command("assign")
@click.argument("batch_id", type=int)
@click.option("--diff-ids", "diff_ids", type=int, multiple=True,
              help="要分配的差异 ID 列表")
@click.option("--directory", default=None,
              help="按目录批量分配（需同时指定 --new 和 --old）")
@click.option("--new", "new_version", default=None, help="新版本")
@click.option("--old", "old_version", default=None, help="旧版本")
@click.option("--db", "db_path", default=None)
@click.pass_context
def batch_assign(ctx, batch_id, diff_ids, directory, new_version, old_version, db_path):
    """将差异项分配到批次"""
    db = _get_db(db_path or ctx.obj.get("db_path"))

    if directory:
        if not new_version:
            raise click.BadParameter("使用 --directory 时必须指定 --new")
        new_id = _resolve_version(db, new_version)
        old_id = _resolve_version(db, old_version) if old_version else None
        count = assign_diffs_by_directory(
            db, batch_id, directory, new_version_id=new_id, old_version_id=old_id
        )
        click.echo(f"[OK] 已按目录分配 {count} 条差异到批次 #{batch_id}")
    elif diff_ids:
        count = assign_diffs_to_batch(db, batch_id, list(diff_ids))
        click.echo(f"[OK] 已分配 {count} 条差异到批次 #{batch_id}")
    else:
        raise click.BadParameter("请指定 --diff-ids 或 --directory")


@batch.command("unassign")
@click.argument("batch_id", type=int)
@click.option("--diff-ids", "diff_ids", type=int, multiple=True, required=True,
              help="要移除的差异 ID 列表")
@click.option("--db", "db_path", default=None)
@click.pass_context
def batch_unassign(ctx, batch_id, diff_ids, db_path):
    """从批次中移除差异项"""
    db = _get_db(db_path or ctx.obj.get("db_path"))
    count = unassign_diffs_from_batch(db, batch_id, list(diff_ids))
    click.echo(f"[OK] 已从批次 #{batch_id} 移除 {count} 条差异")


@batch.command("stats")
@click.argument("batch_id", type=int)
@click.option("--db", "db_path", default=None)
@click.pass_context
def batch_stats(ctx, batch_id, db_path):
    """查看批次进度统计"""
    db = _get_db(db_path or ctx.obj.get("db_path"))
    p = get_batch_progress(db, batch_id)

    click.echo(f"=== 批次 #{batch_id}: {p['batch_name']} ===")
    click.echo(f"\n目标完成率: {p['target_completion_rate'] * 100:.0f}%")
    click.echo(f"当前完成率: {p['current_completion_rate'] * 100:.1f}%")
    click.echo(f"目标达成: {'[OK] 已达成' if p['is_target_achieved'] else '[!] 未达成'}")
    click.echo(f"\n状态统计:")
    click.echo(f"  总计: {p['total']}")
    click.echo(f"  待审阅: {p['pending']}")
    click.echo(f"  审阅中: {p['reviewing']}")
    click.echo(f"  已通过: {p['approved']}")
    click.echo(f"  已退回: {p['rejected']}")
    click.echo(f"  已解决: {p['resolved']}")
    click.echo(f"  已完成(通过+解决): {p['completed_count']}")

    if p["by_type"]:
        click.echo(f"\n按类型统计:")
        for dtype, count in sorted(p["by_type"].items(), key=lambda x: -x[1]):
            label = DIFF_TYPE_LABELS.get(dtype, dtype)
            click.echo(f"  {label}: {count}")

    if p["by_assignee"]:
        click.echo(f"\n按负责人统计:")
        for assignee, count in sorted(p["by_assignee"].items(), key=lambda x: -x[1]):
            click.echo(f"  {assignee}: {count}")


# ---------- quality 命令组 ----------
@cli.group()
@click.pass_context
def quality(ctx):
    """差异质量分析"""
    pass


@quality.command("analyze")
@click.option("--new", "new_version", required=True, help="新版本")
@click.option("--old", "old_version", default=None, help="旧版本")
@click.option("--db", "db_path", default=None)
@click.pass_context
def quality_analyze(ctx, new_version, old_version, db_path):
    """分析所有差异的风险优先级"""
    db = _get_db(db_path or ctx.obj.get("db_path"))
    new_id = _resolve_version(db, new_version)
    old_id = _resolve_version(db, old_version) if old_version else None

    results = analyze_all_quality(db, new_version_id=new_id, old_version_id=old_id)
    summary = get_quality_summary(db, new_version_id=new_id, old_version_id=old_id)

    click.echo(f"[OK] 已分析 {len(results)} 条差异的质量")
    click.echo(f"\n=== 质量分析汇总 ===")
    click.echo(f"总计: {summary['total']}")
    click.echo(f"平均风险评分: {summary['avg_risk_score']:.1f}")
    click.echo(f"严重风险: {summary['by_risk_level']['critical']}")
    click.echo(f"高风险: {summary['by_risk_level']['high']}")
    click.echo(f"中等风险: {summary['by_risk_level']['medium']}")
    click.echo(f"低风险: {summary['by_risk_level']['low']}")
    click.echo(f"高风险+严重风险合计: {summary['high_risk_count']}")
    click.echo(f"跨文件移动: {summary['cross_file_moves']}")
    click.echo(f"缺少负责人: {summary['no_assignee']}")

    if summary["by_directory"]:
        click.echo(f"\n按目录统计:")
        for d, c in sorted(summary["by_directory"].items(), key=lambda x: -x[1]):
            click.echo(f"  {d}: {c}")

    if results:
        click.echo(f"\n=== Top 10 高风险差异 ===")
        top10 = sorted(results, key=lambda x: -x["risk_score"])[:10]
        rows = []
        for r in top10:
            level = RISK_LABELS.get(r["risk_level"], r["risk_level"])
            dtype = DIFF_TYPE_LABELS.get(r["diff_type"], r["diff_type"])
            rows.append([
                r["diff_id"], level, r["risk_score"], dtype, r["file_path"]
            ])
        click.echo(tabulate(
            rows,
            headers=["ID", "风险等级", "评分", "类型", "文件"],
            tablefmt="simple"
        ))


@quality.command("high-risk")
@click.option("--new", "new_version", default=None, help="新版本")
@click.option("--old", "old_version", default=None, help="旧版本")
@click.option("--batch", "batch_id", type=int, default=None, help="按批次筛选")
@click.option("--directory", default=None, help="按目录筛选")
@click.option("--risk-level", default="high",
              type=click.Choice(["critical", "high", "medium", "low"]),
              help="风险等级 (默认: high)")
@click.option("--no-assignee", is_flag=True, help="仅显示缺少负责人的")
@click.option("--db", "db_path", default=None)
@click.pass_context
def quality_high_risk(ctx, new_version, old_version, batch_id, directory,
                      risk_level, no_assignee, db_path):
    """查看高风险差异清单"""
    db = _get_db(db_path or ctx.obj.get("db_path"))
    new_id = _resolve_version(db, new_version) if new_version else None
    old_id = _resolve_version(db, old_version) if old_version else None

    min_score = 55
    if risk_level == "critical":
        min_score = 80
    elif risk_level == "medium":
        min_score = 30
    elif risk_level == "low":
        min_score = 0

    diffs = get_high_risk_diffs(
        db, new_version_id=new_id, old_version_id=old_id,
        batch_id=batch_id, directory=directory, risk_level=risk_level,
        no_assignee=no_assignee, min_risk_score=min_score
    )

    click.echo(f"共 {len(diffs)} 条高风险差异")
    if not diffs:
        return

    rows = []
    for d in diffs[:200]:
        tlabel = DIFF_TYPE_LABELS.get(d["diff_type"], d["diff_type"])
        section = d.get("new_section_path") or d.get("old_section_path") or ""
        risk = RISK_LABELS.get(d.get("risk_level", ""), d.get("risk_level") or "-")
        status = STATUS_LABELS.get(d.get("review_status", ""), d.get("review_status") or "-")
        rows.append([
            d["id"], risk, d.get("risk_score", 0), tlabel,
            d["file_path"], section, status, d.get("assignee") or "-"
        ])
    click.echo(tabulate(
        rows,
        headers=["ID", "风险等级", "评分", "类型", "文件", "章节", "状态", "负责人"],
        tablefmt="simple"
    ))
    if len(diffs) > 200:
        click.echo(f"... 省略 {len(diffs) - 200} 条")


# ---------- progress 命令 ----------
@cli.command()
@click.argument("batch_id", type=int, required=False)
@click.option("--all", "export_all", is_flag=True, help="导出所有批次的总体进度")
@click.option("--format", "fmt", required=True,
              type=click.Choice(["markdown", "csv", "json"]), help="导出格式")
@click.option("--output", "-o", "output", required=True,
              type=click.Path(), help="输出文件路径")
@click.option("--db", "db_path", default=None)
@click.pass_context
def progress(ctx, batch_id, export_all, fmt, output, db_path):
    """导出审阅进度报告 (markdown/csv/json)"""
    db = _get_db(db_path or ctx.obj.get("db_path"))

    if export_all:
        report = generate_overall_progress_report(db)
    else:
        if batch_id is None:
            raise click.BadParameter("请指定 batch_id 或使用 --all")
        report = generate_progress_report(db, batch_id)

    if fmt == "markdown":
        if export_all:
            content = ""
            for i, batch_report in enumerate(report["batches"], 1):
                content += export_progress_markdown(batch_report)
                if i < len(report["batches"]):
                    content += "\n\n---\n\n"
            with open(output, "w", encoding="utf-8") as f:
                f.write(content)
        else:
            export_progress_markdown(report, output)
    elif fmt == "csv":
        if export_all:
            content = ""
            for i, batch_report in enumerate(report["batches"], 1):
                content += export_progress_csv(batch_report)
                if i < len(report["batches"]):
                    content += "\n\n"
            with open(output, "w", encoding="utf-8-sig", newline="") as f:
                f.write(content)
        else:
            export_progress_csv(report, output)
    else:
        export_progress_json(report, output)

    if export_all:
        click.echo(
            f"[OK] 已导出 {report['total_batches']} 个批次的进度报告到: {output}"
        )
    else:
        click.echo(f"[OK] 已导出批次 #{batch_id} 的进度报告到: {output}")


def main():
    cli(obj={})


if __name__ == "__main__":
    main()
