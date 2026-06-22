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


def main():
    cli(obj={})


if __name__ == "__main__":
    main()
