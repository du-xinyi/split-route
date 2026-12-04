"""把配置和网络状态归纳成一句话，供窗口顶部和托盘显示。纯逻辑，不依赖界面。"""

from dataclasses import dataclass
from typing import Optional

from .config import Config
from .net import Status

# 可以一键处理的动作
SETTINGS, REAPPLY = "settings", "reapply"


@dataclass
class Summary:
    level: Optional[bool]  # True 正常 / False 需要注意 / None 中性
    title: str
    text: str = ""
    action: str = ""


def summarize(cfg: Config, st: Optional[Status], cfg_problem: str = "") -> Summary:
    if not cfg.configured:
        if cfg_problem:
            return Summary(False, "需要重新配置", f"{cfg_problem}请在网络设置中重新填写。", SETTINGS)
        return Summary(None, "尚未配置", "首次使用，请在网络设置中选择网卡并确认分流网关。", SETTINGS)
    if st is None:
        return Summary(None, "正在读取网络状态…")
    if st.dns_default_route is False and not st.wired.connected:
        # 正常情况下拔掉网线时 NM 会自动恢复；出现这种状态通常是手动改过 resolvectl
        return Summary(False, "列表外的域名无法解析", "有线未连接，而 WiFi 目前只解析列表域名。重新连接 WiFi 可恢复。")
    if not st.wifi.connected:
        return Summary(False if cfg.enabled else None, "WiFi 未连接", "连接到分流 WiFi 后才能分流。")
    if not st.on_split_wifi:
        return Summary(False if cfg.enabled else None, "当前 WiFi 不是分流连接",
                       f"当前连接是 {st.wifi.connection}，分流连接是 {'、'.join(cfg.wifi_connections)}。")
    rest = f"，其余流量走 {st.default_dev}" if st.default_dev else ""
    if st.applied:
        return Summary(True, "分流已生效", f"{len(cfg.domains)} 个域名经 {st.wifi.connection} 转发{rest}。")
    if cfg.enabled:
        keep = "自动保持会重新应用，也可以现在手动应用。" if cfg.auto_keep else ""
        return Summary(False, "分流已失效", f"WiFi 可能重连过。{keep}", REAPPLY)
    return Summary(None, "分流未启用", f"所有流量走默认出口 {st.default_dev}。" if st.default_dev else "")
