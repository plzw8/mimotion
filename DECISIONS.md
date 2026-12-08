# Setup & Deployment Decisions

本文档记录将 `mimotion` Fork 并部署到云端服务器 `oci1` 的架构与配置决策（不包含任何密码、Token 或密钥）。

## 1. 仓库与分支策略
- **Fork 仓库**：`https://github.com/plzw8/mimotion`（remote: `origin`）
- **上游仓库**：`https://github.com/TonyJiangWJ/mimotion`（remote: `upstream`）
- **改动原则**：最小侵入式修改，保留上游原有接口与 `CONFIG` JSON 兼容能力，便于后续从 `upstream` 同步更新。

## 2. 云端部署环境与定时调度 (`oci1`)
- **目标主机**：`oci1`（Ubuntu 24.04 aarch64，部署路径 `/home/ubuntu/mimotion`，系统时区 `Etc/UTC`）
- **调度方式**：`systemd` service + timer（[deploy/mimotion.service](deploy/mimotion.service)、[deploy/mimotion.timer](deploy/mimotion.timer)），由 [deploy/run_scheduled.sh](deploy/run_scheduled.sh) 使用项目 `.venv` 执行 `main.py`。
- **随机时间窗口**：目标为每天 **08:00 ~ 08:30 (UTC+8)** 随机执行一次。
  - `OnCalendar=*-*-* 00:00:00 UTC`（对应 UTC+8 的 08:00:00）
  - `RandomizedDelaySec=1800`（在 0~1800 秒内随机延迟，即 08:00:00 ~ 08:30:00 UTC+8）
  - `AccuracySec=1s`、`Persistent=false`（避免服务器重启后在窗口外补跑）。
- **选择 `systemd timer` 而非 `cron + sleep` 的原因**：原生支持 `RandomizedDelaySec` 随机延迟、`network-online.target` 网络就绪依赖、以及 `journald` 结构化日志查询。

## 3. 步数范围策略
- 上游 `main.py` 默认按 `min((hour * 60 + minute) / (22 * 60), 1)` 对步数进行线性缩放（在 08:00 时仅约为配置步数的 36%）。
- 为保证每天 08:00~08:30 执行时稳定落在 **9000 ~ 13000** 步之间，新增 `USE_TIME_SCALE` 环境变量（默认 `True` 兼容上游，生产 `.env` 设为 `False`），在 `USE_TIME_SCALE=False` 时直接使用 `MIN_STEP=9000`、`MAX_STEP=13000`。

## 4. 重试与网络超时策略
- 为 `util/zepp_helper.py` 中所有 `requests.get` / `requests.post` 请求补充 `timeout=15` 秒，避免网络挂起阻塞进程。
- 在 `main.py` 的 `run_single_account()` 中增加重试循环（由 `MAX_RETRIES` 和 `RETRY_DELAY` 控制）：
  - 默认 `MAX_RETRIES=3`，`RETRY_DELAY=15`（线性退避：`15s * attempt`）。
  - 账号/密码配置无效（`runner.invalid`）时不进行无效重试。
  - 任一账号最终失败时，主进程在完成结果推送后以退出码 `1` 退出，确保 `systemd` 准确记录失败状态。

## 5. 日志与 Token 持久化策略
- **日志记录**：`main.py` 内置 `Asia/Shanghai` (UTC+8) 时区格式化器，同时输出至标准输出（供 `systemd journald` 收集）和轮转文件 `logs/mimotion.log`（单文件最大 5 MB，保留 5 份备份）。日志中仅记录脱敏账号，严禁输出密码、Token 或 `AES_KEY`。
- **Token 加密存储**：新增 `TOKEN_DATA_PATH`（生产 `.env` 设为 `data/encrypted_tokens.data`），避免覆盖仓库中跟踪的示例 `encrypted_tokens.data` 文件，保持 `git status` 干净。
- **敏感信息隔离**：`.env`、`SECRETS_LOCAL.md`、`logs/`、`data/`、`.venv/` 均加入 `.gitignore`，绝不推送到 GitHub。

## 6. 常用运维命令（在 `oci1` 上执行）
```bash
# 查看下次随机执行时间
systemctl list-timers mimotion.timer --no-pager

# 手动立即执行一次
sudo systemctl start mimotion.service

# 查看 systemd 执行日志
journalctl -u mimotion.service -n 50 --no-pager

# 查看应用轮转日志
tail -n 50 /home/ubuntu/mimotion/logs/mimotion.log

# 更新代码并重启 timer
cd /home/ubuntu/mimotion && git pull && sudo systemctl restart mimotion.timer
```
