"""
文档解析器 - Markdown 和纯文本解析
按标题层级、段落编号拆分文档
"""
import re
import os
import hashlib
from typing import List, Dict, Any, Tuple
from dataclasses import dataclass, field


@dataclass
class Paragraph:
    heading_level: int = 0
    heading_text: str = ""
    paragraph_number: int = 0
    content: str = ""
    section_path: str = ""


@dataclass
class ParsedDocument:
    file_path: str = ""
    title: str = ""
    tags: List[str] = field(default_factory=list)
    paragraphs: List[Paragraph] = field(default_factory=list)
    file_hash: str = ""


TAG_PATTERN = re.compile(r"<!--\s*tags\s*:\s*(.*?)\s*-->", re.IGNORECASE)
HEADING_PATTERN = re.compile(r"^(#{1,6})\s+(.+?)\s*#*\s*$")


def _extract_tags(text: str) -> Tuple[str, List[str]]:
    tags = []
    match = TAG_PATTERN.search(text)
    if match:
        raw = match.group(1)
        tags = [t.strip() for t in re.split(r"[,，;；\s]+", raw) if t.strip()]
        text = text[:match.start()] + text[match.end():]
    return text, tags


def _extract_first_heading(text: str) -> str:
    for line in text.splitlines():
        m = HEADING_PATTERN.match(line.strip())
        if m and len(m.group(1)) == 1:
            return m.group(2).strip()
    return ""


def _build_section_path(heading_stack: List[str]) -> str:
    return " > ".join(heading_stack) if heading_stack else "(根)"


def parse_markdown(content: str) -> Tuple[str, List[str], List[Paragraph]]:
    content, tags = _extract_tags(content)
    title = _extract_first_heading(content)

    lines = content.splitlines()
    paragraphs: List[Paragraph] = []
    heading_stack: List[str] = []
    current_level = 0
    para_num = 0
    buf: List[str] = []
    buf_is_heading = False
    buf_heading_level = 0
    buf_heading_text = ""

    def flush_buffer():
        nonlocal para_num, buf, buf_is_heading, buf_heading_level, buf_heading_text
        text = "\n".join(buf).strip()
        buf = []
        if not text:
            return
        para_num += 1
        section = _build_section_path(heading_stack)
        if buf_is_heading:
            paragraphs.append(Paragraph(
                heading_level=buf_heading_level,
                heading_text=buf_heading_text,
                paragraph_number=para_num,
                content=text,
                section_path=section
            ))
            buf_is_heading = False
        else:
            paragraphs.append(Paragraph(
                heading_level=current_level,
                heading_text=heading_stack[-1] if heading_stack else "",
                paragraph_number=para_num,
                content=text,
                section_path=section
            ))

    for raw_line in lines:
        line = raw_line.rstrip()
        stripped = line.strip()
        m = HEADING_PATTERN.match(stripped)
        if m:
            flush_buffer()
            level = len(m.group(1))
            text = m.group(2).strip()
            while heading_stack and current_level >= level:
                heading_stack.pop()
                if heading_stack:
                    current_level = len(heading_stack)
                else:
                    current_level = 0
            heading_stack.append(text)
            current_level = level
            buf_is_heading = True
            buf_heading_level = level
            buf_heading_text = text
            buf.append(stripped)
        elif stripped == "":
            flush_buffer()
        else:
            if buf_is_heading:
                flush_buffer()
            buf.append(line)

    flush_buffer()
    return title, tags, paragraphs


def parse_plain_text(content: str) -> Tuple[str, List[str], List[Paragraph]]:
    content, tags = _extract_tags(content)
    lines = content.splitlines()
    title = lines[0].strip() if lines else ""

    paragraphs: List[Paragraph] = []
    para_num = 0
    buf: List[str] = []
    heading_stack = [title] if title else []
    current_level = 1 if title else 0

    def flush_buffer():
        nonlocal para_num, buf
        text = "\n".join(buf).strip()
        buf = []
        if not text:
            return
        para_num += 1
        paragraphs.append(Paragraph(
            heading_level=current_level,
            heading_text=heading_stack[-1] if heading_stack else "",
            paragraph_number=para_num,
            content=text,
            section_path=_build_section_path(heading_stack)
        ))

    for raw_line in lines:
        line = raw_line.rstrip()
        if line.strip() == "":
            flush_buffer()
        else:
            buf.append(line)
    flush_buffer()
    return title, tags, paragraphs


def parse_file(file_path: str, root_dir: str = "") -> ParsedDocument:
    ext = os.path.splitext(file_path)[1].lower()
    with open(file_path, "r", encoding="utf-8") as f:
        content = f.read()

    file_hash = hashlib.sha256(content.encode("utf-8")).hexdigest()

    if ext in (".md", ".markdown"):
        title, tags, paragraphs = parse_markdown(content)
    else:
        title, tags, paragraphs = parse_plain_text(content)

    rel_path = os.path.relpath(file_path, root_dir) if root_dir else file_path
    rel_path = rel_path.replace("\\", "/")

    return ParsedDocument(
        file_path=rel_path,
        title=title,
        tags=tags,
        paragraphs=paragraphs,
        file_hash=file_hash
    )


def scan_folder(folder_path: str) -> List[str]:
    result = []
    for dirpath, _, filenames in os.walk(folder_path):
        for fn in filenames:
            ext = os.path.splitext(fn)[1].lower()
            if ext in (".md", ".markdown", ".txt"):
                result.append(os.path.join(dirpath, fn))
    result.sort()
    return result
