import argparse
import json
import subprocess
import sys
from datetime import datetime
from pathlib import Path
from typing import Any


ROOT_DIR = Path(__file__).resolve().parents[1]
OUTPUT_PATH = ROOT_DIR / "outputs" / "openclaw_command_result.json"
SCAN_OUTPUT_PATH = ROOT_DIR / "outputs" / "scan_video_production_dry_run.json"
ISSUE_OUTPUT_PATH = ROOT_DIR / "outputs" / "issue_followups_dry_run.json"
DAILY_REPORT_JSON_PATH = ROOT_DIR / "outputs" / "daily_report.json"
DAILY_REPORT_MD_PATH = ROOT_DIR / "outputs" / "daily_report.md"

OPENCLAW_PROFILE = "tiktok"
OPENCLAW_GATEWAY_PORT = 19789
SUPPORTED_COMMANDS = {"/扫描 视频生产", "扫描 视频生产"}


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


def run_step(name: str, args: list[str]) -> dict:
    print(f"[INFO] OpenClaw dry-run step: {name}")
    completed = subprocess.run(
        [sys.executable, *args],
        cwd=ROOT_DIR,
        text=True,
        capture_output=True,
        check=False,
    )

    if completed.stdout:
        print(completed.stdout, end="")
    if completed.stderr:
        print(completed.stderr, end="", file=sys.stderr)

    if completed.returncode != 0:
        fail(
            "OpenClaw 指令步骤执行失败",
            {
                "step": name,
                "returncode": completed.returncode,
            },
        )

    return {
        "name": name,
        "command": [sys.executable, *args],
        "returncode": completed.returncode,
    }


def normalize_command(command: str) -> str:
    return " ".join(command.strip().split())


def build_summary(command: str, steps: list[dict]) -> dict:
    scan = load_json(SCAN_OUTPUT_PATH)
    issues = load_json(ISSUE_OUTPUT_PATH)
    daily_report = load_json(DAILY_REPORT_JSON_PATH)

    return {
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "mode": "dry-run",
        "openclaw_profile": OPENCLAW_PROFILE,
        "openclaw_gateway_port": OPENCLAW_GATEWAY_PORT,
        "command": command,
        "steps": steps,
        "enabled_count": scan.get("enabled_count", 0),
        "total_target_count": scan.get("total_target_count", 0),
        "total_not_met_count": scan.get("total_not_met_count", 0),
        "pending_issue_create_count": issues.get("pending_create_count", 0),
        "existing_issue_skip_count": issues.get("existing_skip_count", 0),
        "skipped_target_record_count": sum(
            person.get("skipped_target_record_count", 0)
            for person in scan.get("people", [])
        ),
        "skipped_video_record_count": sum(
            person.get("skipped_video_record_count", 0)
            for person in scan.get("people", [])
        ),
        "outputs": {
            "scan": str(SCAN_OUTPUT_PATH),
            "issue_followups": str(ISSUE_OUTPUT_PATH),
            "daily_report_json": str(DAILY_REPORT_JSON_PATH),
            "daily_report_md": str(DAILY_REPORT_MD_PATH),
            "openclaw_result": str(OUTPUT_PATH),
        },
        "daily_report_generated_at": daily_report.get("generated_at", ""),
    }


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="OpenClaw 本地指令适配器，默认且仅支持 dry-run。")
    parser.add_argument("command", help="OpenClaw 指令，例如：/扫描 视频生产")
    parser.add_argument("--apply", action="store_true", help="安全占位：OpenClaw 指令入口当前拒绝真实写回。")
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    command = normalize_command(args.command)

    if args.apply:
        fail("OpenClaw 指令入口当前只支持 dry-run，不允许真实写回飞书。")

    if command not in SUPPORTED_COMMANDS:
        fail("不支持的 OpenClaw 指令", {"command": command, "supported_commands": sorted(SUPPORTED_COMMANDS)})

    print(
        f"[INFO] OpenClaw profile={OPENCLAW_PROFILE} gateway_port={OPENCLAW_GATEWAY_PORT} "
        f"command={command}"
    )
    print("[INFO] dry-run 模式：不会执行目标表写回，不会写入 05_问题跟进表。")

    steps = [
        run_step("scan_video_production", ["scripts/scan_video_production.py"]),
        run_step("generate_issue_followups", ["scripts/generate_issue_followups.py"]),
        run_step("generate_daily_report", ["scripts/generate_daily_report.py"]),
    ]
    summary = build_summary(command, steps)

    OUTPUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT_PATH.write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")

    print(
        "[OK] OpenClaw dry-run 完成："
        f"启用人员 {summary['enabled_count']}，"
        f"目标行 {summary['total_target_count']}，"
        f"未达标 {summary['total_not_met_count']}，"
        f"待创建问题 {summary['pending_issue_create_count']}，"
        f"已存在问题跳过 {summary['existing_issue_skip_count']}"
    )
    print(f"[OK] 已写入：{OUTPUT_PATH}")


if __name__ == "__main__":
    main()

