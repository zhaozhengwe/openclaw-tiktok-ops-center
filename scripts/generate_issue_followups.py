import argparse
import json
import os
import sys
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

import requests
from dotenv import load_dotenv


ROOT_DIR = Path(__file__).resolve().parents[1]
ENV_PATH = ROOT_DIR / ".env"
TABLE_IDS_PATH = ROOT_DIR / "config" / "feishu_table_ids.json"
PEOPLE_MAPPING_PATH = ROOT_DIR / "config" / "people_table_mapping.json"
SCAN_OUTPUT_PATH = ROOT_DIR / "outputs" / "scan_video_production_dry_run.json"
OUTPUT_PATH = ROOT_DIR / "outputs" / "issue_followups_dry_run.json"

FEISHU_AUTH_URL = "https://open.feishu.cn/open-apis/auth/v3/tenant_access_token/internal"
FEISHU_RECORD_LIST_URL = (
    "https://open.feishu.cn/open-apis/bitable/v1/apps/{app_token}/tables/{table_id}/records"
)
FEISHU_RECORD_CREATE_URL = (
    "https://open.feishu.cn/open-apis/bitable/v1/apps/{app_token}/tables/{table_id}/records"
)
FEISHU_FIELD_LIST_URL = (
    "https://open.feishu.cn/open-apis/bitable/v1/apps/{app_token}/tables/{table_id}/fields"
)

ISSUE_TABLE_NAME = "05_问题跟进表"
ISSUE_REQUIRED_FIELDS = [
    "问题ID",
    "日期",
    "人员代号",
    "人员姓名",
    "来源表",
    "来源ID",
    "问题类型",
    "问题说明",
    "优先级",
    "负责人",
    "处理状态",
    "OpenClaw建议动作",
]
ISSUE_OPTIONAL_FIELDS = [
    "处理结果",
    "下次跟进时间",
    "是否已提醒",
    "备注",
]
FEISHU_TEXT_FIELD_TYPES = {1, "1", "text", "Text", "文本", "multiline", "Multiline", "多行文本"}
FEISHU_NUMBER_FIELD_TYPES = {2, "2", "number", "Number", "数字"}
FEISHU_DATETIME_FIELD_TYPES = {5, "5", "datetime", "DateTime", "date", "Date", "日期"}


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
        json={"app_id": app_id, "app_secret": app_secret},
    )
    token = data.get("tenant_access_token")
    if not token:
        fail("tenant_access_token 为空", data)
    return token


def headers(token: str) -> dict:
    return {
        "Authorization": f"Bearer {token}",
        "Content-Type": "application/json; charset=utf-8",
    }


def list_records(app_token: str, table_id: str, token: str) -> list[dict]:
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
        records.extend(payload.get("items", []))

        if not payload.get("has_more"):
            break
        page_token = payload.get("page_token", "")
        if not page_token:
            fail("飞书分页返回 has_more=true 但 page_token 为空")

    return records


def list_fields(app_token: str, table_id: str, token: str) -> list[dict]:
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
        fields.extend(payload.get("items", []))

        if not payload.get("has_more"):
            break
        page_token = payload.get("page_token", "")
        if not page_token:
            fail("飞书字段分页返回 has_more=true 但 page_token 为空")

    return fields


def create_record(app_token: str, table_id: str, token: str, fields: dict) -> None:
    request_json(
        "POST",
        FEISHU_RECORD_CREATE_URL.format(app_token=app_token, table_id=table_id),
        headers=headers(token),
        json={"fields": fields},
    )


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
        return ", ".join(part for part in (normalize_value(item) for item in value) if part)
    if isinstance(value, dict):
        for key in ["text", "name", "value", "title", "link", "url"]:
            if key in value and value[key] is not None:
                return normalize_value(value[key])
        return json.dumps(value, ensure_ascii=False)
    return str(value).strip()


def field_name(field: dict) -> str:
    return normalize_value(field.get("field_name") or field.get("name"))


def field_type(field: dict) -> Any:
    return field.get("type", field.get("ui_type", ""))


def field_schema_by_name(fields: list[dict]) -> dict:
    schema = {}
    for field in fields:
        name = field_name(field)
        if name:
            schema[name] = field
    return schema


def datetime_to_feishu_millis(value: str) -> int:
    text = normalize_value(value)
    if not text:
        return 0
    for fmt in ("%Y-%m-%dT%H:%M:%S", "%Y-%m-%d %H:%M:%S", "%Y-%m-%d"):
        try:
            return int(datetime.strptime(text[:19], fmt).timestamp() * 1000)
        except ValueError:
            continue
    fail("无法把时间转换为飞书日期字段格式", {"value": value})


def adapt_value(field: str, value: Any, schema: dict) -> Any:
    current_field = schema.get(field)
    if not current_field:
        fail("问题跟进表缺少字段，已停止。", {"field": field})

    current_type = field_type(current_field)
    current_ui_type = current_field.get("ui_type", "")

    if current_type in FEISHU_NUMBER_FIELD_TYPES or current_ui_type in FEISHU_NUMBER_FIELD_TYPES:
        if isinstance(value, (int, float)):
            return value
        try:
            return int(float(normalize_value(value)))
        except ValueError:
            fail("数字字段无法写入非数字值", {"field": field, "value": value})

    if current_type in FEISHU_DATETIME_FIELD_TYPES or current_ui_type in FEISHU_DATETIME_FIELD_TYPES:
        return datetime_to_feishu_millis(normalize_value(value))

    if current_type in FEISHU_TEXT_FIELD_TYPES or current_ui_type in FEISHU_TEXT_FIELD_TYPES:
        return normalize_value(value)

    return normalize_value(value)


def validate_issue_schema(schema: dict) -> None:
    missing = [field for field in ISSUE_REQUIRED_FIELDS if field not in schema]
    if missing:
        fail("05_问题跟进表缺少必要字段，已停止。", {"missing_fields": missing})


def existing_issue_ids(records: list[dict]) -> set[str]:
    issue_ids = set()
    for record in records:
        issue_id = normalize_value(record.get("fields", {}).get("问题ID"))
        if issue_id:
            issue_ids.add(issue_id)
    return issue_ids


def people_by_code(mapping: dict) -> dict:
    people = {}
    for person in mapping.get("people", []) + mapping.get("disabled_people", []):
        code = normalize_value(person.get("person_code"))
        if code:
            people[code] = person
    return people


def issue_id_for(person_code: str, date_text: str, product_id: str) -> str:
    date_part = normalize_value(date_text).replace("-", "")
    product_part = normalize_value(product_id).replace(" ", "_")
    return f"ISSUE-SVP-{person_code}-{date_part}-{product_part}"


def next_followup_date(date_text: str) -> str:
    try:
        return (datetime.strptime(date_text, "%Y-%m-%d").date() + timedelta(days=1)).isoformat()
    except ValueError:
        return ""


def priority_for(row: dict) -> str:
    if row.get("publish_gap", 0) > 0:
        return "高"
    if row.get("video_gap", 0) > 0:
        return "中"
    return "低"


def problem_description(row: dict) -> str:
    return (
        f"{row['date']} 产品 {row['product_id']} 未达标："
        f"脚本缺口 {row['script_gap']}，"
        f"成片缺口 {row['video_gap']}，"
        f"发布缺口 {row['publish_gap']}。"
    )


def build_issue_fields(person: dict, person_report: dict, row: dict, schema: dict) -> dict:
    raw_fields = {
        "问题ID": issue_id_for(person_report["person_code"], row["date"], row["product_id"]),
        "日期": row["date"],
        "人员代号": person_report["person_code"],
        "人员姓名": person_report.get("person_name", ""),
        "来源表": person_report["target_table_name"],
        "来源ID": row["record_id"],
        "问题类型": "短视频生产未达标",
        "问题说明": problem_description(row),
        "优先级": priority_for(row),
        "负责人": normalize_value(person.get("default_owner")) or person_report.get("person_name", ""),
        "处理状态": "待处理",
        "OpenClaw建议动作": row.get("openclaw_suggested_action", ""),
    }

    optional_values = {
        "处理结果": "",
        "下次跟进时间": next_followup_date(row["date"]),
        "是否已提醒": "否",
        "备注": "由短视频生产扫描 dry-run 生成",
    }
    for field, value in optional_values.items():
        if field in schema:
            raw_fields[field] = value

    return {
        field: adapt_value(field, value, schema)
        for field, value in raw_fields.items()
    }


def build_issue_payloads(scan_result: dict, mapping: dict, schema: dict, existing_ids: set[str]) -> list[dict]:
    people = people_by_code(mapping)
    payloads = []

    for person_report in scan_result.get("people", []):
        person_code = normalize_value(person_report.get("person_code"))
        person = people.get(person_code, {})
        for row in person_report.get("rows", []):
            if row.get("today_status") != "未达标":
                continue
            fields = build_issue_fields(person, person_report, row, schema)
            issue_id = fields["问题ID"]
            payloads.append({
                "issue_id": issue_id,
                "record_id": row["record_id"],
                "date": row["date"],
                "person_code": person_code,
                "product_id": row["product_id"],
                "action": "skip_existing" if issue_id in existing_ids else "create",
                "fields": fields,
            })

    payloads.sort(key=lambda item: (item["date"], item["person_code"], item["product_id"], item["issue_id"]))
    return payloads


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="为短视频未达标行生成 05_问题跟进表记录，默认 dry-run。")
    parser.add_argument("--apply", action="store_true", help="真实写入 05_问题跟进表。必须同时传 --confirm-issue-write。")
    parser.add_argument("--confirm-issue-write", action="store_true", help="二次确认：允许创建问题跟进记录。")
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    if args.apply and not args.confirm_issue_write:
        fail("当前版本需要同时传入 --apply --confirm-issue-write 才允许写入 05_问题跟进表。")

    mode = "apply" if args.apply and args.confirm_issue_write else "dry-run"
    scan_result = load_json(SCAN_OUTPUT_PATH)
    mapping = load_json(PEOPLE_MAPPING_PATH)
    table_ids = load_json(TABLE_IDS_PATH)
    table_id_by_name = table_ids.get("table_id_by_name", {})
    issue_table_id = table_id_by_name.get(ISSUE_TABLE_NAME)
    if not issue_table_id:
        fail(f"找不到表：{ISSUE_TABLE_NAME}")

    load_dotenv(ENV_PATH)
    app_id = require_env("FEISHU_APP_ID")
    app_secret = require_env("FEISHU_APP_SECRET")
    app_token = require_env("FEISHU_APP_TOKEN")

    if mode == "dry-run":
        print("[INFO] dry-run 模式：不会写入 05_问题跟进表。")
    else:
        print("[INFO] apply 模式：将只创建不存在的问题跟进记录，不删除记录。")

    token = get_tenant_access_token(app_id, app_secret)
    schema = field_schema_by_name(list_fields(app_token, issue_table_id, token))
    validate_issue_schema(schema)
    existing_ids = existing_issue_ids(list_records(app_token, issue_table_id, token))
    payloads = build_issue_payloads(scan_result, mapping, schema, existing_ids)

    create_payloads = [item for item in payloads if item["action"] == "create"]
    skip_payloads = [item for item in payloads if item["action"] == "skip_existing"]

    for item in payloads:
        print(
            f"[{mode.upper()}] {item['action']} | 问题ID={item['issue_id']} | "
            f"record_id={item['record_id']} | 日期={item['date']} | "
            f"人员={item['person_code']} | 产品ID={item['product_id']}"
        )
        print(json.dumps({"fields": item["fields"]}, ensure_ascii=False))
        if mode == "apply" and item["action"] == "create":
            create_record(app_token, issue_table_id, token, item["fields"])

    output = {
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "mode": mode,
        "issue_table_name": ISSUE_TABLE_NAME,
        "source_scan_generated_at": scan_result.get("generated_at", ""),
        "total_issue_payloads": len(payloads),
        "pending_create_count": len(create_payloads),
        "existing_skip_count": len(skip_payloads),
        "issues": payloads,
    }
    OUTPUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT_PATH.write_text(json.dumps(output, ensure_ascii=False, indent=2), encoding="utf-8")

    print(
        f"[OK] 问题跟进 dry-run 生成完成：总数 {len(payloads)}，"
        f"待创建 {len(create_payloads)}，已存在跳过 {len(skip_payloads)}"
    )
    print(f"[OK] 已写入：{OUTPUT_PATH}")


if __name__ == "__main__":
    main()

