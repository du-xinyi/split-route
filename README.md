# 分流路由

分流路由是一个 Linux 桌面工具，用于电脑同时连着有线网络和一个代理 WiFi 的情况。它让列表里的域名经代理 WiFi 访问，其余流量照常走有线。窗口里可以查看分流状态、开关分流，并测试某个域名实际从哪块网卡出去。

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="assets/screenshots/screenshot-dark.png">
  <img src="assets/screenshots/screenshot-light.png" alt="分流路由窗口：分流已生效，网络状态和诊断结果均正常" width="480">
</picture>

## 适用场景

```
             ┌─ 有线 ─→ 普通网络（系统默认出口）
  这台电脑 ──┤
             └─ WiFi ─→ 代理网关（fake-IP 模式）─→ 列表里的域名
```

代理网关通常是一台运行 mihomo/Clash 等代理、开启了 fake-IP 模式的路由器。这个 WiFi 的 DNS 会把域名解析成假 IP（默认在 `198.18.0.0/15` 内），网关再把发往假 IP 的流量交给代理。

如果只连这个 WiFi，所有流量都会经过代理。用这个工具后，只有列表里的域名经 WiFi 解析和转发，其余流量仍走有线。

## 工作原理

打开分流时，工具对 WiFi 网卡做两处临时修改：

1. 添加一条路由，让假 IP 网段经 WiFi 网关转发。
2. 用 systemd-resolved 的路由域（`~domain`）把列表域名交给 WiFi 的 DNS 解析。规则包括子域名。

插着网线时可以打开「列表外域名走有线 DNS」（默认打开）。否则列表外的域名会同时交给有线和 WiFi 解析，WiFi 的网关对任何域名都会立即返回假 IP，流量就会绕到代理上。做法是给有线加上兜底路由域 `~.`，并把有线的 DNS 优先级设为 10（比 WiFi 默认的 100 更优先），NetworkManager 随即让 WiFi 只解析列表域名。拔掉网线时 `~.` 随连接撤下，WiFi 自动接管全部域名。整个过程不需要管理员授权；插回网线后，程序会自动重新设置。

这些修改只对当前连接生效，不会写入 NetworkManager 的连接配置。关闭分流时，工具用 `nmcli device reapply` 把 WiFi 恢复到连接配置本身的状态，并把有线的 DNS 设置恢复为连接配置里的值。

## 使用条件

- Linux 桌面，用 NetworkManager 管理网卡，用 systemd-resolved 解析 DNS（Ubuntu、Fedora 等发行版的默认配置即是如此）。
- 系统有 `nmcli`、`ip` 和 `resolvectl` 命令。
- WiFi 连接到提供 fake-IP DNS 和转发的网关。有线用于普通流量，应当是系统的默认出口。

## 安装

目前需要从源码打包。构建前先安装 [uv](https://docs.astral.sh/uv/) 和 `libxcb-cursor0`（Qt 6.5 起 xcb 平台插件依赖它；Ubuntu/Debian：`sudo apt install libxcb-cursor0`）：

```sh
git clone https://github.com/du-xinyi/split-route.git
cd split-route
./build.sh --install    # 打包并安装到 ~/.local/bin/split-route，同时添加到应用菜单
```

打包出的 `dist/split-route` 是单文件可执行程序，自带 Python 和 Qt，运行时不需要 Python 环境。`libxcb-cursor0` 也打进了包里，运行的机器不必另装。它需要系统的 glibc 不低于构建机（Ubuntu 24.04 构建时为 2.39）。

应用菜单里的条目和图标由程序自己登记（`~/.local/share/applications/local.SplitRoute.desktop` 和 `~/.local/share/icons/hicolor/scalable/apps/local.SplitRoute.svg`），文件管理器里的可执行文件也会显示同一个图标。打包后的程序每次启动都会检查一遍：内容没变就不改；程序换了位置，菜单条目和开机自动启动项会跟着指向它；拷到别的电脑上，第一次启动就有图标。也可以运行 `split-route --install` 只登记、不启动。

卸载：`./build.sh --uninstall`，开机自动启动项会一并删除，配置文件会保留。卸载后如果又运行了别处的一份打包程序（比如 `dist/split-route`），它会重新登记菜单条目。

## 首次配置

1. 点击「网络」右侧的「设置」（未配置时窗口顶部的提示里有「网络设置」按钮），选择分流用的 WiFi 网卡和有线网卡，填写允许分流的 WiFi 连接名称（可以填多个）。可以用 `nmcli device status` 核对网卡和连接名称。
2. 填写 WiFi 网关的 IPv4 地址和代理使用的假 IP 网段。假 IP 网段预填 `198.18.0.0/15`，请按网关的实际配置修改。
3. 保存后检查「分流域名」列表，确认无误再打开分流开关。首次保存网络设置时，分流保持关闭。
4. 在「诊断」中点击「测试」：上面一个是列表内的测试域名，应当得到假 IP、从 WiFi 出去；下面一个是列表外的，应当从有线出去。

## 分流域名

默认列表有 59 个域名，包括：

- Claude、ChatGPT 和 Codex 的服务、登录验证、内容分发和遥测域名；
- 它们的插件和更新用到的 GitHub、npm 注册表、jsDelivr 等；
- Hugging Face Hub、模型和数据集下载（`huggingface.co`、`hf.co`），以及 Spaces 应用（`hf.space`）；
- Google、YouTube 和 X。

Persona 身份验证、GitHub、npm、jsDelivr 等是许多程序共用的服务，加入列表后，所有程序对它们的访问都会被分流。

升级会保留已保存的域名列表。可以在「分流域名」里增删条目，每行一个。例如，添加 `withpersona.com` 即可覆盖 Persona 及其子域名。分流打开时，保存后立即生效。

## 日常使用

- **自动恢复**：WiFi 重连或系统重启后，临时修改会失效。分流启用期间，只要程序在运行，它会在 WiFi 重连后重新应用分流，插回网线后重新让有线接管列表外的域名。
- **开机自动启动**：打开后，登录桌面时程序在后台启动并收进托盘，开机后自动恢复分流。开关对应 `~/.config/autostart/local.SplitRoute.desktop`，在桌面的「启动应用程序」设置里关掉它也一样。登录时托盘还没就绪的话，程序最多等 30 秒，仍然没有托盘就显示窗口。
- **托盘**：桌面有系统托盘时，关闭窗口只是收进托盘，分流继续工作，失效时照常自动恢复。托盘图标为蓝色表示分流已生效，橙色表示需要处理，灰色表示未启用。退出程序要用托盘菜单或 Ctrl+Q。桌面没有托盘时，关闭窗口即退出。
- **退出时恢复网络**：退出程序（包括在终端按 Ctrl+C、注销和关机）时撤销分流对网络的修改，网络回到连接配置本身的状态。「启用域名分流」的选择保留，下次启动会重新应用。
- **状态提示**：窗口顶部用一句话说明当前状态。遇到未配置、分流失效、列表外域名无法解析等情况时，会附带一个处理按钮。
- 程序同时只运行一个实例。再次启动时，会显示已经在运行的那个窗口。
- 界面跟随系统的浅色或深色设置。

## 配置文件

配置保存在 `~/.config/split-route/config.json`，设置了 `XDG_CONFIG_HOME` 时保存在 `$XDG_CONFIG_HOME/split-route/config.json`。

如果文件有 JSON 语法错误或某个值的类型不对，工具会改用默认设置启动，并把原文件改名为 `config.json.bad`。修好后改回 `config.json` 即可。

| 键 | 默认值 | 说明 |
|---|---|---|
| `wifi_device` / `wired_device` | 空 | 分流 WiFi 网卡和有线网卡 |
| `wifi_connections` | `[]` | 允许分流的 WiFi 连接名称 |
| `gateway` / `fakeip_cidr` | 空 / `198.18.0.0/15` | IPv4 网关和假 IP 网段 |
| `domains` | 见「分流域名」 | 可在界面编辑 |
| `test_host_listed` / `test_host_other` | `www.google.com` / `www.baidu.com` | 诊断用的列表内、列表外域名，修改域名列表后可按需调整 |
| `enabled` / `dns_exclusive` | `false` / `true` | 分流、列表外域名走有线 DNS 的期望状态，启用期间程序会自动维持 |

## 限制

- 只处理 IPv4。
- 只对使用系统 DNS 的程序生效。自带 DNS 的程序不受影响，例如开启了安全 DNS（DoH）的浏览器。

## 常见问题

### 列表里的域名经常超时，列表外的正常

列表域名的 DNS 查询和流量都经过 WiFi，WiFi 链路一丢包，这些域名就会时快时慢、经常超时。先测一下到 WiFi 网关的丢包：

```sh
ping -c 50 <WiFi 网关>
```

有明显丢包，就是无线链路的问题，与分流设置无关，可以检查信号、信道和网卡驱动。

已知的一例：MediaTek MT7925 网卡（驱动 `mt7925e`）开着 PCIe ASPM 时，丢包可达 30% 以上。关闭 WiFi 省电无效，关闭 ASPM 后丢包降为 0：

```sh
echo "options mt7925e disable_aspm=1" | sudo tee /etc/modprobe.d/mt7925e.conf
sudo modprobe -r mt7925e && sudo modprobe mt7925e   # 立即生效，WiFi 会断开十几秒
```

## 开发

```sh
./split-route.py               # 直接运行；没有 .venv 时先执行 uv sync
uv run python -m unittest -v   # 运行测试
./build.sh                     # 只打包，产物在 dist/split-route
```

- 直接从源码运行同样需要系统装有 `libxcb-cursor0`。缺少它时，X11 桌面上程序会提示安装后退出；Wayland 桌面上改用 Wayland 显示。
- 界面使用 PySide6（Qt Widgets，Fusion 风格）。PyInstaller 配置在 `split-route.spec`。
- 开发和打包用的 Python 由 `.python-version` 固定为 3.12，`pyproject.toml` 要求 `>=3.10`。
- 代码结构：`split_route/net.py` 封装 `nmcli`、`ip`、`resolvectl`；`config.py` 读写配置；`summary.py` 把状态归纳成顶部提示；`app.py`、`network_settings.py` 和 `theme.py` 是界面。
- 字体随程序分发，放在 `assets/fonts`：正文用 Noto Sans CJK SC 的 GB2312 子集，域名和地址用 JetBrains Mono。子集以外的字由系统字体补齐。

## 许可

代码以 [MIT](LICENSE) 许可发布。`assets/fonts` 中的字体使用 SIL OFL 1.1 许可，许可文件在同一目录。
