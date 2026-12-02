# 分流路由

分流路由是一个 Linux 桌面工具。它通过开启 fake-IP 模式的 WiFi 网关转发指定域名的 IPv4 流量，其余流量使用系统默认出口。窗口可查看状态、启停分流和诊断域名的实际出口。

## 使用条件

- Linux 桌面通过 NetworkManager 管理网卡，并使用 systemd-resolved 解析 DNS。
- WiFi 已连接到提供 fake-IP DNS 和转发的网络。有线若用于普通流量，应当是系统默认出口。
- 系统有 `nmcli`、`ip` 和 `resolvectl`。调整 WiFi 的默认 DNS 设置时，系统可能要求管理员授权。

## 启动与打包

界面用 PySide6（Qt Widgets，Fusion 风格）。打包成单文件可执行程序 `dist/split-route`，自带 Python 和 Qt，运行时不依赖 Python 环境。

```sh
./build.sh              # 只打包
./build.sh --install    # 打包并安装到 ~/.local/bin/split-route 和应用菜单（含图标）
./build.sh --uninstall  # 卸载（配置保留）
```

- 构建需要 [uv](https://docs.astral.sh/uv/)，依赖写在 `pyproject.toml` 里，PyInstaller 配置在 `split-route.spec`。
- 产物与构建机的 glibc 绑定（当前为 2.39），可以在 Ubuntu 24.04 及更新的系统上运行。Qt 的 xcb 平台插件需要系统有 `libxcb-cursor0`；显卡驱动、字体和 `nmcli` 等命令使用系统自带的。

开发时可以不打包，直接运行：

```sh
./split-route.py               # 自动切换到 .venv 运行；没有 .venv 时先执行 uv sync
uv run python -m unittest -v   # 测试
```

开发和打包用的 Python 版本由 `.python-version` 固定在 3.12；`pyproject.toml` 的 `requires-python` 是 `>=3.10`。

## 首次配置

1. 打开窗口中的「网络设置」，填写分流用的 WiFi 网卡、默认出口所用的有线网卡，以及允许分流的 NetworkManager WiFi 连接名称。连接名称可以填多个。
2. 填写 WiFi 网关的 IPv4 地址和代理实际使用的假 IP 网段。假 IP 网段预填 `198.18.0.0/15`，可按网关的配置修改。可用 `nmcli device status` 核对网卡和连接名称。
3. 保存设置并检查「分流域名」列表，确认后打开分流开关。首次保存网络设置时，分流保持关闭。
4. 在「诊断」点击「测试」，检查列表内的测试域名是否得到假 IP、出口是否为分流 WiFi。列表外的测试域名应走系统默认出口。

## 分流与自动保持

工具将假 IP 地址段的路由指向配置的 WiFi 网关，并用 systemd-resolved 的路由域 `~domain` 将列表域名交给该 WiFi 的 DNS 解析。有线连接时可打开「WiFi 只解析列表域名」，让普通 DNS 查询走有线。

Claude 和 Codex 的默认列表包含服务、登录验证、内容分发和遥测域名，也包含 GitHub、npm 注册表等插件和更新来源。规则匹配域名及其子域名，对本机使用系统 DNS 的程序生效。自定义 API 网关、MCP 服务和工具访问的其他网站可在「分流域名」中追加。

路由和 DNS 修改对当前连接生效，WiFi 重连或系统重启可能使其失效。启用「自动保持」后，只要程序在运行（窗口可以关掉，见下一节），工具会在 WiFi 重连后重新应用分流，并在插拔网线时按需切换 WiFi 的默认 DNS。关闭分流会恢复 WiFi 连接配置。

## 窗口与托盘

- 窗口顶部用一句话总结当前状态；需要处理时（未配置、分流失效、列表外域名无法解析）会带一个处理按钮。
- 桌面有系统托盘时，关闭窗口只是把程序收进托盘，分流和「自动保持」继续工作。托盘图标的颜色表示状态：蓝色为已生效，橙色为需要处理，灰色为未启用。从托盘菜单可以重新打开窗口或退出，窗口里按 Ctrl+Q 也可以退出。
- 桌面没有系统托盘时，关闭窗口就是退出。
- 程序只运行一个实例。已经在运行时再次启动，会把已有的窗口显示出来。
- 图标是 `assets/icon.svg`，窗口、托盘和应用菜单共用。托盘上的橙色和灰色版本是程序替换其中三个颜色得到的。
- 界面跟随系统的浅色或深色设置。
- 字体随程序分发，放在 `assets/fonts`：正文用 Noto Sans CJK SC（GB2312 子集），域名和地址用 JetBrains Mono。两者都是 SIL OFL 1.1 许可，许可文件在同一目录。子集外的生僻字由系统字体补齐。

## 配置

本地设置保存在 `~/.config/split-route/config.json`。若设置了 `XDG_CONFIG_HOME`，则保存在该目录下的 `split-route/config.json`。

配置文件有 JSON 语法错误或某个键的类型不对时，工具改用默认设置启动，并把原文件改名为 `config.json.bad`。修好后把它改回 `config.json` 即可恢复。

| 键 | 默认值 | 说明 |
|---|---|---|
| `wifi_device` / `wired_device` | 空 | 分流 WiFi 网卡和有线网卡 |
| `wifi_connections` | `[]` | 允许分流的 WiFi 连接名称，兼容旧键 `z_connections` |
| `gateway` / `fakeip_cidr` | 空 / `198.18.0.0/15` | IPv4 网关和假 IP 网段 |
| `domains` | 包含 Claude、OpenAI、Google、X 等域名 | 可在界面编辑 |
| `test_host_listed` / `test_host_other` | `www.google.com` / `www.baidu.com` | 诊断用域名，自定义域名列表后可按需调整 |
| `enabled` / `dns_exclusive` / `auto_keep` | `false` / `true` / `true` | 分流、WiFi 只解析列表域名和自动保持的期望状态 |

## 许可

代码以 [MIT](LICENSE) 许可发布。`assets/fonts` 中的字体使用 SIL OFL 1.1 许可，见同目录的许可文件。
