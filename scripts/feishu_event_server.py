import argparse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
import subprocess
import sys
from datetime import datetime
from pathlib import Path
from typing import Any

import requests
from dotenv import load_dotenv


ROOT_DIR = Path(__file__).resolve().parents[1]
ENV_PATH = ROOT_DIR / ".env"
DAILY_REPORT_JSON_PATH = ROOT_DIR / "outputs" / "daily_report.json"
DAILY_REPORT_MD_PATH = ROOT_DIR / "outputs" / "daily_report.md"
ISSUE_FOLLOWUPS_PATH = ROOT_DIR / "outputs" / "issue_followups_dry_run.json"
OPENCLAW_RESULT_PATH = ROOT_DIR / "outputs" / "openclaw_command_result.json"
MOCK_REPLY_OUTPUT_PATH = ROOT_DIR / "outputs" / "feishu_event_reply_mock.json"
SEEN_MESSAGES_PATH = ROOT_DIR / "outputs" / "feishu_event_seen_messages.json"

FEISHU_AUTH_URL = "https://open.feishu.cn/open-apis/auth/v3/tenant_access_token/internal"
FEISHU_SEND_MESSAGE_URL = "https://open.feishu.cn/open-apis/im/v1/messages"
FEISHU_TABLE_LIST_URL = "https://open.feishu.cn/open-apis/bitable/v1/apps/{app_token}/tables"
FEISHU_RECORD_LIST_URL = (
    "https://open.feishu.cn/open-apis/bitable/v1/apps/{app_token}/tables/{table_id}/records"
)
FEISHU_FIELD_LIST_URL = (
    "https://open.feishu.cn/open-apis/bitable/v1/apps/{app_token}/tables/{table_id}/fields"
)
HELP_COMMAND = "/帮助"
STATUS_COMMAND = "/状态"
DAILY_REPORT_TODAY_COMMAND = "/日报 今日"
ISSUE_FOLLOWUPS_TODAY_COMMAND = "/跟进 今日"
PEOPLE_STATUS_COMMAND = "/人员 状态"
TABLE_CHECK_COMMAND = "/表检查"
SCAN_VIDEO_COMMAND = "/扫描 视频生产"
DETAIL_STATUS_COMMAND = "/详情 状态"
PRODUCT_CARD_STATUS_COMMAND = "/商品卡 状态"
OPS_OVERVIEW_COMMAND = "/运营总览"
DETAIL_STATUS_OUTPUT_PATH = ROOT_DIR / "outputs" / "stage8a_detail_status.json"
PRODUCT_CARD_STATUS_OUTPUT_PATH = ROOT_DIR / "outputs" / "stage8a_product_card_status.json"
OPS_OVERVIEW_OUTPUT_PATH = ROOT_DIR / "outputs" / "stage8a_ops_overview.json"
DETAIL_TABLE_NAME = "02_详情制作表"
PRODUCT_CARD_TABLE_NAME = "03_商品卡运营表"
PRODUCT_CARD_XY_TABLE_NAME = "03_商品卡运营表_XY"
DETAIL_REQUIRED_FIELDS = ["产品ID", "负责人", "状态"]
PRODUCT_CARD_REQUIRED_FIELDS = ["产品ID", "负责人", "商品卡状态"]
DETAIL_FIELD_ALIASES = {
    "产品ID": ["产品ID", "产品ID|SKU", "商品ID", "SPU", "SKU", "商品编号", "产品编号", "product_id"],
    "负责人": ["负责人", "运营人", "执行人", "制作人", "owner"],
    "状态": ["状态", "详情状态", "制作状态", "当前状态", "完成状态", "物料状态", "审核状态", "上线状态", "status"],
}
PRODUCT_CARD_FIELD_ALIASES = {
    "产品ID": ["产品ID", "商品ID", "SPU", "SKU", "商品编号", "产品编号", "product_id"],
    "负责人": ["负责人", "运营人", "执行人", "商品负责人", "owner"],
    "商品卡状态": ["商品卡状态", "状态", "当前状态", "运营状态", "上架状态", "完成状态", "status"],
}
BASE_REQUIRED_TABLES = [
    "06_人员表映射表",
    "05_问题跟进表",
    "04_每日短视频目标表_Test",
    "01_短视频运营表_Test",
]
FUTURE_PERSON_CODES = {"ZJJ", "XY", "MTJ"}
SUPPORTED_COMMANDS = {
    HELP_COMMAND,
    "帮助",
    STATUS_COMMAND,
    "状态",
    DAILY_REPORT_TODAY_COMMAND,
    "日报 今日",
    ISSUE_FOLLOWUPS_TODAY_COMMAND,
    "跟进 今日",
    PEOPLE_STATUS_COMMAND,
    "人员 状态",
    TABLE_CHECK_COMMAND,
    "表检查",
    SCAN_VIDEO_COMMAND,
    "扫描 视频生产",
    DETAIL_STATUS_COMMAND,
    "详情 状态",
    PRODUCT_CARD_STATUS_COMMAND,
    "商品卡 状态",
    OPS_OVERVIEW_COMMAND,
    "运营总览",
}
OPENCLAW_ROUTER_PROFILE = "tiktok-vps"
OPENCLAW_ROUTER_SESSION_ID = "feishu_tiktok_ops"
OPENCLAW_ROUTER_TIMEOUT_SECONDS = 30
ACTION_HELP = "help"
ACTION_STATUS = "status"
ACTION_DAILY_REPORT_TODAY = "daily_report_today"
ACTION_ISSUE_FOLLOWUPS_TODAY = "issue_followups_today"
ACTION_PEOPLE_STATUS = "people_status"
ACTION_TABLE_CHECK = "table_check"
ACTION_SCAN_VIDEO_PRODUCTION = "scan_video_production"
ACTION_DETAIL_STATUS = "detail_status"
ACTION_PRODUCT_CARD_STATUS = "product_card_status"
ACTION_OPS_OVERVIEW = "ops_overview"
ACTION_UNKNOWN = "unknown"
SUPPORTED_ACTIONS = {
    ACTION_HELP,
    ACTION_STATUS,
    ACTION_DAILY_REPORT_TODAY,
    ACTION_ISSUE_FOLLOWUPS_TODAY,
    ACTION_PEOPLE_STATUS,
    ACTION_TABLE_CHECK,
    ACTION_SCAN_VIDEO_PRODUCTION,
    ACTION_DETAIL_STATUS,
    ACTION_PRODUCT_CARD_STATUS,
    ACTION_OPS_OVERVIEW,
    ACTION_UNKNOWN,
}
OPENCLAW_ROUTING_TEXT_KEYS = (
    "text",
    "output",
    "message",
    "content",
    "finalAssistantVisibleText",
)
OPENCLAW_ROUTING_CONTAINER_KEYS = ("meta", "result", "data")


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


def load_optional_json(path: Path, default: dict) -> dict:
    if not path.exists():
        return default
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return default
    return data if isinstance(data, dict) else default


def write_json(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def require_env(name: str) -> str:
    value = os.getenv(name, "").strip()
    if not value:
        fail(f".env 缺少字段：{name}")
    return value


def request_json(method: str, url: str, **kwargs: Any) -> dict:
    try:
        response = requests.request(method, url, timeout=30, **kwargs)
    except requests.RequestException as exc:
        fail("请求飞书接口失败", {"url": url, "exception": str(exc)})

    try:
        data = response.json()
    except ValueError:
        fail("飞书接口返回非 JSON", {"status_code": response.status_code, "text": response.text[:500]})

    if response.status_code != 200 or data.get("code") != 0:
        fail("飞书接口返回错误", data)

    return data


def get_tenant_access_token(app_id: str, app_secret: str) -> str:
    data = request_json(
        "POST",
        FEISHU_AUTH_URL,
        json={
            "app_id": app_id,
            "app_secret": app_secret,
        },
    )
    token = data.get("tenant_access_token")
    if not token:
        fail("tenant_access_token 为空", data)
    return token


def send_feishu_text_message(chat_id: str, text: str) -> str:
    if not chat_id:
        fail("真实发送飞书消息需要 event 中包含 chat_id。")

    load_dotenv(ENV_PATH)
    app_id = require_env("FEISHU_APP_ID")
    app_secret = require_env("FEISHU_APP_SECRET")
    token = get_tenant_access_token(app_id, app_secret)
    headers = {
        "Authorization": f"Bearer {token}",
        "Content-Type": "application/json; charset=utf-8",
    }
    data = request_json(
        "POST",
        FEISHU_SEND_MESSAGE_URL,
        headers=headers,
        params={"receive_id_type": "chat_id"},
        json={
            "receive_id": chat_id,
            "msg_type": "text",
            "content": json.dumps({"text": text}, ensure_ascii=False),
        },
    )
    return str(data.get("data", {}).get("message_id", "")).strip()


def headers(token: str) -> dict:
    return {
        "Authorization": f"Bearer {token}",
        "Content-Type": "application/json; charset=utf-8",
    }


def normalize_command(text: str) -> str:
    return " ".join(text.strip().split())


def normalize_value(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, str):
        return value.strip()
    if isinstance(value, bool):
        return "是" if value else "否"
    if isinstance(value, (int, float)):
        return str(value).strip()
    if isinstance(value, list):
        return ", ".join(part for part in (normalize_value(item) for item in value) if part).strip()
    if isinstance(value, dict):
        for key in ["text", "name", "value", "title", "link", "url"]:
            if key in value and value[key] is not None:
                return normalize_value(value[key])
        return json.dumps(value, ensure_ascii=False)
    return str(value).strip()


def is_enabled_value(value: Any) -> bool:
    return normalize_value(value).strip().lower() in {"是", "启用", "true", "yes", "y", "1", "enabled"}


def is_supported_scan_command(text: str) -> bool:
    return normalize_command(text) in {SCAN_VIDEO_COMMAND, "扫描 视频生产"}


def build_openclaw_routing_prompt(text: str) -> str:
    return (
        "你是 TikTok / ecommerce operations 飞书消息路由器。\n"
        "你只能输出一个 JSON 对象，不能输出解释、Markdown、代码块或额外文本。\n"
        "允许的 JSON 只有以下几类：\n"
        '{"action":"help","normalized_command":"/帮助"}\n'
        '{"action":"status","normalized_command":"/状态"}\n'
        '{"action":"daily_report_today","normalized_command":"/日报 今日"}\n'
        '{"action":"issue_followups_today","normalized_command":"/跟进 今日"}\n'
        '{"action":"people_status","normalized_command":"/人员 状态"}\n'
        '{"action":"table_check","normalized_command":"/表检查"}\n'
        '{"action":"scan_video_production","normalized_command":"/扫描 视频生产"}\n'
        '{"action":"detail_status","normalized_command":"/详情 状态"}\n'
        '{"action":"product_card_status","normalized_command":"/商品卡 状态"}\n'
        '{"action":"ops_overview","normalized_command":"/运营总览"}\n'
        '{"action":"unknown","normalized_command":""}\n'
        "当消息明确请求帮助、状态、今日日报、今日跟进、人员状态、表检查、扫描视频生产、详情状态、商品卡状态或运营总览时，输出对应 action。\n"
        "其它任何消息都输出 unknown。\n"
        "不要输出 apply，不要透传 --apply，不要触发任何真实写表动作。\n"
        f"飞书消息：{json.dumps(text, ensure_ascii=False)}"
    )


def load_openclaw_json_from_text(text: str) -> Any:
    text = text.strip()
    if not text:
        raise ValueError("empty OpenClaw routing response")

    try:
        return json.loads(text)
    except json.JSONDecodeError:
        decoder = json.JSONDecoder()
        for start, char in enumerate(text):
            if char != "{":
                continue
            try:
                data, _ = decoder.raw_decode(text[start:])
            except json.JSONDecodeError:
                continue
            if isinstance(data, dict):
                return data
        raise


def normalize_openclaw_routing_data(data: Any, depth: int = 0) -> dict | None:
    if depth > 10:
        return None

    if isinstance(data, str):
        if not data.strip():
            return None
        try:
            return normalize_openclaw_routing_data(load_openclaw_json_from_text(data), depth + 1)
        except json.JSONDecodeError:
            return None

    if isinstance(data, list):
        for item in data:
            parsed = normalize_openclaw_routing_data(item, depth + 1)
            if parsed is not None:
                return parsed
        return None

    if not isinstance(data, dict):
        return None

    action = str(data.get("action", "")).strip()
    if action in SUPPORTED_ACTIONS:
        normalized_command = str(data.get("normalized_command", "")).strip()
        normalized_by_action = {
            ACTION_HELP: HELP_COMMAND,
            ACTION_STATUS: STATUS_COMMAND,
            ACTION_DAILY_REPORT_TODAY: DAILY_REPORT_TODAY_COMMAND,
            ACTION_ISSUE_FOLLOWUPS_TODAY: ISSUE_FOLLOWUPS_TODAY_COMMAND,
            ACTION_PEOPLE_STATUS: PEOPLE_STATUS_COMMAND,
            ACTION_TABLE_CHECK: TABLE_CHECK_COMMAND,
            ACTION_SCAN_VIDEO_PRODUCTION: SCAN_VIDEO_COMMAND,
            ACTION_DETAIL_STATUS: DETAIL_STATUS_COMMAND,
            ACTION_PRODUCT_CARD_STATUS: PRODUCT_CARD_STATUS_COMMAND,
            ACTION_OPS_OVERVIEW: OPS_OVERVIEW_COMMAND,
            ACTION_UNKNOWN: "",
        }
        normalized_command = normalized_by_action[action]
        return {
            "action": action,
            "normalized_command": normalized_command,
        }

    for key in OPENCLAW_ROUTING_TEXT_KEYS:
        parsed = normalize_openclaw_routing_data(data.get(key), depth + 1)
        if parsed is not None:
            return parsed

    payloads = data.get("payloads")
    if isinstance(payloads, list):
        for payload in payloads:
            if not isinstance(payload, dict):
                continue
            for key in ("text", "content"):
                parsed = normalize_openclaw_routing_data(payload.get(key), depth + 1)
                if parsed is not None:
                    return parsed

    for key in OPENCLAW_ROUTING_CONTAINER_KEYS:
        parsed = normalize_openclaw_routing_data(data.get(key), depth + 1)
        if parsed is not None:
            return parsed

    if action:
        raise ValueError(f"unsupported OpenClaw action: {action}")

    return None


def parse_openclaw_routing_json(raw_text: str) -> dict:
    data = load_openclaw_json_from_text(raw_text)
    parsed = normalize_openclaw_routing_data(data)
    if parsed is None:
        raise ValueError("OpenClaw routing response is not a supported JSON object")
    return parsed


def hardcoded_route_message(text: str) -> dict:
    command = normalize_command(text)
    if command in {HELP_COMMAND, "帮助"}:
        return {
            "action": ACTION_HELP,
            "normalized_command": HELP_COMMAND,
        }
    if command in {STATUS_COMMAND, "状态"}:
        return {
            "action": ACTION_STATUS,
            "normalized_command": STATUS_COMMAND,
        }
    if command in {DAILY_REPORT_TODAY_COMMAND, "日报 今日"}:
        return {
            "action": ACTION_DAILY_REPORT_TODAY,
            "normalized_command": DAILY_REPORT_TODAY_COMMAND,
        }
    if command in {ISSUE_FOLLOWUPS_TODAY_COMMAND, "跟进 今日"}:
        return {
            "action": ACTION_ISSUE_FOLLOWUPS_TODAY,
            "normalized_command": ISSUE_FOLLOWUPS_TODAY_COMMAND,
        }
    if command in {PEOPLE_STATUS_COMMAND, "人员 状态"}:
        return {
            "action": ACTION_PEOPLE_STATUS,
            "normalized_command": PEOPLE_STATUS_COMMAND,
        }
    if command in {TABLE_CHECK_COMMAND, "表检查"}:
        return {
            "action": ACTION_TABLE_CHECK,
            "normalized_command": TABLE_CHECK_COMMAND,
        }
    if is_supported_scan_command(text):
        return {
            "action": ACTION_SCAN_VIDEO_PRODUCTION,
            "normalized_command": SCAN_VIDEO_COMMAND,
        }
    if command in {DETAIL_STATUS_COMMAND, "详情 状态"}:
        return {
            "action": ACTION_DETAIL_STATUS,
            "normalized_command": DETAIL_STATUS_COMMAND,
        }
    if command in {PRODUCT_CARD_STATUS_COMMAND, "商品卡 状态"}:
        return {
            "action": ACTION_PRODUCT_CARD_STATUS,
            "normalized_command": PRODUCT_CARD_STATUS_COMMAND,
        }
    if command in {OPS_OVERVIEW_COMMAND, "运营总览"}:
        return {
            "action": ACTION_OPS_OVERVIEW,
            "normalized_command": OPS_OVERVIEW_COMMAND,
        }
    return {
        "action": ACTION_UNKNOWN,
        "normalized_command": "",
    }


def route_message_with_openclaw(text: str) -> dict:
    base = {
        "openclaw_routing_enabled": True,
        "openclaw_routing_ok": False,
        "openclaw_action": ACTION_UNKNOWN,
        "normalized_command": "",
        "routing_fallback_used": False,
    }
    prompt = build_openclaw_routing_prompt(text)

    try:
        completed = subprocess.run(
            [
                "openclaw",
                "--profile",
                OPENCLAW_ROUTER_PROFILE,
                "agent",
                "--local",
                "--session-id",
                OPENCLAW_ROUTER_SESSION_ID,
                "--message",
                prompt,
                "--json",
            ],
            cwd=ROOT_DIR,
            text=True,
            capture_output=True,
            check=False,
            timeout=OPENCLAW_ROUTER_TIMEOUT_SECONDS,
        )
        if completed.returncode != 0:
            raise RuntimeError(f"OpenClaw routing exited with code {completed.returncode}")
        parsed = parse_openclaw_routing_json(completed.stdout)
        return {
            **base,
            "openclaw_routing_ok": True,
            "openclaw_action": parsed["action"],
            "normalized_command": parsed["normalized_command"],
        }
    except Exception as exc:
        fallback = hardcoded_route_message(text)
        return {
            **base,
            "openclaw_action": fallback["action"],
            "normalized_command": fallback["normalized_command"],
            "routing_fallback_used": True,
            "routing_error": str(exc),
        }


def extract_message_text(event: dict) -> str:
    message = event.get("event", {}).get("message", {})
    content = message.get("content", "")
    if isinstance(content, str):
        try:
            parsed = json.loads(content)
        except json.JSONDecodeError:
            return content.strip()
        return str(parsed.get("text", "")).strip()
    if isinstance(content, dict):
        return str(content.get("text", "")).strip()
    return ""


def extract_chat_id(event: dict) -> str:
    return str(event.get("event", {}).get("message", {}).get("chat_id", "")).strip()


def extract_message_id(event: dict) -> str:
    return str(event.get("event", {}).get("message", {}).get("message_id", "")).strip()


def seen_message_ids() -> set[str]:
    data = load_optional_json(SEEN_MESSAGES_PATH, {"message_ids": []})
    values = data.get("message_ids", [])
    if not isinstance(values, list):
        return set()
    return {str(value) for value in values if str(value).strip()}


def remember_message_id(message_id: str) -> None:
    if not message_id:
        return
    current = seen_message_ids()
    current.add(message_id)
    write_json(
        SEEN_MESSAGES_PATH,
        {
            "updated_at": datetime.now().isoformat(timespec="seconds"),
            "message_ids": sorted(current),
        },
    )


def run_openclaw_scan() -> None:
    completed = subprocess.run(
        [sys.executable, "scripts/openclaw_command.py", SCAN_VIDEO_COMMAND],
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
        fail("执行 /扫描 视频生产 dry-run 失败", {"returncode": completed.returncode})


def run_daily_report_generation() -> None:
    completed = subprocess.run(
        [sys.executable, "scripts/generate_daily_report.py"],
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
        fail("执行 /日报 今日 dry-run 日报生成失败", {"returncode": completed.returncode})


def load_feishu_read_context() -> tuple[str, str]:
    load_dotenv(ENV_PATH)
    app_id = require_env("FEISHU_APP_ID")
    app_secret = require_env("FEISHU_APP_SECRET")
    app_token = require_env("FEISHU_APP_TOKEN")
    token = get_tenant_access_token(app_id, app_secret)
    return app_token, token


def list_feishu_tables_readonly(app_token: str, token: str) -> list[dict]:
    tables = []
    page_token = ""
    while True:
        params = {"page_size": 100}
        if page_token:
            params["page_token"] = page_token
        data = request_json(
            "GET",
            FEISHU_TABLE_LIST_URL.format(app_token=app_token),
            headers=headers(token),
            params=params,
        )
        payload = data.get("data", {})
        for item in payload.get("items", []):
            name = normalize_value(item.get("name"))
            table_id = normalize_value(item.get("table_id"))
            if name and table_id:
                tables.append({
                    "name": name,
                    "table_id": table_id,
                    "revision": item.get("revision"),
                })
        if not payload.get("has_more"):
            break
        page_token = normalize_value(payload.get("page_token"))
        if not page_token:
            fail("飞书表列表分页返回 has_more=true 但 page_token 为空")
    return tables


def list_feishu_records_readonly(app_token: str, table_id: str, token: str) -> list[dict]:
    records = []
    page_token = ""
    while True:
        params = {"page_size": 500}
        if page_token:
            params["page_token"] = page_token
        data = request_json(
            "GET",
            FEISHU_RECORD_LIST_URL.format(app_token=app_token, table_id=table_id),
            headers=headers(token),
            params=params,
        )
        payload = data.get("data", {})
        items = payload.get("items", [])
        if isinstance(items, list):
            records.extend(items)
        if not payload.get("has_more"):
            break
        page_token = normalize_value(payload.get("page_token"))
        if not page_token:
            fail("飞书记录列表分页返回 has_more=true 但 page_token 为空")
    return records


def list_feishu_fields_readonly(app_token: str, table_id: str, token: str) -> list[dict]:
    fields = []
    page_token = ""
    while True:
        params = {"page_size": 100}
        if page_token:
            params["page_token"] = page_token
        data = request_json(
            "GET",
            FEISHU_FIELD_LIST_URL.format(app_token=app_token, table_id=table_id),
            headers=headers(token),
            params=params,
        )
        payload = data.get("data", {})
        items = payload.get("items", [])
        if isinstance(items, list):
            fields.extend(items)
        if not payload.get("has_more"):
            break
        page_token = normalize_value(payload.get("page_token"))
        if not page_token:
            fail("飞书字段列表分页返回 has_more=true 但 page_token 为空")
    return fields


def field_name(field: dict) -> str:
    return normalize_value(field.get("field_name") or field.get("name"))


def status_counts_from_records(records: list[dict], status_field_name: str) -> dict:
    counts: dict[str, int] = {}
    for record in records:
        fields = record.get("fields", {})
        if not isinstance(fields, dict):
            fields = {}
        status = normalize_value(fields.get(status_field_name)) or "未填写"
        counts[status] = counts.get(status, 0) + 1
    return dict(sorted(counts.items(), key=lambda item: item[0]))


def match_field_aliases(field_names: list[str], field_aliases: dict[str, list[str]]) -> dict[str, str]:
    normalized_field_by_name = {name.strip().lower(): name for name in field_names if name.strip()}
    matched = {}
    for canonical_name, aliases in field_aliases.items():
        matched[canonical_name] = ""
        for alias in aliases:
            field_name = normalized_field_by_name.get(alias.strip().lower())
            if field_name:
                matched[canonical_name] = field_name
                break
    return matched


def product_card_field_structure_abnormal(field_alias_matched: dict[str, str]) -> bool:
    return all(not field_alias_matched.get(name, "") for name in PRODUCT_CARD_REQUIRED_FIELDS)


def build_stage8a_table_status(
    table_id_by_name: dict[str, str],
    app_token: str,
    token: str,
    table_name: str,
    required_fields: list[str],
    status_field_name: str,
    field_aliases: dict[str, list[str]],
    output_path: Path,
    extra_table_checks: dict[str, bool] | None = None,
) -> dict:
    table_id = table_id_by_name.get(table_name, "")
    table_exists = bool(table_id)
    field_names: list[str] = []
    records: list[dict] = []

    if table_exists:
        field_names = [
            name
            for name in (field_name(field) for field in list_feishu_fields_readonly(app_token, table_id, token))
            if name
        ]
        records = list_feishu_records_readonly(app_token, table_id, token)

    field_alias_matched = match_field_aliases(field_names, field_aliases) if table_exists else {
        name: "" for name in required_fields
    }
    field_exists = {name: bool(field_alias_matched.get(name, "")) for name in required_fields}
    missing_critical_fields = [name for name in required_fields if not field_exists[name]]
    matched_status_field_name = field_alias_matched.get(status_field_name, "")
    status_counts = (
        status_counts_from_records(records, matched_status_field_name)
        if table_exists and matched_status_field_name
        else {}
    )
    can_enter_auto_statistics = bool(table_exists and not missing_critical_fields)
    blockers = []
    if not table_exists:
        blockers.append(f"{table_name} 不存在")
    if missing_critical_fields:
        blockers.append(f"缺失关键字段：{', '.join(missing_critical_fields)}")
    if table_name == PRODUCT_CARD_TABLE_NAME and product_card_field_structure_abnormal(field_alias_matched):
        blockers.append("03_商品卡运营表字段结构异常，疑似导入表头错误，建议重建或手动重命名字段")

    result = {
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "mode": "read-only",
        "table_name": table_name,
        "table_exists": table_exists,
        "record_count": len(records) if table_exists else 0,
        "required_fields": required_fields,
        "field_alias_matched": field_alias_matched,
        "field_exists": field_exists,
        "status_field_name": status_field_name,
        "matched_status_field_name": matched_status_field_name,
        "status_counts": status_counts,
        "missing_critical_fields": missing_critical_fields,
        "can_enter_auto_statistics": can_enter_auto_statistics,
        "blockers": blockers,
        "extra_table_checks": extra_table_checks or {},
        "safety": {
            "read_only": True,
            "writes_feishu": False,
            "creates_tables": False,
            "deletes_records": False,
        },
    }
    write_json(output_path, result)
    return result


def read_detail_status_snapshot(
    context: tuple[str, str, dict[str, str]] | None = None,
) -> dict:
    if context is None:
        app_token, token = load_feishu_read_context()
        tables = list_feishu_tables_readonly(app_token, token)
        table_id_by_name = {table["name"]: table["table_id"] for table in tables}
    else:
        app_token, token, table_id_by_name = context

    return build_stage8a_table_status(
        table_id_by_name=table_id_by_name,
        app_token=app_token,
        token=token,
        table_name=DETAIL_TABLE_NAME,
        required_fields=DETAIL_REQUIRED_FIELDS,
        status_field_name="状态",
        field_aliases=DETAIL_FIELD_ALIASES,
        output_path=DETAIL_STATUS_OUTPUT_PATH,
    )


def read_product_card_status_snapshot(
    context: tuple[str, str, dict[str, str]] | None = None,
) -> dict:
    if context is None:
        app_token, token = load_feishu_read_context()
        tables = list_feishu_tables_readonly(app_token, token)
        table_id_by_name = {table["name"]: table["table_id"] for table in tables}
    else:
        app_token, token, table_id_by_name = context

    return build_stage8a_table_status(
        table_id_by_name=table_id_by_name,
        app_token=app_token,
        token=token,
        table_name=PRODUCT_CARD_TABLE_NAME,
        required_fields=PRODUCT_CARD_REQUIRED_FIELDS,
        status_field_name="商品卡状态",
        field_aliases=PRODUCT_CARD_FIELD_ALIASES,
        output_path=PRODUCT_CARD_STATUS_OUTPUT_PATH,
        extra_table_checks={
            PRODUCT_CARD_XY_TABLE_NAME: PRODUCT_CARD_XY_TABLE_NAME in table_id_by_name,
        },
    )


def read_people_status_snapshot() -> dict:
    app_token, token = load_feishu_read_context()
    tables = list_feishu_tables_readonly(app_token, token)
    table_id_by_name = {table["name"]: table["table_id"] for table in tables}
    mapping_table_id = table_id_by_name.get("06_人员表映射表")
    if not mapping_table_id:
        fail("找不到 06_人员表映射表，无法读取人员状态。")

    records = list_feishu_records_readonly(app_token, mapping_table_id, token)
    people = []
    enabled_count = 0
    disabled_count = 0

    for record in records:
        fields = record.get("fields", {})
        if not isinstance(fields, dict):
            fields = {}
        person_code = normalize_value(fields.get("人员代号"))
        person_name = normalize_value(fields.get("人员姓名"))
        enabled = is_enabled_value(fields.get("是否启用"))
        target_table_name = normalize_value(fields.get("目标表名"))
        video_table_name = normalize_value(fields.get("短视频表名"))
        target_exists = bool(target_table_name and table_id_by_name.get(target_table_name))
        video_exists = bool(video_table_name and table_id_by_name.get(video_table_name))
        can_enter_multi_enable = bool(person_code and person_name and target_exists and video_exists)

        if enabled:
            enabled_count += 1
        else:
            disabled_count += 1

        people.append({
            "person_code": person_code,
            "person_name": person_name,
            "enabled": enabled,
            "target_table_name": target_table_name,
            "video_table_name": video_table_name,
            "target_exists": target_exists,
            "video_exists": video_exists,
            "can_enter_multi_enable": can_enter_multi_enable,
        })

    people.sort(key=lambda item: (item["person_code"] not in {"Test", "ZJJ", "XY", "MTJ"}, item["person_code"]))
    return {
        "table_count": len(tables),
        "enabled_count": enabled_count,
        "disabled_count": disabled_count,
        "people": people,
        "table_id_by_name": table_id_by_name,
    }


def yes_no(value: bool) -> str:
    return "是" if value else "否"


def daily_report_summary(max_rows: int = 12) -> str:
    if not DAILY_REPORT_MD_PATH.exists():
        fail(f"日报不存在：{DAILY_REPORT_MD_PATH}")

    lines = DAILY_REPORT_MD_PATH.read_text(encoding="utf-8").splitlines()
    summary_lines = []
    for line in lines:
        stripped = line.strip()
        if not stripped:
            continue
        summary_lines.append(stripped)
        if len(summary_lines) >= max_rows:
            break
    return "\n".join(summary_lines)


def build_text_reply(text: str) -> dict:
    return {
        "msg_type": "text",
        "content": {
            "text": text,
        },
    }


def build_help_reply() -> dict:
    text = (
        "当前支持的飞书群指令：\n"
        "- /帮助：查看支持指令和安全边界\n"
        "- /状态：查看服务状态摘要\n"
        "- /日报 今日：生成或读取本地今日日报摘要\n"
        "- /跟进 今日：读取本地待跟进 dry-run 摘要\n"
        "- /人员 状态：读取人员映射和绑定表存在性\n"
        "- /表检查：检查 Stage 7 前置表是否齐全\n"
        "- /扫描 视频生产：运行短视频生产 dry-run 扫描链路\n\n"
        "- /详情 状态：只读检查 02_详情制作表\n"
        "- /商品卡 状态：只读检查 03_商品卡运营表\n"
        "- /运营总览：汇总短视频、详情制作、商品卡运营\n\n"
        "当前群入口只支持 dry-run/只读；不支持 --apply，不写目标表，不写 02/03/05/06 表。"
    )
    return build_text_reply(text)


def build_status_reply() -> dict:
    text = (
        "服务状态摘要：\n"
        "- 飞书事件服务已接入\n"
        "- OpenClaw local agent 路由已启用\n"
        "- 当前只启用 Test\n"
        "- ZJJ / XY / MTJ 多人员暂缓\n"
        "- 群入口 dry-run\n"
        "- Stage 7 前置检查指令已接入：/人员 状态、/表检查\n"
        "- Stage 8A 只读指令已接入：/详情 状态、/商品卡 状态、/运营总览\n"
        "- 不透传 --apply，不写目标表，不写 02/03/05/06 表"
    )
    return build_text_reply(text)


def build_daily_report_today_reply() -> dict:
    report = load_json(DAILY_REPORT_JSON_PATH)
    summary = daily_report_summary()
    text = (
        "今日日报 dry-run 摘要：\n"
        f"目标行：{report.get('total_target_count', 0)}\n"
        f"未达标：{report.get('total_not_met_count', 0)}\n"
        f"待创建问题：{report.get('pending_issue_create_count', 0)}\n"
        f"已存在问题跳过：{report.get('existing_issue_skip_count', 0)}\n\n"
        f"{summary}\n\n"
        "说明：本指令只生成或读取本地 outputs/daily_report.md，不写飞书表，不写 05_问题跟进表。"
    )
    return build_text_reply(text)


def issue_followups_summary(max_items: int = 8) -> str:
    issues = load_json(ISSUE_FOLLOWUPS_PATH)
    lines = [
        "今日待跟进 dry-run 摘要：",
        f"问题 payload 总数：{issues.get('total_issue_payloads', 0)}",
        f"待创建问题：{issues.get('pending_create_count', 0)}",
        f"已存在问题跳过：{issues.get('existing_skip_count', 0)}",
    ]

    issue_items = issues.get("issues", [])
    if isinstance(issue_items, list) and issue_items:
        lines.append("")
        lines.append("明细：")
        for issue in issue_items[:max_items]:
            if not isinstance(issue, dict):
                continue
            fields = issue.get("fields") if isinstance(issue.get("fields"), dict) else {}
            description = fields.get("问题说明", "")
            lines.append(
                f"- {issue.get('issue_id', '')} | {issue.get('action', '')} | "
                f"{issue.get('person_code', '')} | {issue.get('product_id', '')} | {description}"
            )
        if len(issue_items) > max_items:
            lines.append(f"- 其余 {len(issue_items) - max_items} 条已省略")

    lines.append("")
    lines.append("说明：本指令只读取 outputs/issue_followups_dry_run.json，不真实写入 05_问题跟进表。")
    return "\n".join(lines)


def build_issue_followups_today_reply() -> dict:
    return build_text_reply(issue_followups_summary())


def build_people_status_reply() -> dict:
    snapshot = read_people_status_snapshot()
    lines = [
        "人员状态 dry-run 摘要：",
        f"已启用人员数量：{snapshot['enabled_count']}",
        f"禁用人员数量：{snapshot['disabled_count']}",
        "",
        "人员明细：",
    ]
    for person in snapshot["people"]:
        lines.append(
            f"- {person['person_code']} | {person['person_name']} | "
            f"是否启用={yes_no(person['enabled'])} | "
            f"目标表={person['target_table_name'] or '未配置'} | 目标表存在={yes_no(person['target_exists'])} | "
            f"短视频表={person['video_table_name'] or '未配置'} | 短视频表存在={yes_no(person['video_exists'])} | "
            f"可进入多人启用={yes_no(person['can_enter_multi_enable'])}"
        )
    lines.extend([
        "",
        "规则：禁用人员只展示，不进入扫描；启用人员必须校验目标表和短视频表存在。",
        "说明：本指令只读取 06_人员表映射表和飞书表列表，不修改映射表，不写任何飞书表。",
    ])
    return build_text_reply("\n".join(lines))


def configured_future_people_tables(people: list[dict]) -> list[str]:
    names = []
    for person in people:
        if person.get("person_code") not in FUTURE_PERSON_CODES:
            continue
        for key in ("target_table_name", "video_table_name"):
            table_name = person.get(key, "")
            if table_name:
                names.append(table_name)
    return names


def build_table_check_reply() -> dict:
    snapshot = read_people_status_snapshot()
    table_id_by_name = snapshot["table_id_by_name"]
    required_tables = list(BASE_REQUIRED_TABLES)
    for table_name in configured_future_people_tables(snapshot["people"]):
        if table_name not in required_tables:
            required_tables.append(table_name)

    missing_tables = [table_name for table_name in required_tables if table_name not in table_id_by_name]
    base_missing = [table_name for table_name in BASE_REQUIRED_TABLES if table_name not in table_id_by_name]
    future_missing = [table_name for table_name in missing_tables if table_name not in BASE_REQUIRED_TABLES]
    continue_items = []
    blocking_items = []

    if base_missing:
        blocking_items.append(f"必要表缺失：{', '.join(base_missing)}")
    else:
        continue_items.append("Test 当前 dry-run 必要表齐全")

    if future_missing:
        blocking_items.append(f"多人启用前缺失绑定表：{', '.join(future_missing)}")
    else:
        continue_items.append("ZJJ / XY / MTJ 已配置绑定表均存在")

    if snapshot["enabled_count"] == 1:
        continue_items.append("当前仍为 Test-only，可继续 dry-run 扫描")
    else:
        blocking_items.append(f"当前启用人员数为 {snapshot['enabled_count']}，需人工确认是否仍符合当前阶段")

    lines = [
        "表检查 dry-run 摘要：",
        f"表总数：{snapshot['table_count']}",
        f"必要表是否齐全：{yes_no(not base_missing)}",
        f"缺失表清单：{', '.join(missing_tables) if missing_tables else '无'}",
        "",
        "可继续项：",
    ]
    lines.extend([f"- {item}" for item in continue_items] or ["- 无"])
    lines.append("")
    lines.append("阻塞项：")
    lines.extend([f"- {item}" for item in blocking_items] or ["- 无"])
    lines.extend([
        "",
        "说明：本指令只读取飞书多维表列表和人员映射，不创建表，不启用多人，不写任何飞书表。",
    ])
    return build_text_reply("\n".join(lines))


def format_status_counts(status_counts: dict) -> str:
    if not status_counts:
        return "无"
    return "，".join(f"{status}={count}" for status, count in status_counts.items())


def build_detail_status_reply() -> dict:
    snapshot = read_detail_status_snapshot()
    lines = [
        "详情制作表只读摘要：",
        f"表名：{DETAIL_TABLE_NAME}",
        f"表是否存在：{yes_no(snapshot['table_exists'])}",
        f"记录总数：{snapshot['record_count']}",
        f"产品ID 字段是否存在：{yes_no(snapshot['field_exists'].get('产品ID', False))}",
        f"负责人字段是否存在：{yes_no(snapshot['field_exists'].get('负责人', False))}",
        f"状态字段是否存在：{yes_no(snapshot['field_exists'].get('状态', False))}",
        f"按状态统计数量：{format_status_counts(snapshot['status_counts'])}",
        f"缺失关键字段清单：{', '.join(snapshot['missing_critical_fields']) if snapshot['missing_critical_fields'] else '无'}",
        f"是否可进入后续自动统计：{yes_no(snapshot['can_enter_auto_statistics'])}",
        "",
        "说明：本指令只读 02_详情制作表，不写表、不创建表、不删除记录。",
    ]
    return build_text_reply("\n".join(lines))


def build_product_card_status_reply() -> dict:
    snapshot = read_product_card_status_snapshot()
    xy_exists = snapshot.get("extra_table_checks", {}).get(PRODUCT_CARD_XY_TABLE_NAME, False)
    lines = [
        "商品卡运营表只读摘要：",
        f"主链路表名：{PRODUCT_CARD_TABLE_NAME}",
        f"表是否存在：{yes_no(snapshot['table_exists'])}",
        f"记录总数：{snapshot['record_count']}",
        f"产品ID 字段是否存在：{yes_no(snapshot['field_exists'].get('产品ID', False))}",
        f"负责人字段是否存在：{yes_no(snapshot['field_exists'].get('负责人', False))}",
        f"商品卡状态字段是否存在：{yes_no(snapshot['field_exists'].get('商品卡状态', False))}",
        f"按状态统计数量：{format_status_counts(snapshot['status_counts'])}",
        f"缺失关键字段清单：{', '.join(snapshot['missing_critical_fields']) if snapshot['missing_critical_fields'] else '无'}",
        f"是否可进入后续自动统计：{yes_no(snapshot['can_enter_auto_statistics'])}",
        f"{PRODUCT_CARD_XY_TABLE_NAME} 是否存在：{yes_no(xy_exists)}",
        "",
        "说明：本指令只读 03_商品卡运营表；如存在 03_商品卡运营表_XY，也只检查存在性，不纳入主链路。",
    ]
    return build_text_reply("\n".join(lines))


def build_scan_reply(command: str) -> dict:
    result = load_json(OPENCLAW_RESULT_PATH)
    summary = daily_report_summary()
    text = (
        f"已完成 {command} dry-run。\n"
        f"启用人员：{result.get('enabled_count', 0)}\n"
        f"目标行：{result.get('total_target_count', 0)}\n"
        f"未达标：{result.get('total_not_met_count', 0)}\n"
        f"待创建问题：{result.get('pending_issue_create_count', 0)}\n"
        f"已存在问题跳过：{result.get('existing_issue_skip_count', 0)}\n\n"
        f"{summary}"
    )
    return build_text_reply(text)


def short_video_overview() -> dict:
    if OPENCLAW_RESULT_PATH.exists():
        result = load_json(OPENCLAW_RESULT_PATH)
        return {
            "cache_available": True,
            "cache_source": str(OPENCLAW_RESULT_PATH),
            "enabled_count": result.get("enabled_count", 0),
            "total_target_count": result.get("total_target_count", 0),
            "total_not_met_count": result.get("total_not_met_count", 0),
            "pending_issue_create_count": result.get("pending_issue_create_count", 0),
            "existing_issue_skip_count": result.get("existing_issue_skip_count", 0),
            "skipped_target_record_count": result.get("skipped_target_record_count", 0),
            "skipped_video_record_count": result.get("skipped_video_record_count", 0),
            "generated_at": result.get("generated_at", ""),
        }

    if DAILY_REPORT_JSON_PATH.exists():
        result = load_json(DAILY_REPORT_JSON_PATH)
        people = result.get("people", [])
        if not isinstance(people, list):
            people = []
        return {
            "cache_available": True,
            "cache_source": str(DAILY_REPORT_JSON_PATH),
            "enabled_count": len(people),
            "total_target_count": result.get("total_target_count", 0),
            "total_not_met_count": result.get("total_not_met_count", 0),
            "pending_issue_create_count": result.get("pending_issue_create_count", 0),
            "existing_issue_skip_count": result.get("existing_issue_skip_count", 0),
            "skipped_target_record_count": sum(
                person.get("skipped_target_record_count", 0) for person in people if isinstance(person, dict)
            ),
            "skipped_video_record_count": sum(
                person.get("skipped_video_record_count", 0) for person in people if isinstance(person, dict)
            ),
            "generated_at": result.get("generated_at", ""),
        }

    return {
        "cache_available": False,
        "cache_source": "",
        "enabled_count": 0,
        "total_target_count": 0,
        "total_not_met_count": 0,
        "pending_issue_create_count": 0,
        "existing_issue_skip_count": 0,
        "skipped_target_record_count": 0,
        "skipped_video_record_count": 0,
        "generated_at": "",
        "message": "短视频摘要暂无缓存，请先执行 /扫描 视频生产",
    }


def build_ops_overview_snapshot() -> dict:
    app_token, token = load_feishu_read_context()
    tables = list_feishu_tables_readonly(app_token, token)
    table_id_by_name = {table["name"]: table["table_id"] for table in tables}
    context = (app_token, token, table_id_by_name)
    detail = read_detail_status_snapshot(context)
    product_card = read_product_card_status_snapshot(context)
    short_video = short_video_overview()

    blockers = []
    if not short_video["cache_available"]:
        blockers.append(short_video["message"])
    elif short_video["total_not_met_count"]:
        blockers.append(f"短视频未达标 {short_video['total_not_met_count']} 条")
    if detail["blockers"]:
        blockers.extend(f"详情制作：{item}" for item in detail["blockers"])
    if product_card["blockers"]:
        blockers.extend(f"商品卡运营：{item}" for item in product_card["blockers"])

    next_steps = []
    if not short_video["cache_available"]:
        next_steps.append("先执行 /扫描 视频生产 刷新短视频 dry-run 缓存")
    elif short_video["pending_issue_create_count"]:
        next_steps.append("人工确认后再走 05_问题跟进表 apply 写入")
    elif short_video["total_not_met_count"]:
        next_steps.append("检查已存在问题并继续推进短视频补产")
    if detail["can_enter_auto_statistics"]:
        next_steps.append("可设计详情制作自动统计规则")
    else:
        next_steps.append("先补齐详情制作表关键字段")
    if product_card["can_enter_auto_statistics"]:
        next_steps.append("可设计商品卡运营自动统计规则")
    else:
        next_steps.append("先补齐商品卡运营表关键字段")

    snapshot = {
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "mode": "dry-run/read-only",
        "short_video_cache_source": short_video["cache_source"],
        "short_video": short_video,
        "detail_status": detail,
        "product_card_status": product_card,
        "blockers": blockers,
        "next_steps": next_steps,
        "safety": {
            "writes_detail_table": False,
            "writes_product_card_table": False,
            "writes_issue_table": False,
            "writes_people_mapping_table": False,
            "passes_apply": False,
            "creates_tables": False,
            "deletes_records": False,
        },
    }
    write_json(OPS_OVERVIEW_OUTPUT_PATH, snapshot)
    return snapshot


def build_ops_overview_reply() -> dict:
    snapshot = build_ops_overview_snapshot()
    short_video = snapshot["short_video"]
    detail = snapshot["detail_status"]
    product_card = snapshot["product_card_status"]
    lines = [
        "运营总览 dry-run / 只读摘要：",
        "",
        "短视频：",
        f"- 缓存状态：{yes_no(short_video['cache_available'])}",
    ]
    if short_video["cache_available"]:
        lines.extend([
            f"- 当前目标：{short_video['total_target_count']}",
            f"- 未达标：{short_video['total_not_met_count']}",
            f"- 待创建问题：{short_video['pending_issue_create_count']}",
            f"- 已存在问题：{short_video['existing_issue_skip_count']}",
        ])
    else:
        lines.append(f"- {short_video['message']}")
    lines.extend([
        "",
        "详情制作：",
        f"- 表存在：{yes_no(detail['table_exists'])}",
        f"- 记录总数：{detail['record_count']}",
        f"- 状态统计：{format_status_counts(detail['status_counts'])}",
        f"- 缺失关键字段：{', '.join(detail['missing_critical_fields']) if detail['missing_critical_fields'] else '无'}",
        f"- 可进入后续自动统计：{yes_no(detail['can_enter_auto_statistics'])}",
        "",
        "商品卡运营：",
        f"- 表存在：{yes_no(product_card['table_exists'])}",
        f"- 记录总数：{product_card['record_count']}",
        f"- 状态统计：{format_status_counts(product_card['status_counts'])}",
        f"- 缺失关键字段：{', '.join(product_card['missing_critical_fields']) if product_card['missing_critical_fields'] else '无'}",
        f"- 可进入后续自动统计：{yes_no(product_card['can_enter_auto_statistics'])}",
        "",
        "当前阻塞项：",
    ])
    lines.extend([f"- {item}" for item in snapshot["blockers"]] or ["- 无"])
    lines.append("")
    lines.append("下一步建议：")
    lines.extend([f"- {item}" for item in snapshot["next_steps"]] or ["- 无"])
    lines.extend([
        "",
        "说明：本指令只读短视频缓存，并只读 02/03 表；不写 02/03/05/06 表，不透传 --apply。",
    ])
    return build_text_reply("\n".join(lines))


def handle_message_text(text: str) -> dict:
    routing = route_message_with_openclaw(text)
    action = routing["openclaw_action"]
    normalized_command = routing["normalized_command"]

    if action == ACTION_HELP:
        return {
            "handled": True,
            "command": normalized_command,
            **routing,
            "reply": build_help_reply(),
        }

    if action == ACTION_STATUS:
        return {
            "handled": True,
            "command": normalized_command,
            **routing,
            "reply": build_status_reply(),
        }

    if action == ACTION_DAILY_REPORT_TODAY:
        run_daily_report_generation()
        return {
            "handled": True,
            "command": normalized_command,
            **routing,
            "reply": build_daily_report_today_reply(),
        }

    if action == ACTION_ISSUE_FOLLOWUPS_TODAY:
        return {
            "handled": True,
            "command": normalized_command,
            **routing,
            "reply": build_issue_followups_today_reply(),
        }

    if action == ACTION_PEOPLE_STATUS:
        return {
            "handled": True,
            "command": normalized_command,
            **routing,
            "reply": build_people_status_reply(),
        }

    if action == ACTION_TABLE_CHECK:
        return {
            "handled": True,
            "command": normalized_command,
            **routing,
            "reply": build_table_check_reply(),
        }

    if action == ACTION_DETAIL_STATUS:
        return {
            "handled": True,
            "command": normalized_command,
            **routing,
            "reply": build_detail_status_reply(),
        }

    if action == ACTION_PRODUCT_CARD_STATUS:
        return {
            "handled": True,
            "command": normalized_command,
            **routing,
            "reply": build_product_card_status_reply(),
        }

    if action == ACTION_OPS_OVERVIEW:
        return {
            "handled": True,
            "command": normalized_command,
            **routing,
            "reply": build_ops_overview_reply(),
        }

    if action != ACTION_SCAN_VIDEO_PRODUCTION:
        return {
            "handled": False,
            "reason": "unsupported_command",
            "command": normalize_command(text),
            **routing,
            "reply": None,
        }

    run_openclaw_scan()
    return {
        "handled": True,
        "command": normalized_command,
        **routing,
        "reply": build_scan_reply(normalized_command),
    }


def handle_event(event: dict) -> dict:
    if "challenge" in event:
        return {
            "handled": True,
            "type": "url_verification",
            "response": {"challenge": event["challenge"]},
        }

    text = extract_message_text(event)
    result = handle_message_text(text)
    result["chat_id"] = extract_chat_id(event)
    result["message_id"] = extract_message_id(event)
    result["received_text"] = text
    return result


def maybe_send_feishu_reply(result: dict, send_feishu: bool) -> tuple[bool, str]:
    if not send_feishu:
        return False, ""
    if not result.get("handled"):
        return False, ""
    if result.get("type") == "url_verification":
        return False, ""
    reply = result.get("reply") or {}
    reply_text = (reply.get("content") or {}).get("text", "")
    sent_message_id = send_feishu_text_message(result.get("chat_id", ""), reply_text)
    return True, sent_message_id


def build_output(result: dict, send_feishu: bool, sent_to_feishu: bool, sent_message_id: str) -> dict:
    routing_defaults = {
        "openclaw_routing_enabled": False,
        "openclaw_routing_ok": False,
        "openclaw_action": ACTION_UNKNOWN,
        "normalized_command": "",
        "routing_fallback_used": False,
    }
    return {
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "mode": "send-feishu" if send_feishu else "mock",
        "sent_to_feishu": sent_to_feishu,
        "sent_message_id": sent_message_id,
        **routing_defaults,
        **result,
    }


def write_event_output(output: dict) -> None:
    write_json(MOCK_REPLY_OUTPUT_PATH, output)


def process_event(event: dict, send_feishu: bool) -> dict:
    if "challenge" in event:
        output = build_output(handle_event(event), send_feishu, False, "")
        write_event_output(output)
        return output

    message_id = extract_message_id(event)
    if message_id and message_id in seen_message_ids():
        output = build_output(
            {
                "handled": True,
                "duplicate": True,
                "chat_id": extract_chat_id(event),
                "message_id": message_id,
                "received_text": extract_message_text(event),
                "reply": None,
            },
            send_feishu,
            False,
            "",
        )
        write_event_output(output)
        return output

    result = handle_event(event)
    sent_to_feishu, sent_message_id = maybe_send_feishu_reply(result, send_feishu)
    if result.get("handled") and message_id:
        remember_message_id(message_id)

    output = build_output(result, send_feishu, sent_to_feishu, sent_message_id)
    write_event_output(output)
    return output


def process_mock_text(text: str) -> dict:
    result = handle_message_text(text)
    result["chat_id"] = "mock_chat_id"
    result["message_id"] = "mock_message_id"
    result["received_text"] = text
    output = build_output(result, False, False, "")
    write_event_output(output)
    return output


def serve_http(host: str, port: int, send_feishu: bool) -> None:
    class FeishuEventHandler(BaseHTTPRequestHandler):
        def _send_json(self, status_code: int, payload: dict) -> None:
            body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
            self.send_response(status_code)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_POST(self) -> None:
            if self.path != "/feishu/event":
                self._send_json(404, {"error": "not_found"})
                return

            try:
                length = int(self.headers.get("Content-Length", "0"))
                body = self.rfile.read(length).decode("utf-8")
                event = json.loads(body) if body else {}
            except Exception as exc:
                self._send_json(400, {"error": "invalid_json", "detail": str(exc)})
                return

            try:
                output = process_event(event, send_feishu)
            except SystemExit as exc:
                self._send_json(500, {"error": "handler_failed", "code": exc.code})
                return
            except Exception as exc:
                self._send_json(500, {"error": "handler_failed", "detail": str(exc)})
                return

            if output.get("type") == "url_verification":
                self._send_json(200, output.get("response", {}))
                return

            self._send_json(200, {"code": 0, "msg": "ok", "data": output})

        def log_message(self, format: str, *args: Any) -> None:
            print(f"[HTTP] {self.address_string()} - {format % args}")

    server = ThreadingHTTPServer((host, port), FeishuEventHandler)
    print(
        f"[INFO] 飞书事件 HTTP 服务启动：http://{host}:{port}/feishu/event "
        f"send_feishu={send_feishu}"
    )
    print("[INFO] 默认 dry-run，不会透传 --apply；只有 --send-feishu 会发送摘要文本。")
    server.serve_forever()


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="飞书群机器人事件处理入口，本地 mock 默认不发送真实消息。")
    parser.add_argument("--mock-text", help="本地 mock 一条群消息文本，例如：/扫描 视频生产")
    parser.add_argument("--event-file", help="从 JSON 文件读取飞书 event payload 做本地处理")
    parser.add_argument("--serve", action="store_true", help="启动 HTTP server，提供 POST /feishu/event。")
    parser.add_argument("--host", default="127.0.0.1", help="HTTP server 监听地址。")
    parser.add_argument("--port", type=int, default=8787, help="HTTP server 监听端口。")
    parser.add_argument("--send-feishu", action="store_true", help="真实发送日报摘要到 event.chat_id。仍只运行 dry-run pipeline。")
    parser.add_argument("--apply", action="store_true", help="安全占位：当前入口不允许真实发送或真实写回。")
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    if args.apply:
        fail("飞书群机器人入口当前只允许本地 dry-run/mock，不允许真实发送或真实写回。")
    if args.send_feishu and args.mock_text:
        fail("--send-feishu 只能配合 --event-file 使用，避免 mock 消息误发。")
    if args.serve and (args.mock_text or args.event_file):
        fail("--serve 不能与 --mock-text 或 --event-file 同时使用。")

    if args.serve:
        serve_http(args.host, args.port, args.send_feishu)
        return

    if args.mock_text:
        output = process_mock_text(args.mock_text)
    elif args.event_file:
        output = process_event(load_json(Path(args.event_file)), args.send_feishu)
    else:
        fail("请提供 --mock-text、--event-file 或 --serve。")

    print(json.dumps(output, ensure_ascii=False, indent=2))
    print(f"[OK] 已写入：{MOCK_REPLY_OUTPUT_PATH}")


if __name__ == "__main__":
    main()
