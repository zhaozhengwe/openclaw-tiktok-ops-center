import json
import os
import sys
from pathlib import Path
from typing import Any

import requests
from dotenv import load_dotenv


ROOT_DIR = Path(__file__).resolve().parents[1]
ENV_PATH = ROOT_DIR / ".env"

FEISHU_AUTH_URL = "https://open.feishu.cn/open-apis/auth/v3/tenant_access_token/internal"
FEISHU_TABLE_LIST_URL = "https://open.feishu.cn/open-apis/bitable/v1/apps/{app_token}/tables"
FEISHU_TABLE_CREATE_URL = "https://open.feishu.cn/open-apis/bitable/v1/apps/{app_token}/tables"


TARGET_TABLES = [
    {
        "name": "06_人员表映射表",
        "fields": [
            {"field_name": "人员代号", "type": 1},
            {"field_name": "人员姓名", "type": 1},
            {"field_name": "目标表名", "type": 1},
            {"field_name": "短视频表名", "type": 1},
            {"field_name": "是否启用", "type": 1},
            {"field_name": "默认负责人", "type": 1},
            {"field_name": "飞书提醒对象", "type": 1},
            {"field_name": "备注", "type": 1},
        ],
    },
    {
        "name": "05_问题跟进表",
        "fields": [
            {"field_name": "问题ID", "type": 1},
            {"field_name": "日期", "type": 1},
            {"field_name": "人员代号", "type": 1},
            {"field_name": "人员姓名", "type": 1},
            {"field_name": "来源表", "type": 1},
            {"field_name": "来源ID", "type": 1},
            {"field_name": "问题类型", "type": 1},
            {"field_name": "问题说明", "type": 1},
            {"field_name": "优先级", "type": 1},
            {"field_name": "负责人", "type": 1},
            {"field_name": "处理状态", "type": 1},
            {"field_name": "处理结果", "type": 1},
            {"field_name": "下次跟进时间", "type": 1},
            {"field_name": "是否已提醒", "type": 1},
            {"field_name": "OpenClaw建议动作", "type": 1},
            {"field_name": "备注", "type": 1},
        ],
    },
    {
        "name": "04_每日短视频目标表",
        "fields": [
            {"field_name": "目标ID", "type": 1},
            {"field_name": "日期", "type": 1},
            {"field_name": "市场", "type": 1},
            {"field_name": "平台", "type": 1},
            {"field_name": "店铺/账号", "type": 1},
            {"field_name": "产品ID", "type": 1},
            {"field_name": "产品名称", "type": 1},
            {"field_name": "内容方向", "type": 1},
            {"field_name": "今日脚本目标", "type": 2},
            {"field_name": "今日成片目标", "type": 2},
            {"field_name": "今日发布目标", "type": 2},
            {"field_name": "负责人", "type": 1},
            {"field_name": "是否允许补产", "type": 1},
            {"field_name": "实际脚本数", "type": 2},
            {"field_name": "实际成片数", "type": 2},
            {"field_name": "实际发布数", "type": 2},
            {"field_name": "脚本缺口", "type": 2},
            {"field_name": "成片缺口", "type": 2},
            {"field_name": "发布缺口", "type": 2},
            {"field_name": "今日状态", "type": 1},
            {"field_name": "OpenClaw建议动作", "type": 1},
            {"field_name": "最近统计时间", "type": 1},
            {"field_name": "备注", "type": 1},
        ],
    },
]


def fail(message: str, detail: Any = None) -> None:
    print(f"[ERROR] {message}")
    if detail is not None:
        print(json.dumps(detail, ensure_ascii=False, indent=2))
    sys.exit(1)


def require_env(name: str) -> str:
    value = os.getenv(name, "").strip()
    if not value:
        fail(f".env 缺少字段：{name}")
    return value


def request_json(method: str, url: str, **kwargs) -> dict:
    try:
        response = requests.request(method, url, timeout=30, **kwargs)
    except requests.RequestException as exc:
        fail("请求失败", {"url": url, "exception": str(exc)})

    try:
        data = response.json()
    except ValueError:
        fail("接口返回非 JSON", {"status_code": response.status_code, "text": response.text[:500]})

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


def list_tables(app_token: str, token: str) -> dict:
    headers = {
        "Authorization": f"Bearer {token}",
        "Content-Type": "application/json; charset=utf-8",
    }

    table_id_by_name = {}
    page_token = ""

    while True:
        params = {"page_size": 100}
        if page_token:
            params["page_token"] = page_token

        data = request_json(
            "GET",
            FEISHU_TABLE_LIST_URL.format(app_token=app_token),
            headers=headers,
            params=params,
        )

        payload = data.get("data", {})
        for item in payload.get("items", []):
            table_id_by_name[item["name"]] = item["table_id"]

        if not payload.get("has_more"):
            break

        page_token = payload.get("page_token", "")

    return table_id_by_name


def create_table(app_token: str, token: str, table_name: str, fields: list[dict]) -> str:
    headers = {
        "Authorization": f"Bearer {token}",
        "Content-Type": "application/json; charset=utf-8",
    }

    payload = {
        "table": {
            "name": table_name,
            "default_view_name": "表格",
            "fields": fields,
        }
    }

    data = request_json(
        "POST",
        FEISHU_TABLE_CREATE_URL.format(app_token=app_token),
        headers=headers,
        json=payload,
    )

    table_id = data.get("data", {}).get("table_id")
    if not table_id:
        fail("创建表成功但没有返回 table_id", data)

    return table_id


def main() -> None:
    load_dotenv(ENV_PATH, override=True)

    app_id = require_env("FEISHU_APP_ID")
    app_secret = require_env("FEISHU_APP_SECRET")
    app_token = require_env("FEISHU_APP_TOKEN")

    print("[INFO] 获取 tenant_access_token...")
    token = get_tenant_access_token(app_id, app_secret)

    print("[INFO] 读取当前 API 可见数据表...")
    existing = list_tables(app_token, token)

    for table in TARGET_TABLES:
        table_name = table["name"]

        if table_name in existing:
            print(f"[SKIP] 已存在：{table_name} => {existing[table_name]}")
            continue

        print(f"[CREATE] 正在创建：{table_name}")
        table_id = create_table(app_token, token, table_name, table["fields"])
        print(f"[OK] 已创建：{table_name} => {table_id}")

    print("[INFO] 创建后重新读取表列表...")
    after = list_tables(app_token, token)

    for name in sorted(after.keys()):
        print(f"- {name} => {after[name]}")


if __name__ == "__main__":
    main()
