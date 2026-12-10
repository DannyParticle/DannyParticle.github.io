---
title: 写一个 Strawberry 歌词插件：逐字、翻译、副屏桌面歌词
date: 2026-12-10T22:45:00+08:00
category: 折腾记
excerpt: 从内嵌歌词到网易云式逐字时间戳，再到用共享内存喂命令行，一个歌词插件的完整折腾。
cover: /blog-covers/strawberry-03-lyrics.png
---

> 这是「Strawberry 折腾」系列的第三篇。[第一篇](/blog/strawberry-community-build/)讲编译社区版，[第二篇](/blog/strawberry-plugin-sdk/)讲插件系统与 SDK，这一篇讲用那套接口写出来的歌词插件。

## 一、需求

最开始的要求很朴素：

- 读歌曲**自带的歌词**，不联网搜
- 逐行对齐，最好能逐字
- 有翻译就显示翻译，并且能一键开关
- 可以单独开一个桌面歌词窗口，也可以嵌进播放器
- 最好还能在命令行里看
- **不要在主屏弹** —— 要复习六级

最后一条后来成了很多设计取舍的起点：桌面歌词默认只去副屏，内嵌面板默认关闭，主屏只留播放器。

## 二、歌词从哪来

Strawberry 本身有「歌词与详情」面板，但它的在线歌词源和本地内嵌歌词是两套东西。这个插件只做本地：

**内嵌歌词**

| 容器 | 标签 |
|---|---|
| MP3 / ID3v2 | `USLT`（非同步）、`SYLT`（同步） |
| FLAC / Ogg / Opus | Vorbis Comment `LYRICS`、`UNSYNCEDLYRICS` |
| MP4 / M4A | `©lyr` |
| APE / WavPack | `LYRICS` |
| ASF / WMA | `WM/Lyrics` |
| 其他 | TagLib 通用属性表 |

**同名文件**

默认优先读歌曲旁边的 `.lrc`，可以用 `QSettings` 的 `lyrics/prefer_sidecar=false` 改回内嵌优先。翻译文件支持这些后缀：

```text
歌曲名.lrc
歌曲名.trans.lrc
歌曲名.translation.lrc
歌曲名.zh.lrc
歌曲名.zh-CN.lrc
歌曲名.cn.lrc
歌曲名.en.lrc
```

**歌词格式**

- 标准 LRC：`[mm:ss.xx]`
- 增强 LRC / A2：`[mm:ss.xx]<mm:ss.xx>逐字`
- 行内逐字时间戳：`[00:00.205]唯[00:00.437]一[00:00.542] - [00:00.647]G.E.M.`
- 双语 LRC：同一时间戳重复两行/多行，第一行原文，后续行作为翻译
- `[offset:±毫秒]`
- 纯文本歌词（无时间轴）：静态显示，可滚动

双语的处理比较麻烦：日文歌经常是「日文原文 + 罗马音 + 中文翻译」三行同一时间戳。插件的策略是**优先选含中文最多的那一行**，罗马音等额外行省略。这样大多数场景下显示的是中文翻译，而不是罗马音。

## 三、逐字时间戳：一个必须修的显示 bug

第一版只解析行首的 `[mm:ss]`，遇到网易云/酷狗导出的行内逐字歌词，就把标签原样漏进了正文：

```text
[00:59.740]总[00:59.932]是……
```

修法是：行首和行内的 `[mm:ss.xxx]` 都按逐字时间戳解析，把一行拆成「字 + 起始时间」的 token；渲染时每个字单独计算进度。

这样才有真正的卡拉 OK 扫色：**已唱的字亮，未唱的字暗，逐字推进**，而不是整行突然变色。第一版的亮暗对比度也太低，看起来像整行高亮，后来一起调了。

还有一个细节：空格段要保留。早期按 token 拼接时把空格吞了，`Written by` 会变成 `Writtenby`。测试曲里 `Centuries` 正好有这句，一眼就能看出来。

用播放列表里的《唯一》《Heat Waves》《only my railgun》《Centuries》《The Cure》逐首对过，行内逐字、双语、日文、英文几种情况都覆盖到了。

## 四、三种显示方式

**桌面歌词窗口（默认）**

- 无边框、半透明、置顶、可拖动、可缩放
- 自动放到**副屏**；没有副屏时默认不显示，可以在菜单里手动打开
- 当前行逐字扫色；翻译显示在原文下方
- 右上角「译」按钮：显示/隐藏翻译
- 「钉」：置顶开关
- 「A- / A+」：字号
- 「锁」：鼠标穿透，防止误点；解锁用菜单「歌词 → 锁定歌词窗口」
- 关闭窗口后本次会话不再自动弹出，想看得重新从菜单打开

![桌面歌词：逐字扫色、翻译，以及右上角的译 / A- / A+ / 钉 / 锁](/blog-images/strawberry-lyrics-demo.jpg)

**窗口内嵌面板（默认关闭）**

菜单「歌词 → 显示歌词面板」（`Ctrl+Alt+L`）打开，停靠在主窗口右侧，可以拖到其他停靠区域。顶部工具条有翻译、字号、偏移（每次 0.2 秒）、重载、弹窗。

默认关闭是有意的：大多数人只想听歌，不想让播放器右边永远挂一块歌词。想合并进播放器时再手动打开。

**命令行（试验性）**

```text
strawberry-lyrics-cli.exe "D:\Music\某首歌.flac" --all
strawberry-lyrics-cli.exe "D:\Music\某首歌.flac" --time 62.5
strawberry-lyrics-cli.exe --live
```

`--all` 打印全文，`--time` 看指定时刻，`--live` 跟随播放位置刷新。标题和艺术家从歌曲标签读取，不再显示「未知歌曲 — 未知艺术家」。

命令行这一块最后被明确标成**试验性**：输出布局、ANSI 刷新和参数都可能调整，README、`--help`、`--version`、插件菜单里都加了标注。

## 五、交互

- 单击歌词行：跳转到该行（调用 `host->SeekToMs()`）
- 鼠标滚轮：临时浏览歌词，约 4.5 秒后自动回到当前行
- 双击歌词：显示/隐藏翻译
- 右键：歌词菜单（翻译、逐字、字号、偏移、重载、复制、回到当前行、锁定、副屏设置）
- 快捷键：`Ctrl+Alt+D` 桌面窗口，`Ctrl+Alt+L` 内嵌面板，`Ctrl+Alt+T` 翻译

这些交互参考了 ESLyric、Lyricify、MusicBee、AIMP、Salt Player 等播放器/歌词组件的习惯，但代码是原创实现，没有复制它们的源码。致谢写在仓库的 `CREDITS.md` 里。

## 六、实时状态：从 JSON 到共享内存

命令行 `--live` 需要知道「当前播放到哪、翻译开关是开还是关」。插件和 CLI 是两个进程，得有一个通道。

**第一版：写 JSON 文件。**

状态写到 `%APPDATA%\Strawberry\Strawberry\lyrics-live.json`，CLI 轮询读取。测试时发现播放器实例没有那个目录的写权限，于是我去改了宿主 `DataDirectory()` 的返回值，重新编译并替换了 `strawberry.exe`。

然后被问：

> 不是说不要动主程序的吗……

这是这个项目里最值得记的一次返工。插件的第一原则是「不重编主程序」，结果为了一个状态文件路径去改宿主，完全违背了这个原则。

回滚之后，插件改成自己计算路径：

```text
%LOCALAPPDATA%\Strawberry\Strawberry\lyrics-live.json
```

和数据库、CLI 默认路径保持一致，不依赖 `host->DataDirectory()`。主程序保持原样。

**第二版：还是可能没写权限。**

有些实例运行在受限环境里，连 `%LOCALAPPDATA%` 都写不了。于是加了第三层：`QSharedMemory`。

优先级从高到低：

1. **`QSharedMemory`**，键 `strawberry-lyrics-live-v1`
   - 插件每 300ms 把当前曲目、位置、翻译开关写进共享内存
   - CLI 直接 attach 读取
   - 不需要文件写权限，也不需要注册表写权限
2. `%LOCALAPPDATA%\Strawberry\Strawberry\lyrics-live.json`
3. Strawberry `QSettings` 的 `lyrics/live_state`

实测 CLI 连续输出正常：

```text
01:10.70  爱的痛了
```

`--live --once` 也至少会输出当前行、前奏或「没有歌词」，而不是空白或一直等待。

这件事的教训不是「共享内存比文件好」，而是：**插件遇到宿主能力不足时，先想插件侧能不能自己解决，不要第一反应去改宿主。** 路径可以自己算，IPC 可以自己建，主程序不该为某个插件的实现细节让路。

## 七、命令行也踩了几个小坑

- **标题/艺术家**：一开始显示「未知歌曲 — 未知艺术家」，后来改成从歌曲标签读元数据。
- **刷屏**：等待状态时每 500ms 打一行，窗口里全是「等待…」。改成只清屏打一行，状态出现后再正常刷新。
- **ANSI 转义**：`cmd.exe` 没开 VT，颜色和清屏码被显示成 `~m`、`|Om`。CLI 启动时主动开启 `ENABLE_VIRTUAL_TERMINAL_PROCESSING`；开不了就自动禁用颜色。
- **编码**：Windows PowerShell 5.1 在管道/重定向时仍可能按 GBK 解码。CLI 自己输出 UTF-8，README 里补了 `[Console]::OutputEncoding` 的提示。
- **试验性标签**：`--all` 信息行、`--time` / `--live` 标题、`--help`、`--version`、插件菜单、README / RELEASE_NOTES / CHANGELOG 全部标注。

## 八、打包与发布

插件是独立仓库，不跟社区版混在一起：

**<https://github.com/DannyParticle/strawberry-lyrics-plugin>**

仓库里有：

- `src/`：插件 DLL 与歌词解析源码
- `src/cli/`：命令行查看器
- `host-patch/`：宿主侧的 `StrawberryPluginHost` 补丁（给需要自己编译官方版的人）
- `demo/demo.lrc`：示例歌词
- `scripts/`：隐私扫描、发布打包、GitHub 发布脚本
- `.github/workflows/build.yml`：MSYS2 UCRT64 自动构建 DLL + CLI

发布包 `strawberry-lyrics-plugin-1.0.0.zip` 约 318 KB，含 DLL、CLI、源码、宿主补丁和示例，**不含播放器 exe、不含示例音频**。SHA256 是 `C4C17767128C81321100DB7C51CCB7B4F9B17ABA903A9CB3216D8F0B5E94B733`。

安装很简单：

1. 关闭 Strawberry
2. 把 `dist\strawberry-lyrics.dll` 复制到 `<Strawberry 安装目录>\plugins\`
3. 把 `dist\strawberry-lyrics-cli.exe` 复制到安装目录
4. 启动 Strawberry，菜单栏出现「歌词」

**前置条件**：`strawberry.exe` 必须包含 `StrawberryPluginHost` 接口。社区构建版已经包含；官方版需要按 `host-patch/` 重新编译。

隐私扫描对仓库和解压后的 release 包都是 `0 error(s), 0 warning(s)`。仓库不跟踪 `dist/`、`build/`、`*.exe`、`*.dll`、`*.zip` 和示例音频。

CI 也跑通了：

```text
setup-msys2 → Configure → Build → Upload plugin
completed / success
```

这里同样踩了 token 的 `workflow` scope 坑：第一次推 `.github/workflows/build.yml` 被拒，只能先把模板放到 `scripts/`；换了带 `workflow` 权限的 token 之后才补上。

## 九、已知限制

- 只支持**本地文件**；Tidal / Spotify / Subsonic 等在线流媒体的歌词暂时不显示。
- 多行翻译只显示含中文最多的一行，罗马音等额外行会省略。
- `SYLT` 时间戳按毫秒解析；极少数使用 MPEG 帧计数的文件可能不准。
- 没有内嵌歌词也没有 `.lrc` 时显示提示，**不联网搜索**。
- 桌面歌词默认只自动出现在副屏；单屏用户请手动从菜单打开。
- 窗口透明度目前通过设置文件调整，UI 没有滑块。
- 命令行查看器是**试验性**功能，输出布局和参数可能随版本调整。

## 十、致谢

歌词格式和交互参考了这些项目，代码为原创实现：

- [ESLyric](https://github.com/ESLyric/release)（foobar2000 歌词组件）
- [Lyricify](https://github.com/WXRIW/Lyricify-App)
- [lrcget](https://github.com/tranxuanthang/lrcget)
- [YesPlayMusic](https://github.com/qier222/YesPlayMusic)
- [MusicBee](https://getmusicbee.com/)
- [AIMP](https://www.aimp.ru/)
- [Salt Player](https://github.com/Moriafly/SaltPlayerSource)

完整列表和说明在仓库的 `CREDITS.md`。插件本身是 GPL-3.0-or-later，和 Strawberry 主程序一致。

## 十一、最后

歌词插件看起来只是「读个 LRC 显示出来」，真正做起来，一半时间在解析格式，另一半在边界：

- 不要为了自己的方便去改宿主
- 不要让主屏弹窗
- 不要把试验性功能说成稳定功能
- 不要让插件依赖某个特定版本的内部实现

功能能跑只是起点，**能装、能卸、能升级、不打扰人**，才算做完。
