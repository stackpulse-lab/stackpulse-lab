#!/usr/bin/env bash
# Guardrails Kit one-command installer for small domestic Linux VPSes
# (2 vCPU / 2 GiB RAM). Supports Ubuntu, Debian, Rocky Linux, AlmaLinux,
# CentOS Stream, RHEL and Fedora. Standard library only; no third-party deps.
#
# Safe by design:
#   * --dry-run prints every action without touching the filesystem.
#   * --destdir DIR stages a full install under DIR for review/tests and
#     skips useradd / systemctl.
#   * Existing 0600 env files are never overwritten.
#   * Services are enabled/started only when --enable is passed AND the matching
#     env file has been configured (non-comment value).
#
# Run: bash setup/install-agent-guardrails.sh --help

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PACK_ROOT="$(cd "$SCRIPT_DIR/.." && pwd)"

AGENT_USER="agent"
AGENT_GROUP="agent"
LIB_DIR="/usr/local/lib/agent-guardrails"
BIN_DIR="/usr/local/bin"
DATA_DIR="/var/lib/agent-guardrails"
ETC_DIR="/etc/agent-guardrails"
UNIT_DIR="/etc/systemd/system"
CAP_CNY="2.0"
INTERVAL="60"
AGENT_CMD="/usr/local/bin/agent-runner"
ALLOW_UID="1001"
DESTDIR=""
DRY_RUN=0
ENABLE=0

usage() {
  cat <<'EOF'
Guardrails Kit 一键部署脚本（Ubuntu / Debian / Rocky / AlmaLinux / CentOS / RHEL / Fedora）

用法:
  bash setup/install-agent-guardrails.sh [选项]

选项:
  --agent-cmd "CMD [ARGS]"   被看门狗托管的 Agent 启动命令（默认 /usr/local/bin/agent-runner）
  --cap-cny 2.0              单日硬熔断上限（CNY，默认 2.0）
  --interval 60              余额轮询间隔秒数（默认 60）
  --user agent               运行服务与托管 Agent 的低权用户（默认 agent）
  --group agent              运行服务与托管 Agent 的用户组（默认 agent）
  --lib-dir PATH             脚本与模板安装目录（默认 /usr/local/lib/agent-guardrails）
  --bin-dir PATH             三个 guardrails-kit 脚本的快捷入口目录（默认 /usr/local/bin）
  --data-dir PATH            账本目录（默认 /var/lib/agent-guardrails）
  --etc-dir PATH             0600 环境文件目录（默认 /etc/agent-guardrails）
  --unit-dir PATH            systemd 单元目录（默认 /etc/systemd/system）
  --allow-uid 1001           可选 broker 模板允许的 Agent UID（默认 1001）
  --destdir DIR              仅用于预演/测试：把全部文件安装到 DIR 下，不执行 useradd/systemctl
  --enable                   安装后启用已配置好的单元（未配置的只打印下一步）
  --dry-run                  只打印计划，不写任何文件
  -h, --help                 显示本帮助

安装后需要人工填写（脚本会创建 0600 占位文件，绝不覆盖已有文件）:
  <etc-dir>/watchdog.env     DEEPSEEK_API_KEY=<your-key>
  <etc-dir>/alerts.env       ALERT_PLATFORM=feishu 与 <PLATFORM>_WEBHOOK_URL=...
  <etc-dir>/ping.env         PULSEWATCH_PING_URL=https://hook.kogasa.xyz/ping/<monitor-token>
EOF
}

log() { printf '[install] %s\n' "$*"; }
die() { printf '[install] ERROR: %s\n' "$*" >&2; exit 2; }

while [ $# -gt 0 ]; do
  case "$1" in
    --agent-cmd) AGENT_CMD="${2:-}"; shift 2 ;;
    --cap-cny) CAP_CNY="${2:-}"; shift 2 ;;
    --interval) INTERVAL="${2:-}"; shift 2 ;;
    --user) AGENT_USER="${2:-}"; shift 2 ;;
    --group) AGENT_GROUP="${2:-}"; shift 2 ;;
    --lib-dir) LIB_DIR="${2:-}"; shift 2 ;;
    --bin-dir) BIN_DIR="${2:-}"; shift 2 ;;
    --data-dir) DATA_DIR="${2:-}"; shift 2 ;;
    --etc-dir) ETC_DIR="${2:-}"; shift 2 ;;
    --unit-dir) UNIT_DIR="${2:-}"; shift 2 ;;
    --allow-uid) ALLOW_UID="${2:-}"; shift 2 ;;
    --destdir) DESTDIR="${2:-}"; shift 2 ;;
    --enable) ENABLE=1; shift ;;
    --dry-run) DRY_RUN=1; shift ;;
    -h|--help) usage; exit 0 ;;
    *) die "unknown option: $1 (see --help)" ;;
  esac
done

# --- input validation (fail closed, also protects the unit renderer) --------
[[ "$CAP_CNY" =~ ^[0-9]+([.][0-9]+)?$ ]] || die "--cap-cny must be a positive number"
python3 - "$CAP_CNY" <<'PY' || die "--cap-cny must be greater than 0"
import sys
raise SystemExit(0 if float(sys.argv[1]) > 0 else 1)
PY
[[ "$INTERVAL" =~ ^[1-9][0-9]*$ ]] || die "--interval must be a positive integer"
[[ "$ALLOW_UID" =~ ^[1-9][0-9]*$ ]] || die "--allow-uid must be a numeric UID"
[[ "$AGENT_USER" =~ ^[a-z_][a-z0-9_-]*$ ]] || die "--user must be a valid Linux user name"
[[ "$AGENT_GROUP" =~ ^[a-z_][a-z0-9_-]*$ ]] || die "--group must be a valid Linux group name"
for pair in "lib:$LIB_DIR" "bin:$BIN_DIR" "data:$DATA_DIR" "etc:$ETC_DIR" "unit:$UNIT_DIR"; do
  key="${pair%%:*}"; val="${pair#*:}"
  [[ "$val" =~ ^/[A-Za-z0-9_./-]+$ ]] || die "--$key path must be a clean absolute path without spaces: $val"
done
[[ -z "$DESTDIR" || "$DESTDIR" =~ ^/[A-Za-z0-9_./-]+$ ]] || die "--destdir must be a clean absolute path"
# The Agent command is injected into a systemd ExecStart line. Accept only a
# conservative character set and reject shell metacharacters outright.
[[ -n "$AGENT_CMD" ]] || die "--agent-cmd must not be empty"
[[ "$AGENT_CMD" =~ ^[A-Za-z0-9_./@%+=:,-]+(\ [A-Za-z0-9_./@%+=:,-]+)*$ ]] \
  || die "--agent-cmd contains unsupported characters (use a wrapper script for complex commands)"

# --- OS detection -----------------------------------------------------------
OS_ID="unknown"; OS_LIKE=""; OS_NAME="unknown"
if [ -r /etc/os-release ]; then
  # shellcheck disable=SC1091
  . /etc/os-release
  OS_ID="${ID:-unknown}"; OS_LIKE="${ID_LIKE:-}"; OS_NAME="${PRETTY_NAME:-$OS_ID}"
fi
FAMILY="unknown"
case " $OS_ID $OS_LIKE " in
  *" ubuntu "*|*" debian "*) FAMILY="apt" ;;
  *" rocky "*|*" almalinux "*|*" centos "*|*" rhel "*|*" fedora "*) FAMILY="dnf" ;;
esac
log "host: $OS_NAME (family: $FAMILY)"
if [ "$FAMILY" = "unknown" ]; then
  log "WARN: 未识别的发行版，将跳过包管理步骤（仅要求 python3 >= 3.9）"
fi

# --- path mapping (destdir only affects filesystem operations) -------------
REAL_LIB="${DESTDIR}${LIB_DIR}"
REAL_BIN="${DESTDIR}${BIN_DIR}"
REAL_DATA="${DESTDIR}${DATA_DIR}"
REAL_ETC="${DESTDIR}${ETC_DIR}"
REAL_UNITS="${DESTDIR}${UNIT_DIR}"

run() {
  if [ "$DRY_RUN" -eq 1 ]; then
    printf '[dry-run]'; printf ' %q' "$@"; printf '\n'
  else
    "$@"
  fi
}

install_env_placeholder() {
  local dst="$1" content="$2"
  if [ -e "$dst" ]; then
    log "keep existing env file: $dst"
    return
  fi
  if [ "$DRY_RUN" -eq 1 ]; then
    log "[dry-run] create 0600 placeholder: $dst"
    return
  fi
  printf '%s\n' "$content" > "$dst"
  chmod 600 "$dst"
  if [ -z "$DESTDIR" ] && [ "$(id -u)" -eq 0 ]; then
    chown "root:${AGENT_GROUP}" "$dst" 2>/dev/null || true
  fi
  log "created 0600 placeholder: $dst"
}

render_unit() {
  local src="$1" dst="$2" text
  text="$(cat "$src")"
  text="${text//__USER__/$AGENT_USER}"
  text="${text//__GROUP__/$AGENT_GROUP}"
  text="${text//__LIB_DIR__/$LIB_DIR}"
  text="${text//__DATA_DIR__/$DATA_DIR}"
  text="${text//__ETC_DIR__/$ETC_DIR}"
  text="${text//__CAP_CNY__/$CAP_CNY}"
  text="${text//__INTERVAL__/$INTERVAL}"
  text="${text//__ALLOW_UID__/$ALLOW_UID}"
  # Every placeholder except __AGENT_CMD__ must be resolved before injecting
  # user input, so the agent command is never re-scanned as a template.
  text="${text//__AGENT_CMD__/@@AGENT_CMD_SLOT@@}"
  if [[ "$text" == *"__"*"__"* ]]; then
    die "unresolved placeholder in rendered unit: $src"
  fi
  text="${text//@@AGENT_CMD_SLOT@@/$AGENT_CMD}"
  if [ "$DRY_RUN" -eq 1 ]; then
    log "[dry-run] render unit: $dst"
    return
  fi
  printf '%s\n' "$text" > "$dst"
  chmod 644 "$dst"
  log "rendered unit: $dst"
}

# --- 1. python3 check -------------------------------------------------------
if ! command -v python3 >/dev/null 2>&1; then
  if [ "$FAMILY" = "apt" ]; then
    log "python3 missing: installing via apt-get"
    run env DEBIAN_FRONTEND=noninteractive apt-get update -qq
    run env DEBIAN_FRONTEND=noninteractive apt-get install -y -qq python3
  elif [ "$FAMILY" = "dnf" ]; then
    log "python3 missing: installing via dnf"
    run dnf install -y -q python3
  else
    die "python3 is required but not installed"
  fi
fi

# --- 2. service account & directories --------------------------------------
if [ -z "$DESTDIR" ] && [ "$DRY_RUN" -eq 0 ]; then
  if ! getent group "$AGENT_GROUP" >/dev/null 2>&1; then
    log "creating system group: $AGENT_GROUP"
    groupadd --system "$AGENT_GROUP"
  fi
  if ! id -u "$AGENT_USER" >/dev/null 2>&1; then
    log "creating system user: $AGENT_USER"
    useradd --system --gid "$AGENT_GROUP" --home-dir "$DATA_DIR" --shell /usr/sbin/nologin "$AGENT_USER"
  fi
else
  log "[dry-run/staging] would ensure system user '$AGENT_USER' and group '$AGENT_GROUP'"
fi

for d in "$REAL_LIB" "$REAL_BIN" "$REAL_UNITS"; do
  run install -d -m 0755 "$d"
done
for d in "$REAL_DATA" "$REAL_ETC"; do
  run install -d -m 0750 "$d"
done
if [ -z "$DESTDIR" ] && [ "$DRY_RUN" -eq 0 ] && [ "$(id -u)" -eq 0 ]; then
  chown "${AGENT_USER}:${AGENT_GROUP}" "$REAL_DATA"
  chown "root:${AGENT_GROUP}" "$REAL_ETC"
fi

# --- 3. install pack libraries and command entrypoints ---------------------
log "pack root: $PACK_ROOT"
run cp -R "$PACK_ROOT/setup" "$PACK_ROOT/alerts" "$PACK_ROOT/vendor" "$PACK_ROOT/manual" "$PACK_ROOT/HARNESS_TEMPLATE" "$PACK_ROOT/README.md" "$PACK_ROOT/LICENSE" "$REAL_LIB/"
if [ "$DRY_RUN" -eq 0 ]; then
  find "$REAL_LIB" -type d -name '__pycache__' -prune -exec rm -rf {} + 2>/dev/null || true
  find "$REAL_LIB" -type f -name '*.pyc' -delete 2>/dev/null || true
fi

for script in budget_watchdog.py socket_broker_template.py pulsewatch_deadman.py; do
  run install -m 0755 "$PACK_ROOT/vendor/guardrails-kit/$script" "$REAL_BIN/$script"
done
run install -m 0755 "$PACK_ROOT/alerts/notify_circuit.py" "$REAL_BIN/notify_circuit.py"
run install -m 0755 "$PACK_ROOT/setup/run-watchdog.py" "$REAL_BIN/run-watchdog.py"
for sh in "$PACK_ROOT"/setup/*.sh; do
  [ -f "$sh" ] && run install -m 0755 "$sh" "$REAL_LIB/setup/$(basename "$sh")"
done

# --- 4. render systemd units ------------------------------------------------
render_unit "$PACK_ROOT/setup/templates/agent-watchdog.service.in" "$REAL_UNITS/agent-watchdog.service"
render_unit "$PACK_ROOT/setup/templates/agent-deadman.service.in" "$REAL_UNITS/agent-deadman.service"
render_unit "$PACK_ROOT/setup/templates/agent-broker.service.in" "$REAL_UNITS/agent-broker.service"
run install -m 0644 "$PACK_ROOT/setup/templates/agent-deadman.timer" "$REAL_UNITS/agent-deadman.timer"

# --- 5. 0600 env placeholders (never overwrite) ----------------------------
install_env_placeholder "$REAL_ETC/watchdog.env" \
"# Guardrails Kit watchdog environment (chmod 600, never commit)
# Required for --provider deepseek:
# DEEPSEEK_API_KEY=<your-deepseek-api-key>
#
# Keep this file 0600. API keys are read from the environment only."
install_env_placeholder "$REAL_ETC/alerts.env" \
"# Guardrails Kit alert cards (chmod 600, never commit)
ALERT_PLATFORM=feishu
# FEISHU_WEBHOOK_URL=https://open.feishu.cn/open-apis/bot/v2/hook/<your-token>
# DINGTALK_WEBHOOK_URL=https://oapi.dingtalk.com/robot/send?access_token=<your-token>
# WECOM_WEBHOOK_URL=https://qyapi.weixin.qq.com/cgi-bin/webhook/send?key=<your-key>"
install_env_placeholder "$REAL_ETC/ping.env" \
"# Guardrails Kit external dead-man's-switch (chmod 600, never commit)
# PULSEWATCH_PING_URL=https://hook.kogasa.xyz/ping/<monitor-token>"

# --- 6. optional enable -----------------------------------------------------
env_has_value() {
  [ -f "$1" ] && grep -Eq '^[[:space:]]*[A-Z_]+=.+' "$1"
}
WATCHDOG_READY=0; DEADMAN_READY=0
if env_has_value "$REAL_ETC/watchdog.env" && grep -Eq '^[[:space:]]*DEEPSEEK_API_KEY=.+' "$REAL_ETC/watchdog.env"; then
  WATCHDOG_READY=1
fi
if env_has_value "$REAL_ETC/ping.env" && grep -Eq '^[[:space:]]*PULSEWATCH_PING_URL=.+' "$REAL_ETC/ping.env"; then
  DEADMAN_READY=1
fi

if [ "$ENABLE" -eq 1 ]; then
  if [ -n "$DESTDIR" ] || [ "$DRY_RUN" -eq 1 ]; then
    log "[dry-run/staging] would run: systemctl daemon-reload"
  elif command -v systemctl >/dev/null 2>&1; then
    run systemctl daemon-reload
  else
    log "WARN: systemctl not found; skipping enable"
  fi
  if [ "$WATCHDOG_READY" -eq 1 ]; then
    log "watchdog.env configured: enabling agent-watchdog.service"
    if [ -z "$DESTDIR" ] && [ "$DRY_RUN" -eq 0 ] && command -v systemctl >/dev/null 2>&1; then
      run systemctl enable --now agent-watchdog.service
    fi
  else
    log "watchdog.env not configured yet: agent-watchdog.service left stopped"
  fi
  if [ "$DEADMAN_READY" -eq 1 ]; then
    log "ping.env configured: enabling agent-deadman.timer"
    if [ -z "$DESTDIR" ] && [ "$DRY_RUN" -eq 0 ] && command -v systemctl >/dev/null 2>&1; then
      run systemctl enable --now agent-deadman.timer
    fi
  else
    log "ping.env not configured yet: agent-deadman.timer left stopped"
  fi
fi

# --- 7. summary / next steps ------------------------------------------------
cat <<EOF
[install] done${DESTDIR:+ (staged under $DESTDIR)}
  lib:    $LIB_DIR
  data:   $DATA_DIR/state.json
  env:    $ETC_DIR/{watchdog.env,alerts.env,ping.env}   (all 0600)
  units:  $UNIT_DIR/agent-{watchdog,deadman,broker}.service + agent-deadman.timer

下一步（在目标主机上人工执行，未配置前不要启动服务）:
  1) 编辑 $ETC_DIR/watchdog.env 写入 DEEPSEEK_API_KEY=<your-key>
  2) 编辑 $ETC_DIR/alerts.env 选择 ALERT_PLATFORM 并填写对应 <PLATFORM>_WEBHOOK_URL
  3) 可选：编辑 $ETC_DIR/ping.env 写入 PULSEWATCH_PING_URL（PulseWatch 免费 3 位）
  4) 预演告警卡片：
     python3 $BIN_DIR/notify_circuit.py --platform feishu --event circuit_open --state-file $DATA_DIR/state.json --dry-run
  5) 重新运行本脚本并加 --enable，或手工 systemctl enable --now agent-watchdog.service agent-deadman.timer
  6) 需要受限特权代理时再单独审阅并启用 agent-broker.service（默认不启用）
EOF
