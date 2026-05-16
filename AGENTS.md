# AGENTS.md

## Project Goal

This project builds a TikTok / ecommerce operations control center on top of OpenClaw and Feishu Bitable.

The current phase is intentionally narrow: run the short-video production scan first, verify dry-run results, then add controlled write-back and downstream automation.

## Current Directory

`~/tiktok_ops_workflow`

## Runtime Environment

- OS: WSL Ubuntu
- Python venv: `/home/king/tiktok_ops_workflow/.venv/bin/python`
- OpenClaw profile: `tiktok`
- OpenClaw gateway port: `19789`
- Project dependencies are installed from `requirements.txt`.
- Feishu credentials are loaded from `.env` by scripts through `python-dotenv`.

## Hard Safety Boundaries

- Never modify `.env`.
- Never print `FEISHU_APP_SECRET`.
- Never print `FEISHU_APP_TOKEN`.
- Never delete Feishu records.
- Default mode is always dry-run.
- Real Feishu write-back is only allowed when the user explicitly asks for it and the command requires both `--apply` and a second confirmation parameter implemented by the script.
- Do not run write-back commands during framework or documentation tasks.
- Do not create, update, or delete Feishu tables unless the task explicitly asks for schema/table setup.
- Do not treat disabled people as validation failures when their target/video tables are missing.

## Feishu Bitable Structure

Known tables used by this project:

- `06_人员表映射表`: source of per-person configuration.
- `05_问题跟进表`: future issue tracking sink for unmet targets and blocked work.
- `04_每日短视频目标表_Test`: current enabled target table for dry-run validation.
- `01_短视频运营表_Test`: current enabled short-video operations table for dry-run validation.
- Future one-person target tables for `ZJJ` / `XY` / `MTJ`.
- Future one-person short-video tables for `ZJJ` / `XY` / `MTJ`.

Current API-visible support tables include short-video dictionaries and other ecommerce-operation tables, but the active scan path only depends on the mapping table, one target table, and one short-video table.

## Current Test Scope

- Current test scope is only `Test`.
- `Test` must be enabled: `是否启用=是`.
- `ZJJ` / `XY` / `MTJ` must remain disabled for the current test phase: `是否启用=否`.
- Disabled people are stored in `config/people_table_mapping.json` but their target table and short-video table existence must not be validated.
- Enabled people must have valid target and short-video table names that resolve through `config/feishu_table_ids.json`.

## Run Commands

Activate the Python environment:

```bash
source .venv/bin/activate
```

Refresh Feishu table metadata:

```bash
python scripts/list_feishu_tables.py
```

Read and validate people mapping:

```bash
python scripts/read_people_mapping.py
```

Run the short-video production scan in dry-run mode:

```bash
python scripts/scan_video_production.py
```

Compile-check all scripts after code changes:

```bash
python -m py_compile scripts/*.py
```

## Current Files and Responsibilities

- `scripts/list_feishu_tables.py`: reads Feishu table list and writes `config/feishu_table_ids.json`.
- `scripts/read_people_mapping.py`: reads `06_人员表映射表`, validates enabled people, and writes `config/people_table_mapping.json`.
- `scripts/scan_video_production.py`: reads enabled people, scans target/video tables, computes actual counts, gaps, status, and suggested action; default is dry-run, and target-table write-back requires `--apply --confirm-target-writeback`.
- `scripts/generate_issue_followups.py`: reads the latest scan output and builds `05_问题跟进表` payloads; default is dry-run, and real issue creation requires `--apply --confirm-issue-write`.
- `scripts/generate_daily_report.py`: reads scan and issue dry-run outputs and writes local daily report files.
- `scripts/openclaw_command.py`: local OpenClaw command adapter for `/扫描 视频生产`; runs the dry-run pipeline and rejects `--apply`.
- `scripts/feishu_event_server.py`: Feishu group event handler/mock/HTTP entry; routes `/扫描 视频生产` to `openclaw_command.py`, builds a text reply payload from `outputs/daily_report.md`, supports `POST /feishu/event`, and sends only when explicitly called with `--send-feishu`.
- `scripts/create_missing_tables.py`: table-creation utility for setup only; do not run during normal scan work.
- `config/feishu_table_ids.json`: generated table metadata. Treat credential-like fields as sensitive in user-facing output.
- `config/people_table_mapping.json`: generated people mapping. Current state has one enabled person `Test` and disabled `ZJJ` / `XY` / `MTJ`.
- `outputs/scan_video_production_dry_run.json`: generated dry-run report.
- `outputs/issue_followups_dry_run.json`: generated issue payload dry-run report.
- `outputs/daily_report.json` and `outputs/daily_report.md`: generated local daily reports.
- `outputs/openclaw_command_result.json`: generated local OpenClaw command result summary.
- `outputs/feishu_event_reply_mock.json`: generated Feishu group reply payload for local mock event tests.
- `outputs/feishu_event_seen_messages.json`: local processed `message_id` store used to avoid duplicate handling on Feishu retries.

## Development Habits

- Read current scripts/config/output before changing behavior.
- Preserve dry-run as the default path.
- After every script change, run `python -m py_compile scripts/*.py`.
- At task end, report modified files, commands run, results, and the recommended next task.
- Implementation order:
  1. Dry-run scan.
  2. Target-table write-back.
  3. `05_问题跟进表` insert.
  4. OpenClaw command integration.
- For write-back work, update only the target fields: actual counts, gaps, status, suggested action, and latest statistic time.
- Keep generated outputs small enough to inspect. If a future report grows large, summarize in console and write full JSON to `outputs/`.
