# Development Framework

## 1. Overall Architecture

The project is a Python-based operations control layer for TikTok / ecommerce workflows. It uses Feishu Bitable as the operational database and will later use OpenClaw as the command/action interface.

Current active path:

1. Load Feishu credentials from `.env`.
2. Read Feishu table metadata into local config.
3. Read `06_人员表映射表`.
4. Keep only enabled people.
5. Scan each enabled person's target table and short-video table.
6. Produce a dry-run report with actual counts, gaps, status, and OpenClaw suggested action.
7. Generate `05_问题跟进表` issue payloads in dry-run mode.
8. Generate local daily report JSON/Markdown.

The current project is not a deployment service yet. It is a set of guarded operational scripts with generated config and output files.

## 2. Data Flow

`scripts/list_feishu_tables.py`

- Input: `.env` Feishu app credentials.
- Reads: Feishu Bitable table list API.
- Output: `config/feishu_table_ids.json`.
- Purpose: map table names to table IDs before any per-table operation.

`scripts/read_people_mapping.py`

- Input: `.env`, `config/feishu_table_ids.json`, `06_人员表映射表`.
- Reads: mapping records from Feishu.
- Output: `config/people_table_mapping.json`.
- Purpose: decide which people are enabled and resolve each enabled person's target/video table IDs.

`scripts/scan_video_production.py`

- Input: `.env`, `config/people_table_mapping.json`, enabled target/video tables.
- Reads: target rows and short-video operation rows from Feishu.
- Output: `outputs/scan_video_production_dry_run.json`.
- Purpose: compute production progress by `日期 + 产品ID`.
- Default mode is dry-run.
- Target write-back requires `--apply --confirm-target-writeback`.

`scripts/generate_issue_followups.py`

- Input: `.env`, `config/feishu_table_ids.json`, `config/people_table_mapping.json`, `outputs/scan_video_production_dry_run.json`.
- Reads: `05_问题跟进表` schema and existing `问题ID` values for idempotency.
- Output: `outputs/issue_followups_dry_run.json`.
- Purpose: build deterministic issue payloads for rows where `today_status=未达标`.
- Default mode is dry-run.
- Real issue creation requires `--apply --confirm-issue-write`.

`scripts/generate_daily_report.py`

- Input: `outputs/scan_video_production_dry_run.json`, `outputs/issue_followups_dry_run.json`.
- Output: `outputs/daily_report.json`, `outputs/daily_report.md`.
- Purpose: generate a local human-readable daily report.
- This script does not write Feishu and rejects `--apply`.

`scripts/openclaw_command.py`

- Input: command string such as `/扫描 视频生产`.
- Output: `outputs/openclaw_command_result.json`.
- Purpose: local OpenClaw command adapter that runs the guarded dry-run pipeline.
- Uses OpenClaw profile `tiktok` and gateway port `19789` as project metadata.
- Runs `scan_video_production.py`, `generate_issue_followups.py`, and `generate_daily_report.py` in dry-run mode.
- Rejects `--apply`; future real write paths must stay behind explicit confirmation parameters.

`scripts/feishu_event_server.py`

- Input: Feishu group message text or event JSON.
- Output: `outputs/feishu_event_reply_mock.json`.
- Purpose: local Feishu group robot event handler/mock entry.
- Routes `/扫描 视频生产` to `python scripts/openclaw_command.py "/扫描 视频生产"`.
- Routes `/帮助`, `/状态`, `/日报 今日`, `/跟进 今日`, `/人员 状态`, and `/表检查` to local dry-run-only reply handlers.
- Builds text reply payloads from service metadata, Feishu read-only table/mapping checks, `outputs/daily_report.md`, `outputs/daily_report.json`, `outputs/issue_followups_dry_run.json`, and OpenClaw summary counts.
- Default mode does not send real Feishu group messages.
- Real group reply requires `--send-feishu --event-file <event.json>`.
- HTTP server mode is started with `--serve --host 0.0.0.0 --port 8787` and exposes `POST /feishu/event`.
- HTTP server mode also defaults to dry-run; real group reply requires starting the server with `--send-feishu`.
- Real group reply uses `FEISHU_APP_ID` and `FEISHU_APP_SECRET` to get `tenant_access_token`, then calls Feishu `im/v1/messages` with `receive_id_type=chat_id`.
- Rejects `--apply` to prevent real send/write actions from this entry.

Future data flow:

1. Dry-run report is verified.
2. Target rows are patched back with calculated fields.
3. Unmet rows create issue records in `05_问题跟进表`.
4. OpenClaw receives commands such as `/扫描 视频生产` and triggers the same guarded pipeline.
5. Daily report generation summarizes current status for operators.

## 3. Feishu Bitable Notes

Core tables:

- `06_人员表映射表`: controls person code, name, target table name, short-video table name, enabled flag, default owner, notify target, and notes.
- `04_每日短视频目标表_Test`: current test target table.
- `01_短视频运营表_Test`: current test short-video operations table.
- `05_问题跟进表`: future issue tracking table.

Current known test configuration:

- Enabled: `Test`.
- Disabled: `ZJJ`, `XY`, `MTJ`.
- Disabled people are not required to have existing target tables.
- `ZJJ` / `XY` / `MTJ` short-video tables already appear in the table list, but their future per-person target tables may not exist yet and must not block Test scans while disabled.

Scan matching key:

- Target table rows are matched to short-video rows by normalized `日期 + 产品ID`.
- Date field candidates: `日期`, `拍摄日期`, `创建日期`.
- Product ID field candidates: `产品ID`, `产品ID|SKU`, `商品ID`, `产品编号`.

Status fields currently recognized in short-video rows:

- Script status candidates: `脚本状态`, `素材状态`.
- Video status candidates: `成片状态`, `视频状态`, `素材状态`.
- Publish status candidates: `发布状态`.

Done statuses:

- Script done: `已出脚本`, `已出Prompt`, `已成片`, `已质检`, `已发布`.
- Video done: `已成片`, `已质检`, `已发布`.
- Publish done: `已发布`.

## 4. Python Script Modules

`scripts/list_feishu_tables.py`

- Loads `.env`.
- Requires `FEISHU_APP_ID`, `FEISHU_APP_SECRET`, `FEISHU_APP_TOKEN`.
- Calls tenant token API and table-list API.
- Writes table metadata.
- This is read-only against Feishu.

`scripts/read_people_mapping.py`

- Loads `.env`.
- Requires table metadata from `config/feishu_table_ids.json`.
- Reads `06_人员表映射表`.
- Requires fields: `人员代号`, `人员姓名`, `目标表名`, `短视频表名`, `是否启用`.
- Validates table existence only for enabled people.
- Writes `config/people_table_mapping.json`.
- This is read-only against Feishu.

`scripts/scan_video_production.py`

- Loads `.env`.
- Reads enabled people from `config/people_table_mapping.json`.
- Reads target and short-video records from Feishu.
- Computes:
  - `actual_script_count`
  - `actual_video_count`
  - `actual_publish_count`
  - `script_gap`
  - `video_gap`
  - `publish_gap`
  - `today_status`
  - `openclaw_suggested_action`
- Writes `outputs/scan_video_production_dry_run.json`.
- Default dry-run writes local JSON and does not mutate Feishu.
- `--apply` without `--confirm-target-writeback` is blocked.
- `--apply --confirm-target-writeback` updates only target-table whitelist fields after manual confirmation.

`scripts/generate_issue_followups.py`

- Loads `.env`.
- Reads the latest short-video scan output.
- Reads `05_问题跟进表` fields and existing records to prevent duplicate issue IDs.
- Builds deterministic IDs in the form `ISSUE-SVP-{person}-{yyyymmdd}-{product}`.
- Writes `outputs/issue_followups_dry_run.json`.
- `--apply` without `--confirm-issue-write` is blocked.
- `--apply --confirm-issue-write` creates only missing issue records after manual confirmation.

`scripts/generate_daily_report.py`

- Does not load `.env`.
- Reads scan and issue dry-run outputs.
- Writes `outputs/daily_report.json` and `outputs/daily_report.md`.
- Rejects `--apply` because report generation is local-only.

`scripts/openclaw_command.py`

- Accepts `/扫描 视频生产`.
- Runs the same dry-run pipeline as the CLI scripts.
- Writes `outputs/openclaw_command_result.json`.
- Reports enabled count, target count, unmet count, pending issue creates, existing issue skips, skipped target rows, skipped video rows, and output paths.
- Rejects `--apply` to avoid accidental real Feishu mutation from the command adapter.

`scripts/feishu_event_server.py`

- Accepts local mock text through `--mock-text`.
- Accepts Feishu event JSON through `--event-file`.
- Accepts Feishu HTTP event callbacks through `--serve`.
- Handles URL verification payloads with `challenge`.
- Extracts group message text from Feishu event payload shape `event.message.content`.
- Extracts `chat_id` and `message_id` from Feishu event payload shape `event.message`.
- Stores processed `message_id` values in `outputs/feishu_event_seen_messages.json` to avoid duplicate handling on Feishu retries.
- Routes `/帮助`, `/状态`, `/日报 今日`, `/跟进 今日`, `/人员 状态`, `/表检查`, and `/扫描 视频生产`.
- `/日报 今日` only regenerates/reads local daily report files and does not write Feishu.
- `/跟进 今日` only reads `outputs/issue_followups_dry_run.json` and does not write `05_问题跟进表`.
- `/人员 状态` only reads `06_人员表映射表` and the Feishu table list; disabled people are displayed but not scanned.
- `/表检查` only reads the Feishu table list and mapping rows needed to check Stage 7 prerequisites.
- Unsupported messages return `handled=false` and do not reply.
- `--send-feishu` is blocked with `--mock-text`; it only works with `--event-file`.
- `--send-feishu` sends only the daily report summary text and never passes apply flags to downstream scripts.

`scripts/create_missing_tables.py`

- Setup helper for creating known missing base tables.
- It calls Feishu table create API.
- Do not run unless the task explicitly asks for table creation/setup.

## 5. Completed State

- Table-list script exists and has produced `config/feishu_table_ids.json`.
- Mapping script exists and has produced `config/people_table_mapping.json`.
- Current mapping output shows `enabled_count=1` and `disabled_count=3`.
- Enabled person is `Test`.
- Disabled people are `ZJJ`, `XY`, `MTJ`.
- Dry-run scan script exists and has produced `outputs/scan_video_production_dry_run.json`.
- Target-table write-back is implemented and was manually verified in Feishu.
- Issue follow-up dry-run generation is implemented and has produced `outputs/issue_followups_dry_run.json`.
- Real `05_问题跟进表` insert was manually verified; subsequent dry-run reports the two issue IDs as existing skips.
- Local daily report generation is implemented and has produced `outputs/daily_report.json` and `outputs/daily_report.md`.
- Local OpenClaw command adapter is implemented and has produced `outputs/openclaw_command_result.json`.
- Local Feishu group robot event handler/mock entry is implemented and has produced `outputs/feishu_event_reply_mock.json`.
- Latest inspected dry-run output shows:
  - enabled people: 1
  - target rows matched: 2
  - unmet rows: 2
  - skipped target records: 0
  - skipped video records: 0

## 6. Incomplete State

- OpenClaw gateway/service registration is not implemented; current Stage 6A is a local command adapter.
- Feishu event webhook deployment is ready for local HTTP testing through `POST /feishu/event`; production exposure/tunneling is still an external deployment step.
- Multi-person production scan is not active because `ZJJ` / `XY` / `MTJ` are disabled.
- Deployment, scheduling, logging rotation, and process supervision are not implemented.

## 7. Risk Boundaries

- Do not print credentials or token values in final answers or logs.
- Do not modify `.env`.
- Do not delete Feishu records.
- Do not write to Feishu unless the active task explicitly requests it.
- Real write-back must require `--apply` plus a second confirmation parameter.
- Write-back must patch only whitelisted fields.
- Issue insertion must be idempotent by deterministic issue key before it is allowed in apply mode.
- Table creation script is potentially mutating and must stay outside normal task flow.
- Generated config files may contain sensitive identifiers; summarize them instead of dumping them.

## 8. Extension Roadmap

1. Implement target-table write-back with strict field whitelist and dry-run diff output.
2. Add a confirmation parameter such as `--confirm-write-back`.
3. Add issue generation for unmet rows.
4. Add idempotent insert/update behavior for `05_问题跟进表`.
5. Generate a daily Markdown/JSON report under `outputs/`.
6. Add OpenClaw command handler for `/扫描 视频生产`.
7. Enable `ZJJ` / `XY` / `MTJ` one by one after their target tables exist and pass dry-run.
8. Add scheduled execution and process supervision.
