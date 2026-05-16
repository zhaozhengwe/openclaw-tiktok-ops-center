# Stage 6B Feishu Event Deployment

## 1. 当前能力边界

- 本地 mock 已通过。
- HTTP 回调服务已完成。
- 真实飞书群验收未完成。
- 默认模式是 dry-run。
- `--send-feishu` 只发送日报摘要，不写表。
- 飞书群入口不会透传 `--apply`。
- 飞书群入口不会真实写目标表。
- 飞书群入口不会真实写 `05_问题跟进表`。

## 2. 本地启动命令

```bash
cd ~/tiktok_ops_workflow
source .venv/bin/activate
python scripts/feishu_event_server.py --serve --host 0.0.0.0 --port 8787
```

本地服务地址：

```text
POST http://127.0.0.1:8787/feishu/event
```

默认启动方式不会发送飞书群消息，只会处理事件、执行 dry-run pipeline、写本地输出。

## 3. 本地 Dry-Run 验收命令

Challenge 验证：

```bash
curl -s -X POST http://127.0.0.1:8787/feishu/event \
  -H 'Content-Type: application/json' \
  -d '{"challenge":"challenge_test_123"}'
```

预期返回：

```json
{"challenge": "challenge_test_123"}
```

消息事件 dry-run：

```bash
curl -s -X POST http://127.0.0.1:8787/feishu/event \
  -H 'Content-Type: application/json' \
  -d '{"event":{"message":{"message_id":"mock_http_msg_001","chat_id":"mock_chat_http","content":"{\"text\":\"/扫描 视频生产\"}"}}}'
```

预期结果：

- `handled=true`
- `sent_to_feishu=false`
- `mode=mock`
- 重新生成 `outputs/openclaw_command_result.json`
- 重新生成 `outputs/daily_report.md`
- 重新生成 `outputs/feishu_event_reply_mock.json`

重复 `message_id` 去重测试：

```bash
curl -s -X POST http://127.0.0.1:8787/feishu/event \
  -H 'Content-Type: application/json' \
  -d '{"event":{"message":{"message_id":"mock_http_msg_001","chat_id":"mock_chat_http","content":"{\"text\":\"/扫描 视频生产\"}"}}}'
```

预期结果：

- `duplicate=true`
- 不重复执行扫描流程
- 不重复生成飞书发送动作

去重记录文件：

```text
outputs/feishu_event_seen_messages.json
```

## 4. VPS 部署方案

建议项目目录：

```text
/opt/tiktok_ops_workflow
```

部署步骤示例：

```bash
cd /opt/tiktok_ops_workflow
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python -m py_compile scripts/*.py
```

`.env` 只保存在服务器本地：

```text
/opt/tiktok_ops_workflow/.env
```

不要提交 `.env` 到 GitHub。不要在日志、截图、提交记录、PR 描述中暴露 `FEISHU_APP_SECRET` 或其它密钥。

## 5. systemd 守护进程配置

服务文件：

```text
/etc/systemd/system/tiktok-feishu-event.service
```

Dry-run 服务配置：

```ini
[Unit]
Description=TikTok Ops Feishu Event Server
After=network.target

[Service]
Type=simple
User=www-data
WorkingDirectory=/opt/tiktok_ops_workflow
ExecStart=/opt/tiktok_ops_workflow/.venv/bin/python scripts/feishu_event_server.py --serve --host 127.0.0.1 --port 8787
Restart=always
RestartSec=5

[Install]
WantedBy=multi-user.target
```

真实群回复服务配置仅在 dry-run 日志验收通过后使用：

```ini
ExecStart=/opt/tiktok_ops_workflow/.venv/bin/python scripts/feishu_event_server.py --serve --host 127.0.0.1 --port 8787 --send-feishu
```

启动与查看状态：

```bash
sudo systemctl daemon-reload
sudo systemctl enable tiktok-feishu-event
sudo systemctl start tiktok-feishu-event
sudo systemctl status tiktok-feishu-event
```

查看日志：

```bash
sudo journalctl -u tiktok-feishu-event -f
```

重启服务：

```bash
sudo systemctl restart tiktok-feishu-event
```

停止服务：

```bash
sudo systemctl stop tiktok-feishu-event
```

## 6. Nginx HTTPS 反向代理配置

飞书正式环境建议使用 HTTPS。

示例域名使用 `example.com` 占位，不要直接复制为真实域名。

```nginx
server {
    listen 443 ssl http2;
    server_name example.com;

    ssl_certificate /etc/letsencrypt/live/example.com/fullchain.pem;
    ssl_certificate_key /etc/letsencrypt/live/example.com/privkey.pem;

    location /feishu/event {
        proxy_pass http://127.0.0.1:8787/feishu/event;
        proxy_http_version 1.1;
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $scheme;
        proxy_read_timeout 300;
    }
}
```

HTTP 到 HTTPS 跳转示例：

```nginx
server {
    listen 80;
    server_name example.com;
    return 301 https://$host$request_uri;
}
```

测试 Nginx 配置：

```bash
sudo nginx -t
sudo systemctl reload nginx
```

飞书事件订阅 Request URL：

```text
https://example.com/feishu/event
```

## 7. 飞书开放平台配置步骤

1. 打开飞书开放平台对应应用。
2. 确认应用凭证已在服务器本地 `.env` 配置：
   - `FEISHU_APP_ID`
   - `FEISHU_APP_SECRET`
3. 配置事件订阅 Request URL：

```text
https://example.com/feishu/event
```

4. 完成 URL challenge 验证。
5. 开通并订阅群消息相关事件，例如接收群聊消息事件。
6. 确认机器人已加入目标群。
7. 若需要真实回复群消息，开通发送消息到群聊的权限。
8. 发布或重新发布应用权限配置，使权限生效。

## 8. 真实群验收流程

第一阶段：只验收接收事件，不真实发送。

启动服务时不加 `--send-feishu`：

```bash
python scripts/feishu_event_server.py --serve --host 0.0.0.0 --port 8787
```

在飞书群发送：

```text
/扫描 视频生产
```

验收点：

- 服务器日志收到请求。
- `outputs/feishu_event_reply_mock.json` 更新。
- `sent_to_feishu=false`。
- `outputs/openclaw_command_result.json` 更新。
- `outputs/daily_report.md` 更新。
- 没有真实写目标表。
- 没有真实写 `05_问题跟进表`。

第二阶段：真实回复日报摘要。

确认第一阶段通过后，重启服务并加 `--send-feishu`：

```bash
python scripts/feishu_event_server.py --serve --host 0.0.0.0 --port 8787 --send-feishu
```

在飞书群发送：

```text
/扫描 视频生产
```

验收点：

- 群内收到日报摘要。
- 回复内容只包含 dry-run 摘要和日报摘录。
- `outputs/feishu_event_reply_mock.json` 中 `sent_to_feishu=true`。
- 没有目标表写回。
- 没有 `05_问题跟进表` 写入。

## 9. 安全边界

- 飞书群入口禁止真实写目标表。
- 飞书群入口禁止写 `05_问题跟进表`。
- 禁止删除飞书记录。
- 禁止修改 `.env`。
- 禁止打印密钥。
- 只允许返回日报摘要。
- 不允许从飞书入口透传 `--apply`。
- `--send-feishu` 只允许发送文本摘要，不改变飞书多维表数据。
- 默认 HTTP 服务不加 `--send-feishu`。

## 10. 回滚方式

停止 systemd 服务：

```bash
sudo systemctl stop tiktok-feishu-event
sudo systemctl disable tiktok-feishu-event
```

移除或清空飞书开放平台事件订阅 Request URL。

恢复到本地命令模式：

```bash
cd ~/tiktok_ops_workflow
source .venv/bin/activate
python scripts/openclaw_command.py "/扫描 视频生产"
```

如需保留服务文件但禁用真实回复，去掉 systemd 里的 `--send-feishu` 并重启服务。

## 11. 故障排查

### Challenge 不通过

- 确认 Nginx `location /feishu/event` 正确反代到 `127.0.0.1:8787/feishu/event`。
- 确认服务正在运行：

```bash
sudo systemctl status tiktok-feishu-event
```

- 本机测试 challenge：

```bash
curl -s -X POST http://127.0.0.1:8787/feishu/event \
  -H 'Content-Type: application/json' \
  -d '{"challenge":"test"}'
```

### 飞书收不到回复

- 确认服务启动命令包含 `--send-feishu`。
- 确认机器人在目标群内。
- 确认应用已开通发送群消息权限。
- 查看日志：

```bash
sudo journalctl -u tiktok-feishu-event -f
```

### 服务器端口不通

- 确认服务监听：

```bash
ss -lntp | grep 8787
```

- 确认防火墙、安全组允许 80/443。
- 8787 建议只监听 `127.0.0.1`，由 Nginx 对外暴露 HTTPS。

### Nginx 502

- 确认 Python 服务已启动。
- 确认 `proxy_pass` 指向 `http://127.0.0.1:8787/feishu/event`。
- 查看 Nginx 错误日志：

```bash
sudo tail -f /var/log/nginx/error.log
```

### 权限不足

- 检查飞书开放平台应用权限。
- 确认权限变更已发布。
- 确认机器人已加入目标群。

### WSL 可用但公网不可访问

- WSL 本地服务默认不能直接作为公网飞书回调地址。
- 使用 VPS、公网服务器或可靠的 HTTPS 隧道。
- 飞书正式事件订阅建议配置公网 HTTPS 域名。

### 重复消息导致 `duplicate=true`

- 飞书事件可能因超时或网络问题重试。
- 服务使用 `outputs/feishu_event_seen_messages.json` 记录已处理 `message_id`。
- 如果确认需要重新处理某条测试消息，可以停止服务后手工移除该测试 `message_id`，再重启服务。

