# Acceptance Checklist

## 1. `read_people_mapping.py` Acceptance

- Run: `python scripts/list_feishu_tables.py`.
- Run: `python scripts/read_people_mapping.py`.
- Confirm `config/people_table_mapping.json` is regenerated.
- Confirm enabled people currently include only `Test`.
- Confirm disabled people include `ZJJ`, `XY`, and `MTJ`.
- Confirm disabled people do not fail validation when their target table IDs are empty.
- Confirm no `.env` values are printed in the final task response.

## 2. `scan_video_production.py` Dry-Run Acceptance

- Run: `python scripts/scan_video_production.py`.
- Confirm console says dry-run mode and says it will not write target table or `05_问题跟进表`.
- Confirm `outputs/scan_video_production_dry_run.json` is regenerated.
- Confirm output mode is `dry-run`.
- Confirm each enabled person has target/video table names and row counts.
- Confirm every matched row includes actual counts, gaps, `today_status`, and `openclaw_suggested_action`.
- Confirm skipped target/video record counts are present even when zero.
- Confirm `python scripts/scan_video_production.py --apply` still refuses until write-back is intentionally implemented.

## 3. Write-Back Acceptance

- Write-back must not exist as an accidental side effect of dry-run.
- Apply mode must require both `--apply` and a second confirmation parameter.
- Dry-run must print or write the exact patch payload before apply is allowed.
- Only these fields may be patched:
  - `实际脚本数`
  - `实际成片数`
  - `实际发布数`
  - `脚本缺口`
  - `成片缺口`
  - `发布缺口`
  - `今日状态`
  - `OpenClaw建议动作`
  - `最近统计时间`
- Apply output must report attempted, succeeded, failed, and skipped record counts.
- Re-run dry-run after apply and confirm target values match computed results.

## 4. `05_问题跟进表` Insert Acceptance

- Run: `python scripts/generate_issue_followups.py`.
- Run: `python scripts/generate_issue_followups.py --apply`.
- Dry-run must list issue payloads for rows where `today_status=未达标`.
- Each issue must have a deterministic issue ID based on person, date, product, and problem type.
- Apply mode must require both `--apply` and `--confirm-issue-write`.
- Repeated apply must not create duplicate issues.
- Issue records must include source table, source record ID, problem type, problem description, priority, owner, status, suggested action, and next follow-up time when available.
- No issue rows may be deleted by the script.

## 5. Daily Report Acceptance

- Run: `python scripts/generate_daily_report.py`.
- Run: `python scripts/generate_daily_report.py --apply`.
- Confirm `outputs/daily_report.json` is regenerated.
- Confirm `outputs/daily_report.md` is regenerated.
- Confirm report includes total target rows, unmet rows, pending issue count, per-person rows, gaps, and suggested actions.
- Confirm `--apply` is rejected because daily report output is local-only.

## 6. OpenClaw Integration Acceptance

- Run: `python scripts/openclaw_command.py "/扫描 视频生产"`.
- Run: `python scripts/openclaw_command.py "/扫描 视频生产" --apply`.
- Run: `python scripts/feishu_event_server.py --mock-text "/扫描 视频生产"`.
- Run: `python scripts/feishu_event_server.py --mock-text "/扫描 视频生产" --apply`.
- Run: `python scripts/feishu_event_server.py --mock-text "/扫描 视频生产" --send-feishu`.
- Run: `python scripts/feishu_event_server.py --serve --host 0.0.0.0 --port 8787`.
- OpenClaw uses profile `tiktok`.
- Gateway port is `19789`.
- Command `/扫描 视频生产` triggers the same dry-run scan logic as the CLI.
- Command response includes enabled count, target count, unmet count, skipped counts, and output path.
- Confirm `outputs/openclaw_command_result.json` is regenerated.
- Confirm `outputs/feishu_event_reply_mock.json` is regenerated.
- Confirm Feishu mock reply has `handled=true`, `sent_to_feishu=false`, and a text reply built from `outputs/daily_report.md`.
- OpenClaw command must not apply write-back by default.
- Feishu group event entry must not send real messages in mock mode.
- Real Feishu group send must require `--send-feishu --event-file`.
- HTTP server must expose `POST /feishu/event`.
- HTTP server must return URL verification challenge without running command logic.
- HTTP server must store processed `message_id` values in `outputs/feishu_event_seen_messages.json`.
- HTTP server default mode must not send Feishu messages.
- Real Feishu group send requires app permission to send messages to the target chat.
- Any future OpenClaw apply path must require explicit apply intent plus second confirmation.

## 7. Safety Checks

- `.env` is not modified.
- `FEISHU_APP_SECRET` is never printed.
- `FEISHU_APP_TOKEN` is never printed.
- Feishu records are never deleted.
- Default mode is dry-run.
- Mutating scripts require explicit user task scope.
- Real write-back requires `--apply` plus second confirmation.
- Table creation script is not run unless the task explicitly requests setup.
- After code changes, run `python -m py_compile scripts/*.py`.
