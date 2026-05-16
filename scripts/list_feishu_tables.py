import json
import os
import sys
from pathlib import Path

import requests
from dotenv import load_dotenv


ROOT_DIR = Path(__file__).resolve().parents[1]
ENV_PATH = ROOT_DIR / ".env"
OUTPUT_PATH = ROOT_DIR / "config" / "feishu_table_ids.json"

FEISHU_AUTH_URL = "https://open.feishu.cn/open-apis/auth/v3/tenant_access_token/internal"
FEISHU_TABLE_LIST_URL = "https://open.feishu.cn/open-apis/bitable/v1/apps/{app_token}/tables"


def fail(message: str, detail=None, exit_code: int = 1):
    print(f"[ERROR] {message}")
    if detail is not None:
        print(json.dumps(detail, ensure_ascii=False, indent=2))
    sys.exit(exit_code)


def require_env(name: str) -> str:
    value = os.getenv(name, "").strip()
    if not value:
        fail(f".env 缺少字段：{name}")
    return value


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
        fail("飞书 token 接口返回非 JSON", {"status_code": response.status_code, "text": response.text[:500]})

    if response.status_code != 200 or data.get("code") != 0:
        fail("获取 tenant_access_token 失败", data)

    token = data.get("tenant_access_token")
    if not token:
        fail("tenant_access_token 为空", data)

    return token


def list_tables(app_token: str, tenant_access_token: str):
    headers = {
        "Authorization": f"Bearer {tenant_access_token}",
        "Content-Type": "application/json; charset=utf-8",
    }

    tables = []
    page_token = ""

    while True:
        params = {
            "page_size": 100,
        }
        if page_token:
            params["page_token"] = page_token

        url = FEISHU_TABLE_LIST_URL.format(app_token=app_token)

        try:
            response = requests.get(url, headers=headers, params=params, timeout=30)
        except requests.RequestException as exc:
            fail("请求飞书 table list 失败", {"exception": str(exc)})

        try:
            data = response.json()
        except ValueError:
            fail("飞书 table list 返回非 JSON", {"status_code": response.status_code, "text": response.text[:500]})

        if response.status_code != 200 or data.get("code") != 0:
            fail("读取飞书数据表列表失败", data)

        payload = data.get("data", {})
        items = payload.get("items", [])

        for item in items:
            name = item.get("name")
            table_id = item.get("table_id")
            if name and table_id:
                tables.append({
                    "name": name,
                    "table_id": table_id,
                    "revision": item.get("revision"),
                })

        has_more = payload.get("has_more", False)
        page_token = payload.get("page_token", "")

        if not has_more:
            break

    return tables


def main():
    load_dotenv(ENV_PATH, override=True)

    app_id = require_env("FEISHU_APP_ID")
    app_secret = require_env("FEISHU_APP_SECRET")
    app_token = require_env("FEISHU_APP_TOKEN")

    print("[INFO] 正在获取 tenant_access_token...")
    tenant_access_token = get_tenant_access_token(app_id, app_secret)

    print("[INFO] 正在读取飞书多维表 table 列表...")
    tables = list_tables(app_token, tenant_access_token)

    if not tables:
        fail("没有读取到任何数据表。请检查 FEISHU_APP_TOKEN 和应用权限。")

    OUTPUT_PATH.parent.mkdir(parents=True, exist_ok=True)

    output = {
        "app_token": app_token,
        "table_count": len(tables),
        "tables": tables,
        "table_id_by_name": {item["name"]: item["table_id"] for item in tables},
    }

    OUTPUT_PATH.write_text(json.dumps(output, ensure_ascii=False, indent=2), encoding="utf-8")

    print(f"[OK] 共读取到 {len(tables)} 张表")
    print(f"[OK] 已写入：{OUTPUT_PATH}")

    for item in tables:
        print(f"- {item['name']} => {item['table_id']}")


if __name__ == "__main__":
    main()
