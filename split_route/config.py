"""配置：保存在 ~/.config/split-route/config.json。"""

import json
import os
from dataclasses import asdict, dataclass, field
from pathlib import Path

CONFIG_PATH = Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config")) / "split-route" / "config.json"

DEFAULT_DOMAINS = [
    "anthropic.com", "claude.ai", "claude.com", "claude.app", "claudeusercontent.com", "claudemcpcontent.com",
    "hcaptcha.com", "http-intake.logs.us5.datadoghq.com", "browser-intake-us5-datadoghq.com",
    "o1158394.ingest.us.sentry.io",
    "openai.com", "api.openai.org", "chatgpt.com", "oaistatic.com", "oaiusercontent.com",
    "oaistatsig.com", "cdn.openaimerge.com", "challenges.cloudflare.com",
    "cdn.workos.com", "forwarder.workos.com", "frontend-apps-multi-region.workos.com",
    "images.workoscdn.com", "setup.workos.com", "workos.imgix.net",
    "o207216.ingest.sentry.io", "o33249.ingest.sentry.io", "o33249.ingest.us.sentry.io",
    "rum.browser-intake-datadoghq.com",
    # 插件、更新和 Artifact 使用共享服务，其他程序访问同域名时也会分流。
    "github.com", "githubusercontent.com", "githubassets.com", "github-cloud.s3.amazonaws.com",
    "registry.npmjs.org", "formulae.brew.sh", "ghcr.io", "cdnjs.cloudflare.com",
    "cdn.jsdelivr.net", "cdn.tailwindcss.com", "code.jquery.com", "unpkg.com",
    "google.com", "google.com.hk", "googleapis.com", "gstatic.com", "googleusercontent.com",
    "googlevideo.com", "youtube.com", "ytimg.com", "ggpht.com", "gmail.com", "goo.gl",
    "twitter.com", "x.com", "twimg.com", "t.co",
]


@dataclass
class Config:
    wifi_device: str = ""
    wired_device: str = ""
    wifi_connections: list[str] = field(default_factory=list)
    gateway: str = ""
    fakeip_cidr: str = "198.18.0.0/15"
    domains: list = field(default_factory=lambda: list(DEFAULT_DOMAINS))
    test_host_listed: str = "www.google.com"
    test_host_other: str = "www.baidu.com"
    # 期望状态，供“自动保持”使用
    enabled: bool = False
    dns_exclusive: bool = True
    auto_keep: bool = True

    @property
    def configured(self) -> bool:
        return all((self.wifi_device, self.wired_device, self.wifi_connections, self.gateway, self.fakeip_cidr))


class ConfigError(ValueError):
    """配置文件存在，但内容无法使用。"""


def _expected(default) -> str:
    if isinstance(default, list):
        return "字符串列表"
    return "true 或 false" if isinstance(default, bool) else "字符串"


def _type_ok(value, default) -> bool:
    if isinstance(default, list):
        return isinstance(value, list) and all(isinstance(v, str) for v in value)
    return type(value) is type(default)


def load(path: Path = CONFIG_PATH) -> Config:
    """文件不存在时返回默认配置；存在但无法使用时抛出 ConfigError。"""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return Config()
    except OSError as e:
        raise ConfigError(f"无法读取：{e.strerror or e}") from None
    except json.JSONDecodeError as e:
        raise ConfigError(f"第 {e.lineno} 行第 {e.colno} 列有 JSON 语法错误") from None
    except UnicodeDecodeError:
        raise ConfigError("不是 UTF-8 文本") from None
    if not isinstance(data, dict):
        raise ConfigError("最外层应当是 JSON 对象")
    if "z_connections" in data:
        data.setdefault("wifi_connections", data.pop("z_connections"))
    defaults = asdict(Config())
    values = {k: v for k, v in data.items() if k in defaults}
    for key, value in values.items():
        if not _type_ok(value, defaults[key]):
            raise ConfigError(f"{key} 应当是 {_expected(defaults[key])}")
    return Config(**values)


def load_or_reset(path: Path = CONFIG_PATH) -> tuple[Config, str]:
    """读取配置，返回 (配置, 给用户看的问题说明)。

    文件无法使用时改用默认配置，并把原文件改名为 config.json.bad，
    以免之后保存时把它覆盖掉。
    """
    try:
        return load(path), ""
    except ConfigError as e:
        problem = f"配置文件无法使用（{e}），已改用默认设置。"
    bad = path.with_name(path.name + ".bad")
    try:
        path.replace(bad)
    except OSError:
        return Config(), problem
    return Config(), f"{problem}原文件已另存为 {bad}。"


def save(cfg: Config, path: Path = CONFIG_PATH) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(asdict(cfg), ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    tmp.replace(path)
