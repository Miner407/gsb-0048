"""
初始化脚本 - 用于快速初始化数据库并导入示例数据
运行方式: python scripts/init_samples.py
"""
import os
import sys
import shutil

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, BASE_DIR)

from docdiff.db import Database
from docdiff.indexer import import_folder
from docdiff.diff import analyze_diffs
from docdiff.review import batch_update_reviews


def main():
    db_path = os.path.join(BASE_DIR, "docdiff.db")
    old_dir = os.path.join(BASE_DIR, "examples", "v1_old")
    new_dir = os.path.join(BASE_DIR, "examples", "v2_new")

    if os.path.exists(db_path):
        print(f"[1/5] 删除已有数据库: {db_path}")
        os.remove(db_path)

    print("[2/5] 初始化数据库")
    db = Database(db_path)

    print("[3/5] 导入旧版文档 (v1_old)")
    v1_id, s1 = import_folder(db, old_dir, "v1.0", "初始版本 - 示例旧版文档")
    print(f"       版本ID={v1_id}  文件={s1['files']}  段落={s1['paragraphs']}")
    analyze_diffs(db, new_version_id=v1_id, old_version_id=None)

    print("[4/5] 导入新版本文档 (v2_new)")
    v2_id, s2 = import_folder(db, new_dir, "v2.0", "新版本 - 包含新增/删除/移动/改写/层级变化")
    print(f"       版本ID={v2_id}  文件={s2['files']}  段落={s2['paragraphs']}")
    stats = analyze_diffs(db, new_version_id=v2_id, old_version_id=v1_id)

    print("[5/5] 差异统计")
    for k, v in sorted(stats.items()):
        print(f"       {k:15s} : {v}")

    print("\n[DONE] 初始化完成!")
    print(f"   数据库位置: {db_path}")
    print(f"   版本 v1 ID: {v1_id}")
    print(f"   版本 v2 ID: {v2_id}")
    print("\n下一步可运行:")
    print("   python -m docdiff versions")
    print("   python -m docdiff diff --new v2.0 --old v1.0")
    print("   python scripts/validate.py")


if __name__ == "__main__":
    main()
