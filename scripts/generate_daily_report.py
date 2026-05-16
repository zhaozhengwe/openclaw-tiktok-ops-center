import argparse
import json
import sys
from datetime import datetime
from pathlib import Path
from typing import Any


ROOT_DIR = Path(__file__).resolve().parents[1]
SCAN_OUTPUT_PATH = ROOT_DIR / "outputs" / "scan_video_production_dry_run.json"
ISSUE_OUTPUT_PATH = ROOT_DIR / "outputs" / "issue_followups_dry_run.json"
REPORT_JSON_PATH = ROOT_DIR / "outputs" / "daily_report.json"
REPORT_MD_PATH = ROOT_DIR / "outputs" / "daily_report.md"


def fail(message: str, detail: Any = None, exit_code: int = 1) -> None:
    print(f"[ERROR] {message}")
    if detail is not None:
        print(json.dumps(detail, ensure_ascii=False, indent=2))
    sys.exit(exit_code)


def load_json(path: Path) -> dict:
    if not path.exists():
        fail(f"文件不存在：{path}")
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except Exception as exc:
        fail(f"读取 JSON 失败：{path}", {"exception": str(exc)})
    if not isinstance(data, dict):
        fail(f"JSON 顶层必须是对象：{path}")
    return data


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="根据短视频扫描和问题跟进 dry-run 输出生成本地日报。")
    parser.add_argument("--apply", action="store_true", help="日报只写本地文件，不支持 apply。")
    return parser.parse_args()


def row_summary(row: dict) -> dict:
    return {
        "date": row.get("date", ""),
        "product_id": row.get("product_id", ""),
        "product_name": row.get("product_name", ""),
        "target_script_count": row.get("target_script_count", 0),
        "actual_script_count": row.get("actual_script_count", 0),
        "script_gap": row.get("script_gap", 0),
        "target_video_count": row.get("target_video_count", 0),
        "actual_video_count": row.get("actual_video_count", 0),
        "video_gap": row.get("video_gap", 0),
        "target_publish_count": row.get("target_publish_count", 0),
        "actual_publish_count": row.get("actual_publish_count", 0),
        "publish_gap": row.get("publish_gap", 0),
        "today_status": row.get("today_status", ""),
        "openclaw_suggested_action": row.get("openclaw_suggested_action", ""),
    }


def build_report(scan: dict, issues: dict) -> dict:
    people = []
    for person in scan.get("people", []):
        rows = [row_summary(row) for row in person.get("rows", [])]
        people.append({
            "person_code": person.get("person_code", ""),
            "person_name": person.get("person_name", ""),
            "target_table_name": person.get("target_table_name", ""),
            "video_table_name": person.get("video_table_name", ""),
            "matched_target_count": person.get("matched_target_count", 0),
            "not_met_count": person.get("not_met_count", 0),
            "skipped_target_record_count": person.get("skipped_target_record_count", 0),
            "skipped_video_record_count": person.get("skipped_video_record_count", 0),
            "rows": rows,
        })

    return {
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "scan_generated_at": scan.get("generated_at", ""),
        "issue_generated_at": issues.get("generated_at", ""),
        "total_target_count": scan.get("total_target_count", 0),
        "total_not_met_count": scan.get("total_not_met_count", 0),
        "pending_issue_create_count": issues.get("pending_create_count", 0),
        "existing_issue_skip_count": issues.get("existing_skip_count", 0),
        "people": people,
    }


def render_markdown(report: dict) -> str:
    lines = [
        "# 每日短视频生产日报",
        "",
        f"- 生成时间：{report['generated_at']}",
        f"- 扫描时间：{report['scan_generated_at']}",
        f"- 目标行总数：{report['total_target_count']}",
        f"- 未达标行数：{report['total_not_met_count']}",
        f"- 待创建问题数：{report['pending_issue_create_count']}",
        f"- 已存在问题跳过数：{report['existing_issue_skip_count']}",
        "",
        "## 人员明细",
        "",
    ]

    for person in report["people"]:
        lines.extend([
            f"### {person['person_code']} {person['person_name']}",
            "",
            f"- 目标表：{person['target_table_name']}",
            f"- 短视频表：{person['video_table_name']}",
            f"- 匹配目标行：{person['matched_target_count']}",
            f"- 未达标行：{person['not_met_count']}",
            f"- 跳过目标记录：{person['skipped_target_record_count']}",
            f"- 跳过短视频记录：{person['skipped_video_record_count']}",
            "",
            "| 日期 | 产品ID | 状态 | 脚本 | 成片 | 发布 | 建议动作 |",
            "| --- | --- | --- | --- | --- | --- | --- |",
        ])
        for row in person["rows"]:
            lines.append(
                f"| {row['date']} | {row['product_id']} | {row['today_status']} | "
                f"{row['actual_script_count']}/{row['target_script_count']} 缺口 {row['script_gap']} | "
                f"{row['actual_video_count']}/{row['target_video_count']} 缺口 {row['video_gap']} | "
                f"{row['actual_publish_count']}/{row['target_publish_count']} 缺口 {row['publish_gap']} | "
                f"{row['openclaw_suggested_action']} |"
            )
        lines.append("")

    return "\n".join(lines)


def main() -> None:
    args = parse_args()
    if args.apply:
        fail("日报输出只允许写本地文件，不支持 --apply。")

    scan = load_json(SCAN_OUTPUT_PATH)
    issues = load_json(ISSUE_OUTPUT_PATH)
    report = build_report(scan, issues)

    REPORT_JSON_PATH.parent.mkdir(parents=True, exist_ok=True)
    REPORT_JSON_PATH.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    REPORT_MD_PATH.write_text(render_markdown(report), encoding="utf-8")

    print(
        f"[OK] 日报生成完成：目标行 {report['total_target_count']}，"
        f"未达标 {report['total_not_met_count']}，待创建问题 {report['pending_issue_create_count']}"
    )
    print(f"[OK] JSON：{REPORT_JSON_PATH}")
    print(f"[OK] Markdown：{REPORT_MD_PATH}")


if __name__ == "__main__":
    main()

