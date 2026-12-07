#!/usr/bin/env python3
"""校验报告结构。

只检查字段、链接、重复和数量，不做任何语义判断。
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

ALLOWED_SIGNAL = {
    "official", "paper", "media", "unverified",
    "官方发布", "论文", "媒体", "未证实",
}
ALLOWED_DOMAIN = {"ai", "embodied", "both"}


def load_json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def check_report(report: dict, min_items: int, max_items: int, require_domains: bool) -> tuple[list[str], list[str]]:
    errors: list[str] = []
    warnings: list[str] = []

    if not isinstance(report, dict):
        return ["report.json 顶层必须是对象"], warnings

    items = report.get("items")
    if not isinstance(items, list):
        return ["report.json 缺少 items 数组"], warnings

    if len(items) < min_items:
        errors.append(f"条目数 {len(items)} 少于最小值 {min_items}")
    if len(items) > max_items:
        errors.append(f"条目数 {len(items)} 多于最大值 {max_items}")

    titles: set[str] = set()
    urls: set[str] = set()
    domains: set[str] = set()

    for index, item in enumerate(items, 1):
        prefix = f"items[{index}]"
        if not isinstance(item, dict):
            errors.append(f"{prefix} 必须是对象")
            continue

        for key in ("title", "one_liner", "domain", "technical_angle", "judgment", "counterpoints"):
            if not str(item.get(key, "")).strip():
                errors.append(f"{prefix} 缺少 {key}")

        domain = str(item.get("domain", "")).strip().lower()
        if domain and domain not in ALLOWED_DOMAIN:
            errors.append(f"{prefix} domain 非法：{domain}")
        if domain:
            domains.add(domain)

        title = str(item.get("title", "")).strip()
        if title:
            normalized = re.sub(r"\s+", "", title).lower()
            if normalized in titles:
                errors.append(f"{prefix} 标题重复：{title}")
            titles.add(normalized)

        facts = item.get("facts")
        if not isinstance(facts, list) or not any(str(fact).strip() for fact in facts):
            errors.append(f"{prefix} 缺少关键事实")

        corpus = item.get("corpus")
        if not isinstance(corpus, list) or not 1 <= len(corpus) <= 2:
            errors.append(f"{prefix} corpus 必须是 1-2 条")
        elif not all(str(line).strip() for line in corpus):
            errors.append(f"{prefix} corpus 不能为空")

        signal = str(item.get("signal_level", "")).strip()
        if signal not in ALLOWED_SIGNAL:
            errors.append(f"{prefix} signal_level 非法：{signal}")

        sources = item.get("sources")
        if not isinstance(sources, list) or not sources:
            errors.append(f"{prefix} 缺少来源链接")
        else:
            for source in sources:
                url = source.get("url") if isinstance(source, dict) else ""
                if not str(url).startswith("http"):
                    errors.append(f"{prefix} 来源链接非法：{url}")
                else:
                    urls.add(str(url))

    if not urls:
        errors.append("报告没有任何可访问来源链接")

    if require_domains:
        if "ai" not in domains and "both" not in domains:
            warnings.append("报告中没有 ai 领域条目")
        if "embodied" not in domains and "both" not in domains:
            warnings.append("报告中没有 embodied 领域条目")

    return errors, warnings


def check_markdown(path: Path, min_items: int, max_items: int) -> tuple[list[str], list[str]]:
    errors: list[str] = []
    warnings: list[str] = []
    text = path.read_text(encoding="utf-8")
    blocks = re.split(r"(?m)^###\s+", text)[1:]

    if len(blocks) < min_items:
        errors.append(f"Markdown 条目数 {len(blocks)} 少于最小值 {min_items}")
    if len(blocks) > max_items:
        errors.append(f"Markdown 条目数 {len(blocks)} 多于最大值 {max_items}")

    titles: set[str] = set()
    for index, block in enumerate(blocks, 1):
        lines = block.splitlines()
        title = lines[0].strip() if lines else ""
        normalized = re.sub(r"\s+", "", title).lower()
        if normalized in titles:
            errors.append(f"Markdown 第 {index} 个标题重复：{title}")
        titles.add(normalized)
        if not re.search(r"https?://", block):
            errors.append(f"Markdown 条目「{title}」缺少链接")

    if not blocks:
        warnings.append("Markdown 中没有找到 ### 条目")
    return errors, warnings


def main() -> int:
    parser = argparse.ArgumentParser(description="校验报告结构")
    parser.add_argument("--report", default="report.json")
    parser.add_argument("--markdown", default="")
    parser.add_argument("--min-items", type=int, default=10)
    parser.add_argument("--max-items", type=int, default=20)
    parser.add_argument("--require-domains", action="store_true")
    args = parser.parse_args()

    errors: list[str] = []
    warnings: list[str] = []

    report = None
    report_path = Path(args.report)
    if report_path.exists():
        report = load_json(report_path)
        report_errors, report_warnings = check_report(
            report, args.min_items, args.max_items, args.require_domains
        )
        errors.extend(report_errors)
        warnings.extend(report_warnings)
    elif args.markdown:
        warnings.append(f"未找到 {report_path}，只校验 Markdown")
    else:
        errors.append(f"未找到报告文件：{report_path}")

    if args.markdown:
        markdown_path = Path(args.markdown)
        if markdown_path.exists():
            markdown_errors, markdown_warnings = check_markdown(
                markdown_path, args.min_items, args.max_items
            )
            errors.extend(markdown_errors)
            warnings.extend(markdown_warnings)
        else:
            errors.append(f"未找到 Markdown 文件：{markdown_path}")

    for warning in warnings:
        print(f"[warn] {warning}", file=sys.stderr)
    for error in errors:
        print(f"[error] {error}", file=sys.stderr)

    if errors:
        print(f"校验失败：{len(errors)} 个错误", file=sys.stderr)
        return 1

    print(json.dumps({"ok": True, "warnings": len(warnings)}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
