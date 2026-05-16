import argparse
import json
import os
import sys
from collections import defaultdict
from datetime import datetime
from pathlib import Path
from typing import Any

import requests
from dotenv import load_dotenv


ROOT_DIR = Path(__file__).resolve().parents[1]
ENV_PATH = ROOT_DIR / ".env"
PEOPLE_MAPPING_PATH = ROOT_DIR / "config" / "people_table_mapping.json"
OUTPUT_PATH = ROOT_DIR / "outputs" / "scan_video_production_dry_run.json"

FEISHU_AUTH_URL = "https://open.feishu.cn/open-apis/auth/v3/tenant_access_token/internal"
FEISHU_RECORD_LIST_URL = (
    "https://open.feishu.cn/open-apis/bitable/v1/apps/{app_token}/tables/{table_id}/records"
)
FEISHU_RECORD_URL = (
    "https://open.feishu.cn/open-apis/bitable/v1/apps/{app_token}/tables/{table_id}/records/{record_id}"
)
FEISHU_FIELD_LIST_URL = (
    "https://open.feishu.cn/open-apis/bitable/v1/apps/{app_token}/tables/{table_id}/fields"
)

SCRIPT_DONE_STATUSES = {"已出脚本", "已出Prompt", "已成片", "已质检", "已发布"}
VIDEO_DONE_STATUSES = {"已成片", "已质检", "已发布"}
PUBLISH_DONE_STATUSES = {"已发布"}

DATE_FIELDS = ["日期", "拍摄日期", "创建日期"]
PRODUCT_ID_FIELDS = ["产品ID", "产品ID|SKU", "商品ID", "产品编号"]
SCRIPT_STATUS_FIELDS = ["脚本状态", "素材状态"]
VIDEO_STATUS_FIELDS = ["成片状态", "视频状态", "素材状态"]
PUBLISH_STATUS_FIELDS = ["发布状态"]
SKIPPED_RECORD_SAMPLE_LIMIT = 20
CURRENT_ALLOWED_PERSON_CODES = {"Test"}
TARGET_WRITEBACK_FIELDS = [
    "实际脚本数",
    "实际成片数",
    "实际发布数",
    "脚本缺口",
    "成片缺口",
    "发布缺口",
    "今日状态",
    "OpenClaw建议动作",
    "最近统计时间",
]
FORBIDDEN_TARGET_FIELDS = {
    "目标ID",
    "日期",
    "市场",
    "平台",
    "店铺/账号",
    "产品ID",
    "产品名称",
    "内容方向",
    "今日脚本目标",
    "今日成片目标",
    "今日发布目标",
    "负责人",
    "是否允许补产",
    "备注",
}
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
        fail(f"文件不存在：{path}，请先运行 scripts/read_people_mapping.py")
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
        fail(
            "飞书接口返回非 JSON",
            {"status_code": response.status_code, "text": response.text[:500]},
        )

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


def list_records(app_token: str, table_id: str, tenant_access_token: str) -> list[dict]:
    headers = {
        "Authorization": f"Bearer {tenant_access_token}",
        "Content-Type": "application/json; charset=utf-8",
    }

    records = []
    page_token = ""

    while True:
        params = {"page_size": 500}
        if page_token:
            params["page_token"] = page_token

        data = request_json(
            "GET",
            FEISHU_RECORD_LIST_URL.format(app_token=app_token, table_id=table_id),
            headers=headers,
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


def list_fields(app_token: str, table_id: str, tenant_access_token: str) -> list[dict]:
    headers = {
        "Authorization": f"Bearer {tenant_access_token}",
        "Content-Type": "application/json; charset=utf-8",
    }

    fields = []
    page_token = ""

    while True:
        params = {"page_size": 100}
        if page_token:
            params["page_token"] = page_token

        data = request_json(
            "GET",
            FEISHU_FIELD_LIST_URL.format(app_token=app_token, table_id=table_id),
            headers=headers,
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


def update_record(
    app_token: str,
    table_id: str,
    record_id: str,
    fields: dict,
    tenant_access_token: str,
) -> None:
    headers = {
        "Authorization": f"Bearer {tenant_access_token}",
        "Content-Type": "application/json; charset=utf-8",
    }
    request_json(
        "PUT",
        FEISHU_RECORD_URL.format(
            app_token=app_token,
            table_id=table_id,
            record_id=record_id,
        ),
        headers=headers,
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
        parts = [normalize_value(item) for item in value]
        return ", ".join(part for part in parts if part).strip()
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


def normalize_date(value: Any) -> str:
    text = normalize_value(value)
    if not text:
        return ""

    if text.replace(".", "", 1).isdigit():
        timestamp = float(text)
        if timestamp > 10_000_000_000:
            timestamp = timestamp / 1000
        try:
            return datetime.fromtimestamp(timestamp).date().isoformat()
        except (OSError, ValueError):
            return text

    for fmt in ("%Y-%m-%d", "%Y/%m/%d", "%Y.%m.%d", "%Y-%m-%d %H:%M:%S"):
        try:
            return datetime.strptime(text[:19], fmt).date().isoformat()
        except ValueError:
            continue

    return text[:10] if len(text) >= 10 else text


def datetime_to_feishu_millis(value: str) -> int:
    text = normalize_value(value)
    if not text:
        return 0

    for fmt in ("%Y-%m-%dT%H:%M:%S", "%Y-%m-%d %H:%M:%S", "%Y-%m-%d"):
        try:
            parsed = datetime.strptime(text[:19], fmt)
            return int(parsed.timestamp() * 1000)
        except ValueError:
            continue

    fail("无法把时间转换为飞书日期字段格式", {"value": value})


def number_value(value: Any) -> int:
    text = normalize_value(value)
    if not text:
        return 0
    try:
        return int(float(text))
    except ValueError:
        return 0


def first_field(fields: dict, names: list[str]) -> Any:
    for name in names:
        if name in fields:
            return fields.get(name)
    return None


def make_key(date_text: str, product_id: str) -> str:
    return f"{date_text}||{product_id}"


def split_key(key: str) -> tuple[str, str]:
    date_text, product_id = key.split("||", 1)
    return date_text, product_id


def action_text(script_gap: int, video_gap: int, publish_gap: int) -> str:
    actions = []
    if script_gap > 0:
        actions.append("补脚本")
    if video_gap > 0:
        actions.append("补成片")
    if publish_gap > 0:
        actions.append("补发布")
    return "、".join(actions) if actions else "无需处理"


def load_enabled_people(mapping: dict) -> list[dict]:
    people = mapping.get("people", [])
    if not isinstance(people, list):
        fail("config/people_table_mapping.json 中 people 必须是数组")

    enabled_people = [item for item in people if item.get("enabled") is True]
    if not enabled_people:
        fail("没有启用人员，请先检查 config/people_table_mapping.json")

    for person in enabled_people:
        missing = [
            key
            for key in ["person_code", "target_table_name", "target_table_id", "video_table_name", "video_table_id"]
            if not normalize_value(person.get(key))
        ]
        if missing:
            fail("启用人员映射缺少必要字段", {"person": person, "missing": missing})

    return enabled_people


def enforce_current_test_scope(people: list[dict]) -> None:
    unsupported = [
        normalize_value(person.get("person_code"))
        for person in people
        if normalize_value(person.get("person_code")) not in CURRENT_ALLOWED_PERSON_CODES
    ]
    if unsupported:
        fail(
            "当前 Stage 3 只允许处理 enabled 的 Test，请先保持其他人员为禁用。",
            {"unsupported_enabled_people": unsupported},
        )


def validate_target_writeback_schema(target_table_name: str, fields: list[dict]) -> dict:
    schema = field_schema_by_name(fields)
    missing = [field_name for field_name in TARGET_WRITEBACK_FIELDS if field_name not in schema]
    if missing:
        fail(
            "目标表缺少回写白名单字段，已停止，避免静默写回失败。",
            {
                "target_table_name": target_table_name,
                "missing_fields": missing,
                "required_writeback_fields": TARGET_WRITEBACK_FIELDS,
            },
        )
    return schema


def adapt_writeback_value(field: str, value: Any, schema: dict) -> Any:
    current_field = schema.get(field)
    if not current_field:
        fail("目标表缺少回写字段，已停止。", {"field": field})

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


def build_writeback_fields(row: dict, statistic_time: str, schema: dict) -> dict:
    fields = {
        "实际脚本数": row["actual_script_count"],
        "实际成片数": row["actual_video_count"],
        "实际发布数": row["actual_publish_count"],
        "脚本缺口": row["script_gap"],
        "成片缺口": row["video_gap"],
        "发布缺口": row["publish_gap"],
        "今日状态": row["today_status"],
        "OpenClaw建议动作": row["openclaw_suggested_action"],
        "最近统计时间": statistic_time,
    }

    forbidden = sorted(set(fields) & FORBIDDEN_TARGET_FIELDS)
    if forbidden:
        fail("回写字段包含禁止修改字段，已停止。", {"forbidden_fields": forbidden})

    unexpected = sorted(set(fields) - set(TARGET_WRITEBACK_FIELDS))
    if unexpected:
        fail("回写字段不在白名单内，已停止。", {"unexpected_fields": unexpected})

    return {
        field: adapt_writeback_value(field, value, schema)
        for field, value in fields.items()
    }


def collect_actual_counts(video_records: list[dict]) -> tuple[dict, list[dict]]:
    counts = defaultdict(lambda: {"actual_script_count": 0, "actual_video_count": 0, "actual_publish_count": 0})
    skipped = []

    for record in video_records:
        record_id = record.get("record_id", "")
        fields = record.get("fields", {})
        date_text = normalize_date(first_field(fields, DATE_FIELDS))
        product_id = normalize_value(first_field(fields, PRODUCT_ID_FIELDS))

        if not date_text or not product_id:
            skipped.append({
                "record_id": record_id,
                "reason": "日期或产品ID为空，无法按 日期+产品ID 统计",
            })
            continue

        script_status = normalize_value(first_field(fields, SCRIPT_STATUS_FIELDS))
        video_status = normalize_value(first_field(fields, VIDEO_STATUS_FIELDS))
        publish_status = normalize_value(first_field(fields, PUBLISH_STATUS_FIELDS))
        key = make_key(date_text, product_id)
        counts[key]

        if script_status in SCRIPT_DONE_STATUSES:
            counts[key]["actual_script_count"] += 1
        if video_status in VIDEO_DONE_STATUSES:
            counts[key]["actual_video_count"] += 1
        if publish_status in PUBLISH_DONE_STATUSES:
            counts[key]["actual_publish_count"] += 1

    return dict(counts), skipped


def build_target_report(target_records: list[dict], actual_counts: dict) -> tuple[list[dict], list[dict]]:
    rows = []
    skipped = []

    for record in target_records:
        record_id = record.get("record_id", "")
        fields = record.get("fields", {})
        date_text = normalize_date(first_field(fields, DATE_FIELDS))
        product_id = normalize_value(first_field(fields, PRODUCT_ID_FIELDS))

        if not date_text or not product_id:
            skipped.append({
                "record_id": record_id,
                "reason": "日期或产品ID为空，无法匹配短视频运营表统计",
            })
            continue

        target_script_count = number_value(fields.get("今日脚本目标"))
        target_video_count = number_value(fields.get("今日成片目标"))
        target_publish_count = number_value(fields.get("今日发布目标"))
        actual = actual_counts.get(
            make_key(date_text, product_id),
            {"actual_script_count": 0, "actual_video_count": 0, "actual_publish_count": 0},
        )

        script_gap = target_script_count - actual["actual_script_count"]
        video_gap = target_video_count - actual["actual_video_count"]
        publish_gap = target_publish_count - actual["actual_publish_count"]

        rows.append({
            "record_id": record_id,
            "target_id": normalize_value(fields.get("目标ID")),
            "date": date_text,
            "product_id": product_id,
            "product_name": normalize_value(fields.get("产品名称")),
            "target_script_count": target_script_count,
            "target_video_count": target_video_count,
            "target_publish_count": target_publish_count,
            **actual,
            "script_gap": script_gap,
            "video_gap": video_gap,
            "publish_gap": publish_gap,
            "today_status": "达标" if script_gap <= 0 and video_gap <= 0 and publish_gap <= 0 else "未达标",
            "openclaw_suggested_action": action_text(script_gap, video_gap, publish_gap),
        })

    rows.sort(key=lambda item: (item["date"], item["product_id"], item["record_id"]))
    return rows, skipped


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="按 日期+产品ID 扫描短视频生产完成情况，默认 dry-run。")
    parser.add_argument("--apply", action="store_true", help="真实回写目标表。必须同时传 --confirm-target-writeback。")
    parser.add_argument(
        "--confirm-target-writeback",
        action="store_true",
        help="二次确认：允许把扫描结果回写到目标表白名单字段。",
    )
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    if args.apply and not args.confirm_target_writeback:
        fail("当前版本需要同时传入 --apply --confirm-target-writeback 才允许回写目标表。")

    load_dotenv(ENV_PATH)
    app_id = require_env("FEISHU_APP_ID")
    app_secret = require_env("FEISHU_APP_SECRET")
    app_token = require_env("FEISHU_APP_TOKEN")

    mapping = load_json(PEOPLE_MAPPING_PATH)
    people = load_enabled_people(mapping)
    enforce_current_test_scope(people)
    mode = "apply" if args.apply and args.confirm_target_writeback else "dry-run"
    statistic_time = datetime.now().isoformat(timespec="seconds")

    if mode == "dry-run":
        print("[INFO] dry-run 模式：不会写回目标表，不会写 05_问题跟进表。")
    else:
        print("[INFO] apply 模式：只回写目标表白名单字段，不写 05_问题跟进表。")
    print("[INFO] 正在获取 tenant_access_token...")
    tenant_access_token = get_tenant_access_token(app_id, app_secret)

    report_people = []
    total_target_rows = 0
    total_not_met_rows = 0

    for person in people:
        person_code = person["person_code"]
        print(f"[INFO] 处理人员：{person_code}")
        print(f"[INFO] 读取目标表：{person['target_table_name']}")
        target_fields = list_fields(app_token, person["target_table_id"], tenant_access_token)
        target_schema = validate_target_writeback_schema(person["target_table_name"], target_fields)
        target_records = list_records(app_token, person["target_table_id"], tenant_access_token)
        print(f"[INFO] 读取短视频运营表：{person['video_table_name']}")
        video_records = list_records(app_token, person["video_table_id"], tenant_access_token)

        actual_counts, skipped_video_records = collect_actual_counts(video_records)
        target_rows, skipped_target_records = build_target_report(target_records, actual_counts)

        not_met_rows = [row for row in target_rows if row["today_status"] == "未达标"]
        total_target_rows += len(target_rows)
        total_not_met_rows += len(not_met_rows)

        print(
            f"[OK] {person_code} 目标行：{len(target_rows)}，"
            f"未达标：{len(not_met_rows)}，短视频统计分组：{len(actual_counts)}"
        )
        for row in target_rows:
            writeback_fields = build_writeback_fields(row, statistic_time, target_schema)
            row["writeback_fields"] = writeback_fields
            print(
                f"[{mode.upper()}] "
                f"{person_code} | record_id={row['record_id']} | 目标ID={row['target_id']} | "
                f"日期={row['date']} | 产品ID={row['product_id']} | "
                f"脚本 {row['actual_script_count']}/{row['target_script_count']} 缺口 {row['script_gap']} | "
                f"成片 {row['actual_video_count']}/{row['target_video_count']} 缺口 {row['video_gap']} | "
                f"发布 {row['actual_publish_count']}/{row['target_publish_count']} 缺口 {row['publish_gap']} | "
                f"{row['today_status']} | {row['openclaw_suggested_action']}"
            )
            print(json.dumps({"update_fields": writeback_fields}, ensure_ascii=False))
            if mode == "apply":
                update_record(
                    app_token,
                    person["target_table_id"],
                    row["record_id"],
                    writeback_fields,
                    tenant_access_token,
                )

        if skipped_video_records:
            print(f"[WARN] {person_code} 有 {len(skipped_video_records)} 条短视频记录因缺少日期或产品ID被跳过")
        if skipped_target_records:
            print(f"[WARN] {person_code} 有 {len(skipped_target_records)} 条目标记录因缺少日期或产品ID被跳过")

        report_people.append({
            "person_code": person_code,
            "person_name": person.get("person_name", ""),
            "target_table_name": person["target_table_name"],
            "target_table_id": person["target_table_id"],
            "video_table_name": person["video_table_name"],
            "video_table_id": person["video_table_id"],
            "target_record_count": len(target_records),
            "video_record_count": len(video_records),
            "matched_target_count": len(target_rows),
            "not_met_count": len(not_met_rows),
            "rows": target_rows,
            "skipped_target_record_count": len(skipped_target_records),
            "skipped_video_record_count": len(skipped_video_records),
            "skipped_target_record_samples": skipped_target_records[:SKIPPED_RECORD_SAMPLE_LIMIT],
            "skipped_video_record_samples": skipped_video_records[:SKIPPED_RECORD_SAMPLE_LIMIT],
        })

    output = {
        "generated_at": statistic_time,
        "mode": mode,
        "writeback_allowed_fields": TARGET_WRITEBACK_FIELDS,
        "enabled_count": len(people),
        "total_target_count": total_target_rows,
        "total_not_met_count": total_not_met_rows,
        "people": report_people,
    }

    OUTPUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT_PATH.write_text(json.dumps(output, ensure_ascii=False, indent=2), encoding="utf-8")

    if mode == "dry-run":
        print(f"[OK] dry-run 扫描完成：启用人员 {len(people)}，目标行 {total_target_rows}，未达标 {total_not_met_rows}")
    else:
        print(f"[OK] 目标表回写完成：启用人员 {len(people)}，目标行 {total_target_rows}，未达标 {total_not_met_rows}")
    print(f"[OK] 已写入：{OUTPUT_PATH}")


if __name__ == "__main__":
    main()
