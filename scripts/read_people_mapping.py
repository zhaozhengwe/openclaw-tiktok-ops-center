import json
import os
import sys
from datetime import datetime
from pathlib import Path
from typing import Any

import requests
from dotenv import load_dotenv


ROOT_DIR = Path(__file__).resolve().parents[1]
ENV_PATH = ROOT_DIR / ".env"
TABLE_IDS_PATH = ROOT_DIR / "config" / "feishu_table_ids.json"
OUTPUT_PATH = ROOT_DIR / "config" / "people_table_mapping.json"

FEISHU_AUTH_URL = "https://open.feishu.cn/open-apis/auth/v3/tenant_access_token/internal"
FEISHU_RECORD_LIST_URL = (
    "https://open.feishu.cn/open-apis/bitable/v1/apps/{app_token}/tables/{table_id}/records"
)


REQUIRED_FIELDS = [
    "人员代号",
    "人员姓名",
    "目标表名",
    "短视频表名",
    "是否启用",
]


def fail(message: str, detail: Any = None, exit_code: int = 1) -> None:
    print(f"[ERROR] {message}")
    if detail is not None:
        print(json.dumps(detail, ensure_ascii=False, indent=2))
    sys.exit(exit_code)


def load_json(path: Path) -> dict:
    if not path.exists():
        fail(f"文件不存在：{path}")
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception as exc:
        fail(f"读取 JSON 失败：{path}", {"exception": str(exc)})


def require_env(name: str) -> str:
    value = os.getenv(name, "").strip()
    if not value:
        fail(f".env 缺少字段：{name}")
    return value


def normalize_value(value: Any) -> str:
    if value is None:
        return ""

    if isinstance(value, str):
        return value.strip()

    if isinstance(value, bool):
        return "是" if value else "否"

    if isinstance(value, (int, float)):
        return str(value)

    if isinstance(value, list):
        parts = []
        for item in value:
            normalized = normalize_value(item)
            if normalized:
                parts.append(normalized)
        return ", ".join(parts).strip()

    if isinstance(value, dict):
        for key in ["text", "name", "value", "title", "link", "url"]:
            if key in value and value[key] is not None:
                return normalize_value(value[key])
        return json.dumps(value, ensure_ascii=False)

    return str(value).strip()


def is_enabled(value: Any) -> bool:
    text = normalize_value(value).strip().lower()
    return text in {"是", "启用", "true", "yes", "y", "1", "enabled"}


def get_tenant_access_token(app_id: str, app_secret: str) -> str:
    payload = {
        "app_id": app_id,
        "app_secret": app_secret,
    }

    try:
        response = requests.post(FEISHU_AUTH_URL, json=payload, timeout=30)
    except requests.RequestException as exc:
        fail("请求 tenant_access_token 失败", {"exception": str(exc)})

    try:
        data = response.json()
    except ValueError:
        fail("飞书 token 接口返回非 JSON", {
            "status_code": response.status_code,
            "text": response.text[:500],
        })

    if response.status_code != 200 or data.get("code") != 0:
        fail("获取 tenant_access_token 失败", data)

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
        params = {
            "page_size": 500,
        }
        if page_token:
            params["page_token"] = page_token

        url = FEISHU_RECORD_LIST_URL.format(
            app_token=app_token,
            table_id=table_id,
        )

        try:
            response = requests.get(url, headers=headers, params=params, timeout=30)
        except requests.RequestException as exc:
            fail("请求飞书记录列表失败", {"exception": str(exc)})

        try:
            data = response.json()
        except ValueError:
            fail("飞书记录列表返回非 JSON", {
                "status_code": response.status_code,
                "text": response.text[:500],
            })

        if response.status_code != 200 or data.get("code") != 0:
            fail("读取飞书记录列表失败", data)

        payload = data.get("data", {})
        items = payload.get("items", [])
        records.extend(items)

        has_more = payload.get("has_more", False)
        page_token = payload.get("page_token", "")

        if not has_more:
            break

    return records


def get_table_id_by_name(table_ids_data: dict) -> dict:
    table_id_by_name = table_ids_data.get("table_id_by_name", {})
    if not isinstance(table_id_by_name, dict) or not table_id_by_name:
        fail("config/feishu_table_ids.json 中缺少 table_id_by_name，请先运行 list_feishu_tables.py")
    return table_id_by_name


def validate_required_fields(fields: dict, record_id: str) -> None:
    missing = []
    for field in REQUIRED_FIELDS:
        if field not in fields:
            missing.append(field)

    if missing:
        fail(
            "06_人员表映射表字段缺失",
            {
                "record_id": record_id,
                "missing_fields": missing,
                "current_fields": list(fields.keys()),
            },
        )


def main() -> None:
    load_dotenv(ENV_PATH)

    app_id = require_env("FEISHU_APP_ID")
    app_secret = require_env("FEISHU_APP_SECRET")
    app_token = require_env("FEISHU_APP_TOKEN")
    mapping_table_name = os.getenv("FEISHU_MAPPING_TABLE_NAME", "06_人员表映射表").strip()

    table_ids_data = load_json(TABLE_IDS_PATH)
    table_id_by_name = get_table_id_by_name(table_ids_data)

    mapping_table_id = table_id_by_name.get(mapping_table_name)
    if not mapping_table_id:
        fail(
            f"找不到映射表：{mapping_table_name}",
            {
                "available_tables": list(table_id_by_name.keys()),
            },
        )

    print("[INFO] 正在获取 tenant_access_token...")
    tenant_access_token = get_tenant_access_token(app_id, app_secret)

    print(f"[INFO] 正在读取 {mapping_table_name}...")
    records = list_records(app_token, mapping_table_id, tenant_access_token)

    if not records:
        fail(f"{mapping_table_name} 没有任何记录，请至少填写 ZJJ / XY / MTJ 三行映射。")

    people = []
    disabled_people = []
    errors = []
    seen_codes = set()

    for record in records:
        record_id = record.get("record_id", "")
        fields = record.get("fields", {})

        validate_required_fields(fields, record_id)

        person_code = normalize_value(fields.get("人员代号"))
        person_name = normalize_value(fields.get("人员姓名"))
        target_table_name = normalize_value(fields.get("目标表名"))
        video_table_name = normalize_value(fields.get("短视频表名"))
        enabled = is_enabled(fields.get("是否启用"))
        default_owner = normalize_value(fields.get("默认负责人"))
        feishu_notify_to = normalize_value(fields.get("飞书提醒对象"))
        note = normalize_value(fields.get("备注"))

        base_item = {
            "record_id": record_id,
            "person_code": person_code,
            "person_name": person_name,
            "target_table_name": target_table_name,
            "target_table_id": "",
            "video_table_name": video_table_name,
            "video_table_id": "",
            "enabled": enabled,
            "default_owner": default_owner,
            "feishu_notify_to": feishu_notify_to,
            "note": note,
        }

        if not enabled:
            disabled_people.append(base_item)
            continue

        row_error = []

        if not person_code:
            row_error.append("人员代号为空")

        if person_code in seen_codes:
            row_error.append(f"人员代号重复：{person_code}")

        if person_code:
            seen_codes.add(person_code)

        if not target_table_name:
            row_error.append("目标表名为空")

        if not video_table_name:
            row_error.append("短视频表名为空")

        target_table_id = table_id_by_name.get(target_table_name)
        video_table_id = table_id_by_name.get(video_table_name)

        if target_table_name and not target_table_id:
            row_error.append(f"目标表名不存在：{target_table_name}")

        if video_table_name and not video_table_id:
            row_error.append(f"短视频表名不存在：{video_table_name}")

        item = {
            **base_item,
            "target_table_id": target_table_id,
            "video_table_id": video_table_id,
        }

        if row_error:
            errors.append({
                "record_id": record_id,
                "person_code": person_code,
                "errors": row_error,
                "raw_fields": fields,
            })
            continue

        people.append(item)

    if errors:
        fail("人员映射表校验失败", errors)

    if not people:
        fail("没有启用的人员映射，请检查 是否启用 字段是否为：是")

    output = {
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "app_token": app_token,
        "mapping_table_name": mapping_table_name,
        "mapping_table_id": mapping_table_id,
        "enabled_count": len(people),
        "disabled_count": len(disabled_people),
        "people": people,
        "disabled_people": disabled_people,
    }

    OUTPUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT_PATH.write_text(
        json.dumps(output, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )

    print(f"[OK] 启用人员数：{len(people)}")
    print(f"[OK] 已写入：{OUTPUT_PATH}")

    for item in people:
        print(
            f"- {item['person_code']} | "
            f"{item['target_table_name']} => {item['target_table_id']} | "
            f"{item['video_table_name']} => {item['video_table_id']}"
        )


if __name__ == "__main__":
    main()
