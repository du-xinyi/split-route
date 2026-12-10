"""查询与修改网络状态：封装 nmcli / ip / resolvectl。

所有修改都是运行时的（nmcli device modify），不需要管理员授权；
网卡重连或重启后失效，分流启用期间由界面自动重新应用。resolvectl 只用来查询。
"""

import ipaddress
import json
import os
import re
import subprocess
import sys
from dataclasses import dataclass, field
from typing import Optional

from .config import Config

def _command_env() -> dict:
    # 输出要用英文才好解析，但不能用 LC_ALL=C：nmcli 会把连接名里的中文等非 ASCII 字符输出成 ?，
    # 例如“有线连接 1”读回来是“???? 1”，再拿它去查连接配置就会失败。C.UTF-8 是英文且保留 UTF-8。
    env = {**os.environ, "LC_ALL": "C.UTF-8"}
    env.pop("LANGUAGE", None)  # 有些 gettext 版本在非 C 区域设置下仍按 LANGUAGE 翻译
    # PyInstaller 打包后会把 LD_LIBRARY_PATH 指向自带的库，调用系统命令前要恢复原值
    if getattr(sys, "frozen", False):
        orig = env.pop("LD_LIBRARY_PATH_ORIG", None)
        if orig is None:
            env.pop("LD_LIBRARY_PATH", None)
        else:
            env["LD_LIBRARY_PATH"] = orig
    return env


_ENV = _command_env()
_DOMAIN_RE = re.compile(r"^(?=.{1,253}$)([a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z][a-z0-9-]{0,62}$")
# 有线 DNS 的优先级要比 WiFi 高（数值更小）：同一个域名出现在多个连接上时，NM 只保留优先级最高的那个，
# 这样兜底路由域 ~. 只留在有线上。WiFi 的列表域名比 ~. 更具体，不受优先级影响。
WIRED_DNS_PRIORITY = 10
_IPV4_RE = re.compile(r"\b(\d{1,3}(?:\.\d{1,3}){3})\b")


class CommandError(RuntimeError):
    pass


def run(*args: str, timeout: float = 10) -> str:
    try:
        p = subprocess.run(args, env=_ENV, capture_output=True, text=True, timeout=timeout)
    except subprocess.TimeoutExpired:
        raise CommandError(f"{args[0]} 超时") from None
    except FileNotFoundError:
        raise CommandError(f"找不到命令 {args[0]}") from None
    if p.returncode != 0:
        msg = (p.stderr or p.stdout).strip() or f"退出码 {p.returncode}"
        raise CommandError(f"{' '.join(args[:3])}: {msg}")
    return p.stdout


# ---------- 解析（纯函数，便于测试） ----------

def parse_kv(text: str) -> dict:
    out = {}
    for line in text.splitlines():
        key, sep, value = line.partition(":")
        if sep:
            out[key.strip()] = value.strip()
    return out


def parse_link_values(text: str) -> list:
    """解析 `resolvectl domain|default-route <dev>` 的输出：'Link 3 (wlo1): a b c'。
    值多时 resolvectl 会折行，续行以空白开头。"""
    values, inside = [], False
    for line in text.splitlines():
        if line.startswith("Link ") and ":" in line:
            if inside:
                break
            inside = True
            values += line.split(":", 1)[1].split()
        elif inside and line[:1].isspace():
            values += line.split()
        elif inside:
            break
    return values


def parse_dhcp_domains(text: str) -> list:
    """从 `nmcli -t -f DHCP4.OPTION device show` 中取 domain_name / domain_search。"""
    out = []
    for line in text.splitlines():
        opt = line.partition(":")[2]
        key, sep, value = opt.partition(" = ")
        if sep and key in ("domain_name", "domain_search"):
            out += [d for d in value.split() if d not in out]
    return out


def parse_resolve(text: str) -> tuple:
    """解析 `resolvectl query --legend=no` 输出，返回 (IPv4 列表, link)。"""
    ips, link = [], None
    for line in text.splitlines():
        body, _, tail = line.partition("-- link:")
        if tail:
            link = tail.strip()
        if ":" in body and not ips:
            body = body.split(":", 1)[1]
        ips += [ip for ip in _IPV4_RE.findall(body) if ip not in ips]
    return ips, link


def normalize_domains(text: str) -> tuple:
    """每行/空白分隔一个域名，返回 (合法域名列表, 非法项列表)。"""
    good, bad = [], []
    for raw in text.replace(",", " ").split():
        d = raw.strip().lower().lstrip("~").strip(".")
        if d.startswith("*."):
            d = d[2:]
        if not d:
            continue
        if _DOMAIN_RE.match(d):
            if d not in good:
                good.append(d)
        else:
            bad.append(raw)
    return good, bad


def build_dns_search(profile_search: list, domains: list) -> list:
    out = list(profile_search)
    for d in domains:
        if f"~{d}" not in out:
            out.append(f"~{d}")
    return out


def with_catchall(search: list) -> list:
    """在 dns-search 中加入兜底路由域 ~.（已有则不重复）。"""
    return search if "~." in search else [*search, "~."]


def in_cidr(ip: str, cidr: str) -> bool:
    try:
        return ipaddress.ip_address(ip) in ipaddress.ip_network(cidr, strict=False)
    except ValueError:
        return False


# ---------- 查询 ----------

@dataclass
class DeviceInfo:
    name: str
    state_code: int = 0
    state: str = "不存在"
    connection: str = ""
    ipv4: str = ""
    gateway: str = ""

    @property
    def connected(self) -> bool:
        return self.state_code == 100


def state_text(info: DeviceInfo, wired: bool = False) -> str:
    """网卡未连接时给人看的状态。按 NetworkManager 的状态码翻译，不依赖 nmcli 输出的语言。"""
    code = info.state_code
    if 40 <= code <= 90:
        return "正在连接"
    labels = {10: "未托管", 20: "未插网线" if wired else "不可用", 30: "未连接",
              110: "正在断开", 120: "连接失败"}
    return labels.get(code, "不存在" if info.state == "不存在" else "未知")


def device_info(dev: str) -> DeviceInfo:
    try:
        kv = parse_kv(run("nmcli", "-t", "-e", "no", "-f", "GENERAL.STATE,GENERAL.CONNECTION,IP4.ADDRESS,IP4.GATEWAY",
                          "device", "show", dev))
    except CommandError:
        return DeviceInfo(dev)
    state = kv.get("GENERAL.STATE", "0 (unknown)")
    code, _, label = state.partition(" ")
    return DeviceInfo(
        name=dev,
        state_code=int(code) if code.isdigit() else 0,
        state=label.strip("()") or state,
        connection=kv.get("GENERAL.CONNECTION", ""),
        ipv4=kv.get("IP4.ADDRESS[1]", ""),
        gateway=kv.get("IP4.GATEWAY", ""),
    )


def route_get(ip: str) -> dict:
    try:
        data = json.loads(run("ip", "-j", "route", "get", ip) or "[]")
    except (CommandError, json.JSONDecodeError):
        return {}
    return data[0] if data else {}


def routes_exact(cidr: str) -> list:
    try:
        return json.loads(run("ip", "-j", "route", "show", "exact", cidr) or "[]")
    except (CommandError, json.JSONDecodeError):
        return []


def link_domains(dev: str) -> list:
    try:
        return parse_link_values(run("resolvectl", "domain", dev))
    except CommandError:
        return []


def link_default_route(dev: str) -> Optional[bool]:
    try:
        vals = parse_link_values(run("resolvectl", "default-route", dev))
    except CommandError:
        return None
    return {"yes": True, "no": False}.get(vals[0]) if vals else None


def resolve(host: str) -> tuple:
    return parse_resolve(run("resolvectl", "query", "--legend=no", host, timeout=8))


def profile_dns_search(conn: str) -> list:
    out = run("nmcli", "-g", "ipv4.dns-search", "connection", "show", conn).strip()
    return [s for s in out.split(",") if s]


def profile_dns_priority(conn: str) -> str:
    return run("nmcli", "-g", "ipv4.dns-priority", "connection", "show", conn).strip() or "0"


def dhcp_domains(dev: str) -> list:
    try:
        return parse_dhcp_domains(run("nmcli", "-t", "-f", "DHCP4.OPTION", "device", "show", dev))
    except CommandError:
        return []


@dataclass
class Status:
    wifi: DeviceInfo
    wired: DeviceInfo
    on_split_wifi: bool
    default_dev: str
    default_gw: str
    route_ok: bool
    route_desc: str
    active_domains: list = field(default_factory=list)
    missing_domains: list = field(default_factory=list)
    dns_default_route: Optional[bool] = None  # WiFi 是否解析列表外的域名，由 NM 根据各连接的 ~. 决定
    wired_catchall: bool = False  # 有线是否带着兜底路由域 ~.（“列表外域名走有线 DNS”生效）

    @property
    def applied(self) -> bool:
        return self.route_ok and not self.missing_domains


def collect_status(cfg: Config) -> Status:
    wifi = device_info(cfg.wifi_device)
    wired = device_info(cfg.wired_device)
    default = route_get("1.1.1.1")

    routes = routes_exact(cfg.fakeip_cidr)
    route_ok = any(r.get("dev") == cfg.wifi_device and r.get("gateway") == cfg.gateway for r in routes)
    route_desc = "；".join(f"via {r.get('gateway', '直连')} dev {r.get('dev', '?')}" for r in routes) or "未设置"

    active = []
    if wifi.connected:
        active = [d[1:] for d in link_domains(cfg.wifi_device) if d.startswith("~")]

    return Status(
        wifi=wifi,
        wired=wired,
        on_split_wifi=wifi.connected and wifi.connection in cfg.wifi_connections,
        default_dev=default.get("dev", ""),
        default_gw=default.get("gateway", ""),
        route_ok=route_ok,
        route_desc=route_desc,
        active_domains=active,
        missing_domains=[d for d in cfg.domains if d not in active],
        dns_default_route=link_default_route(cfg.wifi_device) if wifi.connected else None,
        wired_catchall=wired.connected and "~." in link_domains(cfg.wired_device),
    )


# ---------- 修改 ----------

def apply_routing(cfg: Config) -> None:
    """添加假 IP 路由，并把 WiFi 的 DNS 路由域设为 连接自带 + 列表域名（整体替换，删掉的域名会移除）。"""
    wifi = device_info(cfg.wifi_device)
    if not (wifi.connected and wifi.connection in cfg.wifi_connections):
        raise CommandError(f"{cfg.wifi_device} 未连接到指定的分流网络（当前：{wifi.connection or '未连接'}）")
    # 一旦设置了 dns-search，NM 就不再用 DHCP 下发的 domain_name（如 lan）作为搜索域，
    # 所以把它显式带上，保证短主机名解析不变。
    base = profile_dns_search(wifi.connection)
    base += [d for d in dhcp_domains(cfg.wifi_device) if d not in base]
    search = build_dns_search(base, cfg.domains)
    run("nmcli", "device", "modify", cfg.wifi_device,
        "+ipv4.routes", f"{cfg.fakeip_cidr} {cfg.gateway}",
        "ipv4.dns-search", ",".join(search))


def _wired_search_base(conn: str, dev: str) -> list:
    # 同 apply_routing：设置了 dns-search 后 NM 不再用 DHCP 下发的搜索域，要显式带上
    base = profile_dns_search(conn)
    return base + [d for d in dhcp_domains(dev) if d not in base]


def set_wired_catchall(cfg: Config, on: bool) -> None:
    """给有线加上（或撤掉）兜底路由域 ~.。

    加上后，NM 会自动把 WiFi 的 DNS default-route 设为 no：列表外的域名只走有线，
    列表域名仍走 WiFi。拔掉网线时 ~. 随连接撤下，NM 再把 default-route 交还 WiFi。
    撤掉时恢复为有线连接配置里的 dns-search 和 dns-priority。"""
    wired = device_info(cfg.wired_device)
    if not wired.connected:
        if on:
            raise CommandError(f"{cfg.wired_device} 未连接")
        return  # 运行时设置已随连接撤下
    if on:
        search = with_catchall(_wired_search_base(wired.connection, cfg.wired_device))
        priority = str(WIRED_DNS_PRIORITY)
    else:
        search = profile_dns_search(wired.connection)
        priority = profile_dns_priority(wired.connection)
    run("nmcli", "device", "modify", cfg.wired_device,
        "ipv4.dns-search", ",".join(search), "ipv4.dns-priority", priority)


def enable(cfg: Config) -> None:
    apply_routing(cfg)
    if cfg.dns_exclusive and device_info(cfg.wired_device).connected:
        set_wired_catchall(cfg, True)


def disable(cfg: Config) -> None:
    """恢复到连接配置本身的状态（撤销所有运行时修改）。"""
    if device_info(cfg.wifi_device).connected:
        run("nmcli", "device", "reapply", cfg.wifi_device)
    if "~." in link_domains(cfg.wired_device):
        set_wired_catchall(cfg, False)


def maintain_plan(cfg: Config, st: Status) -> list:
    """分流启用期间自动维持需要执行的动作：[(说明, 函数), ...]。拔掉网线后的 DNS 切换由 NM 自动完成，不需要处理。"""
    plan = []
    if cfg.enabled and st.on_split_wifi and not st.applied:
        plan.append(("重新应用分流", lambda: apply_routing(cfg)))
    if (cfg.enabled and cfg.dns_exclusive and st.on_split_wifi
            and st.wired.connected and not st.wired_catchall):
        plan.append(("有线已连接，列表外域名改走有线 DNS", lambda: set_wired_catchall(cfg, True)))
    return plan
