"""
差异分析模块 - 识别新增/删除/移动/改写/标题层级变化
"""
from typing import Dict, List, Any, Tuple, Optional
from collections import defaultdict
import difflib
from .db import Database


def _group_paragraphs(paragraphs: List[Dict]) -> Dict[str, List[Dict]]:
    groups = defaultdict(list)
    for p in paragraphs:
        groups[p["file_path"]].append(p)
    return dict(groups)


def _make_hash_index(paragraphs: List[Dict]) -> Dict[str, List[Dict]]:
    idx = defaultdict(list)
    for p in paragraphs:
        idx[p["content_hash"]].append(p)
    return dict(idx)


def _heading_text_similar(a: str, b: str) -> float:
    if not a or not b:
        return 0.0
    return difflib.SequenceMatcher(None, a, b).ratio()


def analyze_diffs(db: Database, new_version_id: int,
                  old_version_id: Optional[int] = None) -> Dict[str, int]:
    db.clear_diffs(new_version_id, old_version_id)

    new_paras = db.get_all_paragraphs_by_version(new_version_id)
    if old_version_id is None:
        for p in new_paras:
            db.add_diff(
                old_version_id=None,
                new_version_id=new_version_id,
                diff_type="added",
                file_path=p["file_path"],
                old_section_path=None,
                new_section_path=p["section_path"],
                old_heading_level=None,
                new_heading_level=p["heading_level"],
                old_paragraph_number=None,
                new_paragraph_number=p["paragraph_number"],
                old_content=None,
                new_content=p["content"],
                old_content_hash=None,
                new_content_hash=p["content_hash"]
            )
        return {
            "added": len(new_paras),
            "deleted": 0,
            "modified": 0,
            "moved": 0,
            "level_changed": 0,
            "unchanged": 0
        }

    old_paras = db.get_all_paragraphs_by_version(old_version_id)

    old_by_file = _group_paragraphs(old_paras)
    new_by_file = _group_paragraphs(new_paras)

    all_files = sorted(set(list(old_by_file.keys()) + list(new_by_file.keys())))

    used_old_ids: set = set()
    used_new_ids: set = set()
    counts = defaultdict(int)

    # ---------- Step 1: 完全匹配 (file, section_path, paragraph#, hash) ----------
    for fp in all_files:
        old_list = old_by_file.get(fp, [])
        new_list = new_by_file.get(fp, [])
        old_by_num = {p["paragraph_number"]: p for p in old_list}
        new_by_num = {p["paragraph_number"]: p for p in new_list}
        common_nums = set(old_by_num.keys()) & set(new_by_num.keys())
        for num in common_nums:
            op = old_by_num[num]
            np_ = new_by_num[num]
            if op["content_hash"] == np_["content_hash"] and op["section_path"] == np_["section_path"]:
                if op["heading_level"] != np_["heading_level"]:
                    db.add_diff(
                        old_version_id=old_version_id,
                        new_version_id=new_version_id,
                        diff_type="level_changed",
                        file_path=fp,
                        old_section_path=op["section_path"],
                        new_section_path=np_["section_path"],
                        old_heading_level=op["heading_level"],
                        new_heading_level=np_["heading_level"],
                        old_paragraph_number=op["paragraph_number"],
                        new_paragraph_number=np_["paragraph_number"],
                        old_content=op["content"],
                        new_content=np_["content"],
                        old_content_hash=op["content_hash"],
                        new_content_hash=np_["content_hash"]
                    )
                    counts["level_changed"] += 1
                else:
                    counts["unchanged"] += 1
                used_old_ids.add(op["id"])
                used_new_ids.add(np_["id"])

    # ---------- Step 2: 同文件 + 同段落号 + hash不同 → 改写 (modified) ----------
    # 这是核心修复：优先用位置匹配识别改写，而不是让它们变成 deleted+added
    for fp in all_files:
        old_list = [p for p in old_by_file.get(fp, []) if p["id"] not in used_old_ids]
        new_list = [p for p in new_by_file.get(fp, []) if p["id"] not in used_new_ids]
        old_by_num = {p["paragraph_number"]: p for p in old_list}
        new_by_num = {p["paragraph_number"]: p for p in new_list}
        common_nums = set(old_by_num.keys()) & set(new_by_num.keys())
        for num in common_nums:
            op = old_by_num[num]
            np_ = new_by_num[num]
            if op["content_hash"] != np_["content_hash"]:
                # 判断是否为标题层级变化：
                # 两个段落都是标题段落 (heading_level > 0) 且层级不同且标题文本相似度高
                op_is_heading = op["heading_level"] > 0
                np_is_heading = np_["heading_level"] > 0
                sim = _heading_text_similar(
                    op.get("heading_text", ""), np_.get("heading_text", "")
                )
                diff_type = "modified"
                if (op_is_heading and np_is_heading
                        and op["heading_level"] != np_["heading_level"]
                        and sim >= 0.5):
                    diff_type = "level_changed"
                # 或者 heading_level 本身差异较大且段落内容前半相似
                if (op["heading_level"] != np_["heading_level"]
                        and op_is_heading and np_is_heading
                        and sim >= 0.3):
                    diff_type = "level_changed"

                db.add_diff(
                    old_version_id=old_version_id,
                    new_version_id=new_version_id,
                    diff_type=diff_type,
                    file_path=fp,
                    old_section_path=op["section_path"],
                    new_section_path=np_["section_path"],
                    old_heading_level=op["heading_level"],
                    new_heading_level=np_["heading_level"],
                    old_paragraph_number=op["paragraph_number"],
                    new_paragraph_number=np_["paragraph_number"],
                    old_content=op["content"],
                    new_content=np_["content"],
                    old_content_hash=op["content_hash"],
                    new_content_hash=np_["content_hash"]
                )
                counts[diff_type] += 1
                used_old_ids.add(op["id"])
                used_new_ids.add(np_["id"])

    # ---------- Step 3: 同文件内 hash 相同但位置变了 → moved ----------
    for fp in all_files:
        old_list = [p for p in old_by_file.get(fp, []) if p["id"] not in used_old_ids]
        new_list = [p for p in new_by_file.get(fp, []) if p["id"] not in used_new_ids]
        old_hash = defaultdict(list)
        for p in old_list:
            old_hash[p["content_hash"]].append(p)
        new_hash = defaultdict(list)
        for p in new_list:
            new_hash[p["content_hash"]].append(p)
        common_hashes = set(old_hash.keys()) & set(new_hash.keys())
        for h in common_hashes:
            ops = old_hash[h]
            nps = new_hash[h]
            pairs = min(len(ops), len(nps))
            for i in range(pairs):
                op = ops[i]
                np_ = nps[i]
                # 检查是否有标题层级变化
                diff_type = "moved"
                if (op["heading_level"] != np_["heading_level"]
                        and op["heading_level"] > 0 and np_["heading_level"] > 0):
                    # 移动同时层级变化，以移动为主 (保留 heading 差异信息在字段中)
                    diff_type = "moved"
                db.add_diff(
                    old_version_id=old_version_id,
                    new_version_id=new_version_id,
                    diff_type=diff_type,
                    file_path=fp,
                    old_section_path=op["section_path"],
                    new_section_path=np_["section_path"],
                    old_heading_level=op["heading_level"],
                    new_heading_level=np_["heading_level"],
                    old_paragraph_number=op["paragraph_number"],
                    new_paragraph_number=np_["paragraph_number"],
                    old_content=op["content"],
                    new_content=np_["content"],
                    old_content_hash=op["content_hash"],
                    new_content_hash=np_["content_hash"]
                )
                counts["moved"] += 1
                used_old_ids.add(op["id"])
                used_new_ids.add(np_["id"])

    # ---------- Step 4: 跨文件移动 — hash 相同但 file_path 不同 ----------
    remaining_old_hashes = defaultdict(list)
    for p in old_paras:
        if p["id"] not in used_old_ids:
            remaining_old_hashes[p["content_hash"]].append(p)
    remaining_new_hashes = defaultdict(list)
    for p in new_paras:
        if p["id"] not in used_new_ids:
            remaining_new_hashes[p["content_hash"]].append(p)
    common_hashes = set(remaining_old_hashes.keys()) & set(remaining_new_hashes.keys())
    for h in common_hashes:
        ops = remaining_old_hashes[h]
        nps = remaining_new_hashes[h]
        pairs = min(len(ops), len(nps))
        for i in range(pairs):
            op = ops[i]
            np_ = nps[i]
            db.add_diff(
                old_version_id=old_version_id,
                new_version_id=new_version_id,
                diff_type="moved",
                file_path=np_["file_path"],
                old_section_path=op["section_path"],
                new_section_path=np_["section_path"],
                old_heading_level=op["heading_level"],
                new_heading_level=np_["heading_level"],
                old_paragraph_number=op["paragraph_number"],
                new_paragraph_number=np_["paragraph_number"],
                old_content=op["content"],
                new_content=np_["content"],
                old_content_hash=op["content_hash"],
                new_content_hash=np_["content_hash"]
            )
            counts["moved"] += 1
            used_old_ids.add(op["id"])
            used_new_ids.add(np_["id"])

    # ---------- Step 5: 补充匹配 — 同文件 + 同 section_path (不要求段落号) ----------
    # 当段落被插入或删除时，段落号会整体偏移。此时按 section_path 匹配可以找到对应的改写。
    for fp in all_files:
        old_list = [p for p in old_by_file.get(fp, []) if p["id"] not in used_old_ids]
        new_list = [p for p in new_by_file.get(fp, []) if p["id"] not in used_new_ids]
        old_by_sec = defaultdict(list)
        for p in old_list:
            old_by_sec[p["section_path"]].append(p)
        new_by_sec = defaultdict(list)
        for p in new_list:
            new_by_sec[p["section_path"]].append(p)
        common_secs = set(old_by_sec.keys()) & set(new_by_sec.keys())
        for sec in common_secs:
            ops = sorted(old_by_sec[sec], key=lambda x: x["paragraph_number"])
            nps = sorted(new_by_sec[sec], key=lambda x: x["paragraph_number"])
            pairs = min(len(ops), len(nps))
            for i in range(pairs):
                op = ops[i]
                np_ = nps[i]
                if op["id"] in used_old_ids or np_["id"] in used_new_ids:
                    continue
                if op["content_hash"] != np_["content_hash"]:
                    db.add_diff(
                        old_version_id=old_version_id,
                        new_version_id=new_version_id,
                        diff_type="modified",
                        file_path=fp,
                        old_section_path=op["section_path"],
                        new_section_path=np_["section_path"],
                        old_heading_level=op["heading_level"],
                        new_heading_level=np_["heading_level"],
                        old_paragraph_number=op["paragraph_number"],
                        new_paragraph_number=np_["paragraph_number"],
                        old_content=op["content"],
                        new_content=np_["content"],
                        old_content_hash=op["content_hash"],
                        new_content_hash=np_["content_hash"]
                    )
                    counts["modified"] += 1
                    used_old_ids.add(op["id"])
                    used_new_ids.add(np_["id"])

    # ---------- Step 6: 剩余旧的 → deleted ----------
    for p in old_paras:
        if p["id"] not in used_old_ids:
            db.add_diff(
                old_version_id=old_version_id,
                new_version_id=new_version_id,
                diff_type="deleted",
                file_path=p["file_path"],
                old_section_path=p["section_path"],
                new_section_path=None,
                old_heading_level=p["heading_level"],
                new_heading_level=None,
                old_paragraph_number=p["paragraph_number"],
                new_paragraph_number=None,
                old_content=p["content"],
                new_content=None,
                old_content_hash=p["content_hash"],
                new_content_hash=None
            )
            counts["deleted"] += 1

    # ---------- Step 7: 剩余新的 → added ----------
    for p in new_paras:
        if p["id"] not in used_new_ids:
            db.add_diff(
                old_version_id=old_version_id,
                new_version_id=new_version_id,
                diff_type="added",
                file_path=p["file_path"],
                old_section_path=None,
                new_section_path=p["section_path"],
                old_heading_level=None,
                new_heading_level=p["heading_level"],
                old_paragraph_number=None,
                new_paragraph_number=p["paragraph_number"],
                old_content=None,
                new_content=p["content"],
                old_content_hash=None,
                new_content_hash=p["content_hash"]
            )
            counts["added"] += 1

    return dict(counts)
