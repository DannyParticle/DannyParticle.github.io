---
title: 从源码编译一个 Windows 版 Strawberry：1.2.31 折腾记
date: 2026-12-10T20:00:00+08:00
category: 折腾记
excerpt: 官网不发 Windows 包，那就用 MSYS2 自己编一个；顺手修了 DPI、字体、单实例和电台。
cover: /blog-covers/strawberry-01-build.png
---

> 这是「Strawberry 折腾」系列的第一篇。[第二篇](/blog/strawberry-plugin-sdk/)讲插件系统与 SDK，[第三篇](/blog/strawberry-lyrics-plugin/)讲歌词插件。

想在 Windows 上听本地曲库，绕了一圈还是回到 Strawberry。它是 Linux 上的老伙计：C++ / Qt 6 / GStreamer 写的开源播放器，GPL-3.0-or-later，曲库管理、流媒体、音效该有的都有。

问题是官网只发 Linux 包。Windows 和 macOS 版被锁在 Patreon 赞助区，GitHub Releases 里翻遍一百个版本，全是 `.deb`、`.rpm`、`.tar.xz`。

那就自己编一个。

## 一、先确认 Windows 包到底在哪

这一步比想象中重要，因为很容易装错东西。

- `winget search strawberry` 只有一个 **Strawberry Perl** —— 那是 Perl 发行版，不是音乐播放器。
- GitHub 上游 Releases 从来不发 Windows 二进制。
- 官网写得很清楚：Windows / macOS 构建在 Patreon（每月 7 美元）。
- Chocolatey 社区源里有一个 `strawberrymusicplayer` 1.2.11，安装包内嵌了官方 MSVC 构建，SHA256 也能对上。但它是第三方转存，版本停在 2025 年 5 月，而且没有签名。

先用 1.2.11 顶了一阵，最后还是决定：从源码编 1.2.31。至少产物可溯源，也能自己打补丁。

## 二、工具链

Windows 上编 Qt 6 程序，最省事的组合是 MSYS2 的 UCRT64 环境：

| 组件 | 版本 |
|---|---|
| GCC | 16.2.0 |
| Qt | 6.12.1 |
| GStreamer | 1.28.9 |
| TagLib | 2.3.2 |
| CMake / Ninja | MSYS2 自带 |

配置时关掉三个可选组件：MTP 设备同步、iPod classic 支持、QtSparkle 自动更新 —— MSYS2 里没有对应的包，而且自动更新对自编译版本来说也没用（上游的更新源指向 Patreon 页面，连官方版都下载不了）。

中文翻译是编进 exe 的（`HAVE_TRANSLATIONS` 开、`INSTALL_TRANSLATIONS` 关），所以启动就是简体中文，不需要额外装 `.qm` 文件。

## 三、四个环境坑

真正花时间的不是写代码，是让工具链在这台机器上跑起来。

**1. 沙箱只允许写工作区，MinGW 又不认中文路径。**

构建进程只能在会话工作区里写文件，而 `as.exe` / `ld.exe` 遇到中文用户名会直接变成 `?????`。解法是用 `subst` 把工作区映射成一个纯 ASCII 盘符：

```bat
rem 换成你自己的构建目录
subst S: /d >nul 2>&1
subst S: "C:\work\sb-tmp"
```

构建树、临时目录、ccache 全部指到 `S:\`。`subst` 重启后会消失，所以重建脚本里每次都重建一次。

**2. MSYS2 包的硬链接装不上。**

`pacman` 解包时报 `Permission denied`，`gcc.exe`、`ld.exe` 这些关键文件直接缺失。查下来是硬链接在沙箱里创建失败，实际受影响的有 8 个包、约 1600 个文件。最后按包归档里的硬链接指向逐个复制回来。

**3. pacman 建不了 `db.lck`。**

同样是写权限问题。GStreamer 的插件包没法用 pacman 装，只好手动下载、解包，再用 PowerShell 铺到应用目录里。

**4. `getopt_long` 需要宽字符版。**

mingw-w64 自带的窄字符 `getopt` 和 Strawberry 的用法不兼容（`optarg` 是 `wchar_t*`）。换成 [nanoporetech/getopt-win32](https://github.com/nanoporetech/getopt-win32)，编成 `libgetopt.dll`，链接才过。

这四个坑解决完，941 个构建目标一次跑通。产物 386 个文件、222.6 MB，中文界面，GStreamer 插件齐全。

## 四、编出来了，然后打不开

第一次双击桌面图标，什么都没发生。

日志里是：

```text
Strawberry is already running - activating existing window (1)
Connection timed out
Could not send message to primary instance.
```

根因在 `KDSingleApplication` 和 `main.cpp` 的配合：

```cpp
if (!single_app.isPrimaryInstance()) {
    if (!single_app.sendMessage(options.Serialize())) {
        qLog(Error) << "Could not send message to primary instance.";
    }
    return 0;   // 联系不上也退出
}
```

单实例锁文件建不出来时，程序会误判「已有实例在运行」；去联系那个不存在的实例，超时；然后 `return 0`，静默退出。不报错、不弹窗、不留痕迹。

`KDSingleApplication` 里还有一句 `lockFile->setStaleLockTime(0)` —— 锁永远不会被判定为过期，进程被强杀之后，残留锁会一直挡着。

修法很简单：只有「确实联系上了已有实例」才退出；联系不上就照常启动。

```cpp
if (single_app.sendMessage(options.Serialize())) {
    return 0;
}
qLog(Error) << "Could not send message to primary instance - starting anyway.";
```

另外还有一层 SmartScreen：exe 没有代码签名，Windows 不认识它，双击时弹「Windows 已保护你的电脑」。这不是 bug，点「仍要运行」即可。想要彻底不弹，只能自签名并信任证书 —— 这个留到后面的 build 里做。

## 五、看起来不像原生应用

能跑起来之后，观感问题暴露了：125% / 150% 缩放下整个界面发虚，任务栏图标也不对。

根因是 `windres.rc.in` 里只有一行图标声明，**没有 application manifest**。没有 manifest，Windows 就不知道程序是 DPI 感知的，于是按位图拉伸整个窗口 —— 文字、图标一起糊。

补上 `app.manifest`：

- `PerMonitorV2` DPI 感知
- Common Controls v6
- UTF-8 代码页
- 长路径支持

顺手把字体也做了。Strawberry 原本只有「上下文面板」和「OSD 通知」能设字体，播放列表和收藏库是跟系统走的。新增「设置 → 外观 → 字体」，三行：全局、播放列表、收藏库；每行可以**分别选西文字体和中文字体**，字号 6–99 pt。

实现走 `QFont::setFamilies()` 的回退链：西文在前、中文在后，Qt 按字符逐个匹配。**不碰字重**，不会把常规体合成伪粗体。字体文件放在 `Strawberry\fonts\`，用 `QFontDatabase::addApplicationFont()` 加载，**只对这个应用生效**，不写系统字体库。

内置了四套：霞鹜文楷、MiSans、HarmonyOS Sans SC、Ubuntu（附带 Ubuntu Mono）。默认中文霞鹜文楷、西文 Ubuntu Regular、11 pt。

还修了两个小毛病：

- **赞助提示每次弹**：对话框的「不再显示」从来没被写入过；而且源码里它挂在 `HAVE_QTSPARKLE` 的条件后面，没编 QtSparkle 时门控失效。改成默认 `true`，并且勾选后立即写入。
- **草莓背景不显示**：`data/style/strawberry.css` 里 `url(:pictures/...)` 少了一个斜杠（应为 `:/pictures/`），`background-repeat: none` 也是非法值（Qt 只认 `no-repeat`）。

## 六、插件系统：为后面的歌词插件留门

主程序编一次要等很久，以后每加一个功能都重编不现实。所以这一版顺手加了插件系统：

- 用 Qt 标准的 `QPluginLoader` + `Q_DECLARE_INTERFACE`
- 扫描 `<exe 目录>\plugins\*.dll`
- 插件加载失败只记日志，**绝不阻塞主程序启动**
- 没有 `plugins\` 目录也不报错
- 菜单「插件 → 插件管理器」查看已加载插件和状态

第一版接口是 `Initialize(Application *app)`，插件能拿到主程序指针，理论上什么都能干。这个设计后来被证明不够 —— 这是第二篇的主题。

## 七、能发吗：GPL 与隐私

Strawberry 是 **GPL-3.0-or-later**。这意味着：

- 分发二进制时，必须同时提供对应的完整源码（上游 1.2.31 + 本仓库的改动 + 构建脚本）
- 整体必须继续按 GPL-3.0-or-later 发布
- 保留全部版权声明和许可证文本

还有两个协议雷：

- **`a52dec` 是 GPL-2.0-only**，和 GPL-3.0 不兼容。它只提供 AC3 解码，对音乐播放器基本没用，直接从包里剔除。
- **`libx264` 标的是 `custom`**（GPL-2+ / 商业双授权），公开分发前要自己核实。

另一个必须说明的发现：上游源码包自带 `src/apicredentials.h`，里面有一个 **64 个字符的明文密钥**，以及用它加密的 Last.fm / Spotify / Tidal / Genius / Discogs / Musixmatch 等服务的凭据。官方二进制同样包含这些（不打包就用不了在线功能），但它**不该由我们再转发一次**。仓库里把 `apicredentials.h` 加进 `.gitignore`，patch 也确认不含凭据。

隐私扫描还扫出几处自己制造的问题：扫描脚本里硬编码了用户名和主机名；`credscan.py` 里硬编码了构建路径和一个拼音名字；`deploy.ps1` 里硬编码了构建盘符。公开仓库里出现真名，比不扫还糟。全部改成占位符或参数。

最后，第一版的两个包各 114.6 MB，超过 GitHub 单文件 100 MB 限制，只能放 Release 附件，仓库里只放源码、文档、patch 和许可证。

## 八、build 2 / build 3：运行时才是真坑

第一版发出去之后，日常使用暴露了三个问题，修起来比编译还折腾。

**1. 电台放不出来。**

先发现缺 AAC 解码（`libgstfaad`）和 HLS / DASH / Smooth Streaming 插件；补上之后，HTTPS 电台还是全挂：

```text
Failed to load TLS database: Failed to load system trust store
streaming stopped, reason error (-5)
```

应用目录里 `gio-modules` 是空的，GnuTLS 运行时、p11-kit 信任模块、CA 证书包、GSettings schema 全缺。补文件，再在 `gststartup.cpp` 里按「文件存在才设」的方式指过去：

- `GSETTINGS_SCHEMA_DIR`
- `SSL_CERT_FILE`
- `P11_KIT_MODULE_PATH`

TLS 通了之后又冒出一个 `Missing GStreamer plugin`：之前只从 `gst-plugins-bad` 里挑了 5 个插件，漏了 `tsdemux` —— 而 HLS 的分片就是 MPEG-TS，所以 HLS 电台必然失败。最后改成全量带 `gst-plugins-bad`（排除 `faac` / `fdkaac`），插件总数从 111 涨到 245。

还有一个台始终不行：`qtfm.cn` 不支持 `Range` 请求，GStreamer 要 206 它回 200。这是服务端限制，只能认栽。

**2. 音量每次启动都回到 9%。**

引擎会在管道初始化、淡入淡出、音频设备切换时上报音量。原逻辑把这些临时值也当成用户设置存了下来。

第一次修复只去掉了「5 秒后自动保存」，但 `SetVolumeFromEngine` 仍然会改写 `volume_`，退出时 `SaveVolume()` 写的还是它 —— 问题只是从「5 秒后」变成「退出时」。被提醒之后才改成两个成员：`volume_` 是当前值/UI，`volume_pref_` 是用户偏好；只有滑块和快捷键会更新后者，退出只存后者。

**3. SmartScreen 每次弹。**

用 PowerShell 的 `Set-AuthenticodeSignature` 做自签名证书（`CN=Strawberry Community Build`，10 年），导入「受信任的根证书颁发机构」和「受信任的发布者」。证书文件也放进仓库，别人可以自己导入。

> 自签名不等于公开受信任。换一台机器、换一个账户，都要重新导入。

## 九、结果

现在有三个 build：

| 版本 | 内容 |
|---|---|
| build 1（12-08） | 从源码编译、中文、DPI、字体、插件系统 |
| build 2（12-10） | 修 AAC/HLS 电台、音量持久化、自签名 |
| build 3（12-10） | 修 TLS 信任库、补全 `gst-plugins-bad`、音量偏好真正分离 |

安装版和绿色版都在 Release 里，约 122 MB，含完整 Qt6 / GStreamer 运行时。仓库里是源码说明、patch、许可证和隐私扫描脚本。

- 仓库：<https://github.com/DannyParticle/strawberry-community-build>
- 发布：<https://github.com/DannyParticle/strawberry-community-build/releases>

## 十、几句总结

自编译一个桌面软件，编译本身反而是最简单的一步。真正难的是：

- **工具链**：路径编码、硬链接、沙箱写权限，每一个都能让 941 个目标停在半路。
- **运行时依赖**：能启动不代表能播；TLS 证书、GStreamer 插件、GSettings schema 都是隐形的。
- **协议**：GPL 不是摆设，源码、许可证、修改声明都要跟着走。
- **隐私**：扫描器自己也可能泄露信息。
- **签名**：没有代码签名，SmartScreen 就会一直拦；自签名只能解决本机。

下一篇讲插件系统：怎么让新功能不用重编主程序，以及为什么「插件不该改宿主」这件事值得单独写一篇。
