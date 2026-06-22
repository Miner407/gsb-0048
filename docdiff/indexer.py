"""
索引器 - 导入文档文件夹并建立索引
"""
import os
from typing import Dict, List, Any, Optional, Tuple
from .db import Database
from .parser import parse_file, scan_folder


def import_folder(db: Database, folder_path: str, version_name: str,
                  description: str = "",
                  base_version_id: Optional[int] = None) -> Tuple[int, Dict[str, int]]:
    """
    导入文件夹并建立索引。
    返回 (version_id, stats)
    """
    if not os.path.isdir(folder_path):
        raise ValueError(f"目录不存在: {folder_path}")

    existing = db.get_version_by_name(version_name)
    if existing:
        version_id = existing["id"]
    else:
        version_id = db.create_version(version_name, description)

    files = scan_folder(folder_path)
    doc_count = 0
    para_count = 0

    for fp in files:
        parsed = parse_file(fp, folder_path)
        tags_str = ",".join(parsed.tags)
        doc_id = db.add_document(
            version_id=version_id,
            file_path=parsed.file_path,
            title=parsed.title,
            tags=tags_str,
            file_hash=parsed.file_hash
        )
        doc_count += 1
        for p in parsed.paragraphs:
            db.add_paragraph(
                document_id=doc_id,
                heading_level=p.heading_level,
                heading_text=p.heading_text,
                paragraph_number=p.paragraph_number,
                content=p.content,
                section_path=p.section_path
            )
            para_count += 1

    return version_id, {
        "documents": doc_count,
        "paragraphs": para_count,
        "files": len(files)
    }
