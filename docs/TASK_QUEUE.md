# Task Queue

## Stage 0: Environment And Table Reading

Status: completed.

- Goal: verify Python environment and Feishu table-list access.
- Input: `.env`, Feishu Bitable app access, `scripts/list_feishu_tables.py`.
- Output: `config/feishu_table_ids.json`.
- Allowed: read Feishu table list, update generated local config.
- Forbidden: modifying `.env`, printing secrets or app token, creating/deleting tables during normal verification.
- Acceptance command: `python scripts/list_feishu_tables.py`.
- Completion standard: command succeeds and generated config contains required table names including `06_人员表映射表`, `05_问题跟进表`, `04_每日短视频目标表_Test`, and `01_短视频运营表_Test`.

## Stage 1: People Mapping Read

Status: completed, reconfirm before expanding people.

- Goal: read enabled/disabled people from `06_人员表映射表`.
- Input: `config/feishu_table_ids.json`, `06_人员表映射表`.
- Output: `config/people_table_mapping.json`.
- Allowed: read mapping records, validate required fields, validate table existence for enabled people only.
- Forbidden: failing because disabled `ZJJ` / `XY` / `MTJ` target tables are missing, modifying mapping rows, writing Feishu records.
- Acceptance command: `python scripts/read_people_mapping.py`.
- Completion standard: output shows `Test` enabled, `ZJJ` / `XY` / `MTJ` disabled, and no validation error for disabled people.

## Stage 2: `scan_video_production.py` Dry-Run

Status: completed, reconfirm after source data changes.

- Goal: scan short-video production progress without writing Feishu.
- Input: `config/people_table_mapping.json`, enabled target table, enabled short-video table.
- Output: `outputs/scan_video_production_dry_run.json`.
- Allowed: read target rows, read short-video rows, compute actual counts/gaps/status/suggested action, write local output JSON.
- Forbidden: passing `--apply`, patching target rows, writing `05_问题跟进表`.
- Acceptance command: `python scripts/scan_video_production.py`.
- Completion standard: command prints dry-run mode, writes output JSON, reports enabled count, target count, unmet count, and skipped-record counts.

## Stage 3: Target Table Write-Back

Status: completed, manually verified in real Feishu write-back.

- Goal: write scan results back to target rows.
- Input: dry-run scan result and enabled target records.
- Output: patched target table fields only.
- Allowed: update `实际脚本数`, `实际成片数`, `实际发布数`, `脚本缺口`, `成片缺口`, `发布缺口`, `今日状态`, `OpenClaw建议动作`, `最近统计时间`.
- Forbidden: updating target goals, deleting records, creating records, changing product/date fields, writing without `--apply` and second confirmation parameter.
- Acceptance command: first `python scripts/scan_video_production.py`, then an apply command only after implementation and explicit user approval.
- Completion standard: dry-run shows exact patch payloads; apply mode refuses without confirmation; with confirmation it patches only whitelisted fields and reports record counts.

## Stage 4: `05_问题跟进表` Insert

Status: completed, manually verified in real Feishu insert.

- Goal: create or update issue rows for unmet target rows.
- Input: scan result rows where `today_status=未达标`.
- Output: issue rows in `05_问题跟进表`.
- Allowed: build deterministic issue IDs, insert new issue rows, optionally update existing open issues after idempotency logic exists.
- Forbidden: duplicate issues for the same date/person/product/problem, deleting issue rows, writing without `--apply` and second confirmation parameter.
- Acceptance command: `python scripts/generate_issue_followups.py`.
- Safety command: `python scripts/generate_issue_followups.py --apply`.
- Completion standard: dry-run lists issue payloads; `--apply` without `--confirm-issue-write` is blocked; apply mode is designed to skip existing deterministic issue IDs and create only missing issues after manual confirmation.

## Stage 5: Daily Report Output

Status: completed for local JSON and Markdown output.

- Goal: produce a human-readable daily operations report.
- Input: scan result JSON and issue summary.
- Output: Markdown and/or JSON report under `outputs/`.
- Allowed: summarize target completion, unmet rows, suggested actions, skipped records.
- Forbidden: writing Feishu records, sending notifications, hiding skipped-record warnings.
- Acceptance command: `python scripts/generate_daily_report.py`.
- Safety command: `python scripts/generate_daily_report.py --apply`.
- Completion standard: report can be read without opening raw JSON and includes totals, per-person status, gaps, and next actions.

## Stage 6: OpenClaw Command Integration `/扫描 视频生产`

Status: completed for local dry-run command adapter and local Feishu event mock routing.

- Goal: trigger the dry-run scan through OpenClaw.
- Input: OpenClaw profile `tiktok`, gateway port `19789`, command `/扫描 视频生产`.
- Output: `outputs/openclaw_command_result.json` plus refreshed scan, issue dry-run, and daily report outputs.
- Allowed: call existing dry-run pipeline, return summary, link to output paths.
- Forbidden: write-back through OpenClaw unless the command includes explicit apply intent and the implemented second confirmation.
- Acceptance command: `python scripts/openclaw_command.py "/扫描 视频生产"`.
- Safety command: `python scripts/openclaw_command.py "/扫描 视频生产" --apply`.
- Completion standard: `/扫描 视频生产` runs the same dry-run logic as the CLI, refreshes local outputs, reports counts consistently, and rejects apply mode.

Stage 6B Feishu group robot mock routing:

- Goal: route Feishu group messages `/帮助`, `/状态`, `/日报 今日`, `/跟进 今日`, `/人员 状态`, `/表检查`, and `/扫描 视频生产` through the dry-run-only command layer.
- Input: Feishu event JSON or mock text.
- Output: `outputs/feishu_event_reply_mock.json`.
- Allowed: parse event text, return help/status text, regenerate/read local daily report, read issue follow-up dry-run output, run Stage 7 read-only table/person prechecks, run local scan dry-run command, build reply payloads from local outputs and read-only Feishu metadata.
- Forbidden: sending real group messages, triggering real Feishu write-back, modifying `.env`, deleting records.
- Acceptance commands:
  - `python scripts/feishu_event_server.py --mock-text "/帮助"`
  - `python scripts/feishu_event_server.py --mock-text "/状态"`
  - `python scripts/feishu_event_server.py --mock-text "/日报 今日"`
  - `python scripts/feishu_event_server.py --mock-text "/跟进 今日"`
  - `python scripts/feishu_event_server.py --mock-text "/人员 状态"`
  - `python scripts/feishu_event_server.py --mock-text "/表检查"`
  - `python scripts/feishu_event_server.py --mock-text "/扫描 视频生产"`
  - `python scripts/feishu_event_server.py --mock-text "你好"`
- Safety command: `python scripts/feishu_event_server.py --mock-text "/扫描 视频生产" --apply`.
- Completion standard: supported commands return `handled=true`, unsupported messages return `handled=false` with no reply, `sent_to_feishu=false`, and `--apply` is rejected.

Stage 6B-2 Feishu group real reply:

- Goal: send the dry-run daily report summary back to the source Feishu group.
- Input: Feishu event JSON with `event.message.message_id`, `event.message.chat_id`, and text content.
- Output: Feishu group text message plus `outputs/feishu_event_reply_mock.json` audit output.
- Allowed: get `tenant_access_token`, call Feishu send message API, send only summary text.
- Forbidden: modifying `.env`, printing secrets, writing target table, writing `05_问题跟进表`, deleting records, sending in mock mode.
- Acceptance command: `python scripts/feishu_event_server.py --event-file <event.json> --send-feishu`.
- Safety commands: `python scripts/feishu_event_server.py --mock-text "/扫描 视频生产" --apply` and `python scripts/feishu_event_server.py --mock-text "/扫描 视频生产" --send-feishu`.
- Completion standard: default/mock mode never sends; real send requires `--send-feishu --event-file`; downstream OpenClaw command remains dry-run only.

Stage 6B-3 Feishu event HTTP callback:

- Goal: receive Feishu event callbacks over HTTP.
- Input: `POST /feishu/event` JSON payload.
- Output: URL verification challenge response, or dry-run command handling response plus local audit output.
- Allowed: parse `message_id`, `chat_id`, and text content; run dry-run command pipeline; store processed `message_id` values locally.
- Forbidden: forwarding `--apply`, writing target table, writing `05_问题跟进表`, deleting records, modifying `.env`.
- Server command: `python scripts/feishu_event_server.py --serve --host 0.0.0.0 --port 8787`.
- Real reply server command: `python scripts/feishu_event_server.py --serve --host 0.0.0.0 --port 8787 --send-feishu`.
- Completion standard: challenge payload returns `{"challenge":"..."}`; repeated `message_id` is marked duplicate and does not rerun the command; default server mode does not send Feishu messages.

## Stage 7: Multi-Person Expansion `ZJJ` / `XY` / `MTJ`

Status: precheck commands added; multi-person enablement not started.

- Goal: expand from Test-only scan to one-person target/video table scans.
- Input: updated `06_人员表映射表`, per-person target tables, existing per-person video tables.
- Output: multi-person mapping config and multi-person scan report.
- Allowed: enable one person at a time, validate their tables, run dry-run before any write-back.
- Forbidden: enabling all people at once without per-person dry-run, requiring disabled people to have target tables, writing production tables during first enablement.
- Acceptance command: `python scripts/read_people_mapping.py` and `python scripts/scan_video_production.py`.
- Completion standard: enabled people all resolve valid target/video tables and dry-run completes with per-person sections.

Stage 7A Feishu group precheck commands:

- Goal: inspect whether people/table prerequisites are ready before enabling ZJJ / XY / MTJ.
- Input: `06_人员表映射表` and the Feishu Bitable table list.
- Output: group reply text plus `outputs/feishu_event_reply_mock.json`.
- Allowed: read mapping rows, read table list, report enabled/disabled people, report configured target/video table existence, report missing tables, continue items, and blockers.
- Forbidden: enabling people, modifying `06_人员表映射表`, creating/updating/deleting tables, writing target rows, writing `05_问题跟进表`, passing `--apply`.
- Acceptance commands:
  - `python scripts/feishu_event_server.py --mock-text "/人员 状态"`
  - `python scripts/feishu_event_server.py --mock-text "/表检查"`
- Completion standard: both commands return `handled=true`, `sent_to_feishu=false`, and no Feishu write APIs are called.

## Stage 8: Deployment And Supervisor

Status: not started.

- Goal: run the workflow reliably on schedule or as a supervised service.
- Input: stable dry-run/write-back scripts, logging policy, runtime environment.
- Output: scheduled job or supervisor configuration.
- Allowed: add non-secret config, logs, health checks, dry-run scheduled mode.
- Forbidden: embedding credentials in service files, running apply mode by default, suppressing failures.
- Acceptance command: service/scheduler status command after implementation.
- Completion standard: process can run unattended in dry-run mode, logs are inspectable, failures are visible, and apply mode remains opt-in.
