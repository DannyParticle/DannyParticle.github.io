---
title: 给 Strawberry 加一套插件系统：从 host API 到独立 SDK
date: 2026-12-10T21:40:00+08:00
category: 折腾记
excerpt: 主程序编一次太贵，于是把新功能做成插件；顺手踩了 ABI、解耦和 CI 权限的坑。
cover: /blog-covers/strawberry-02-plugin.png
---

> 这是「Strawberry 折腾」系列的第二篇。[第一篇](/blog/strawberry-community-build/)讲怎么把 1.2.31 编到 Windows，这一篇讲插件系统，[第三篇](/blog/strawberry-lyrics-plugin/)讲用这套接口写出来的歌词插件。

## 一、为什么要有插件

Strawberry 主程序一次完整编译是 941 个目标。改一行代码、加一个功能就重编一遍，成本太高；而且我想要的很多功能（比如歌词显示）并不是每个人都需要，塞进主程序只会让所有人都跟着承担体积和维护成本。

Qt 本身就有成熟的插件机制：`QPluginLoader` + `Q_DECLARE_INTERFACE`，插件就是一个普通的 Qt DLL。目标很明确：

> 把 DLL 丢进 `plugins\` 目录，重启播放器就能加功能，**不重新编译主程序**。

## 二、第一版：`Application*` 能用，但不够

第一版接口很直接：

```cpp
class StrawberryPlugin {
 public:
  virtual ~StrawberryPlugin() = default;
  virtual QString Name() const = 0;
  virtual QString Description() const = 0;
  virtual QString Version() const = 0;
  virtual bool Initialize(Application *app) = 0;
  virtual void Shutdown() = 0;
};
```

加载器扫描 `<exe 目录>\plugins\*.dll`，用 `QPluginLoader` 加载；失败只记日志，**绝不阻塞主程序启动**；`plugins\` 目录不存在也不报错。菜单里加了「插件 → 插件管理器」，能看到插件名、版本、状态和文件路径。

这版能跑，但有两个问题：

1. **`Application*` 暴露了主程序的内部类型。** 插件一旦用了 `Application::player()`、`collection()` 这些接口，就和这一版源码绑死了；上游改个签名，插件就编不过。
2. **Windows 上的 `strawberry.exe` 不导出 C++ 符号。** 插件 DLL 没法直接链接主程序，拿不到 `Application` 的真实能力。`Application*` 在插件这边更像一个不透明指针，能传回去，但不好用。

歌词插件马上就需要：当前播放哪首歌、播放到第几毫秒、能不能 seek、能不能往菜单栏加一项、能不能在主窗口右边挂一个面板。这些都得有一个稳定的入口。

## 三、host API：把能力做成纯虚接口

解法是在宿主侧加一个**纯虚接口**，插件只看到虚函数表，不链接 exe：

```cpp
struct StrawberryTrackInfo {
  qint64 id = -1;
  QString title, artist, album, file_path;
  qint64 length_ms = 0;
  bool has_embedded_lyrics = false;
};

class StrawberryPluginHost {
 public:
  virtual ~StrawberryPluginHost() = default;
  virtual int api_version() const { return 1; }
  virtual QMainWindow *main_window() = 0;
  virtual StrawberryTrackInfo CurrentTrack() const = 0;
  virtual qint64 PositionMs() const = 0;
  virtual bool IsPlaying() const = 0;
  virtual void SeekToMs(qint64 position_ms) = 0;
  virtual QMenu *AddMenu(const QString &title) = 0;
  virtual QDockWidget *AddDockWidget(const QString &title, QWidget *content,
                                     Qt::DockWidgetArea area) = 0;
  virtual void RemoveDockWidget(QDockWidget *dock) = 0;
  virtual QString DataDirectory() const = 0;
  virtual QString ApplicationDirectory() const = 0;
};
```

`Initialize` 也跟着变成两个参数：

```cpp
virtual bool Initialize(Application *app, StrawberryPluginHost *host) = 0;
```

宿主侧的 `PluginHostImpl` 负责把播放器内部的东西翻译成这组简单接口：

- `CurrentTrack()`：从 `Player::GetCurrentItem()->EffectiveMetadata()` 取标题、艺术家、专辑、本地路径、时长
- `PositionMs()`：`engine()->position_nanosec() / 1e6`
- `IsPlaying()`：`engine()->state() == EngineBase::State::Playing`
- `SeekToMs()`：`engine()->Seek(ms * 1e6)`，毫秒精度，比 `Player::SeekTo` 的秒级精度更适合歌词跳转
- `AddMenu()` / `AddDockWidget()` / `RemoveDockWidget()`：操作主窗口
- `DataDirectory()` / `ApplicationDirectory()`：数据目录和程序目录

一共 7 个文件进了 patch：`pluginhost.h/.cpp`、`pluginmanager.h/.cpp`、`pluginmanagerdialog.h/.cpp`、`strawberryplugin.h`。别人拿 patch 重建，插件系统是完整的。

## 四、一次越界：插件不该改宿主

系统做完之后，歌词插件遇到一个问题：命令行要读实时播放状态，状态文件写在 `%APPDATA%` 下，但测试用的播放器实例没有那个目录的写权限。为了让插件拿到 `%LOCALAPPDATA%`，我顺手改了 `pluginhost.cpp` 的 `DataDirectory()`，重新编译并替换了 `strawberry.exe`。

然后被问了一句：

> 不是说不要动主程序的吗……

这句话是对的。

插件系统的意义就是「加功能不用重编主程序」。如果每做一个插件，都因为插件自己的方便去改宿主、重编 exe，那这套接口就白做了。更糟的是，别人拿 patch 重建时，会拿到一个和发布版不一致的宿主。

回滚很干脆：把 `strawberry.exe` 恢复到改动前的版本，`pluginhost.cpp` 改回原来的 `AppDataLocation`，插件侧自己计算路径：

```text
%LOCALAPPDATA%\Strawberry\Strawberry\lyrics-live.json
```

主程序保持原样，插件也不再依赖 `host->DataDirectory()` 的具体返回值。后来为了彻底避开文件写权限，实时状态又改成了 `QSharedMemory` —— 这是第三篇的内容。

这件事之后，我对 host API 的定位清楚了很多：

- **host 是基础设施，必须保留。** 它不是某个插件的私货，而是所有插件和主程序之间的桥；删掉它，主程序直接链接失败。
- **但 host 的接口是契约，不是后门。** 插件不能为了自己的方便要求宿主改行为；能在插件侧解决的，就在插件侧解决。

## 五、旧插件还能加载吗

接口从 `Initialize(Application*)` 变成 `Initialize(Application*, Host*)`，签名变了。实测旧的歌词 DLL 仍然能被加载：

```text
INFO PluginManager:100   Loaded plugin "歌词显示" "1.0.0"
```

原因是 x64 调用约定下，多出来的第二个参数放在寄存器里，旧插件忽略它不会崩。但代价是：**旧插件拿不到 host**，`AddMenu` / `AddDockWidget` 这些能力全部不可用。

所以旧插件必须用新的 `strawberryplugin.h` 重新编译一次。为了以后不再出现这种「能加载但残废」的状态，接口里加了版本号：

- IID 是 `org.strawberrymusicplayer.StrawberryPlugin/1.0`
- `api_version()` 当前返回 `1`
- 只有破坏性变更才升到 `/2.0`，届时旧插件会被判定为不兼容，而不是悄悄少一半功能

## 六、把开发材料拆成独立 SDK

主仓库只应该讲播放器本身，插件开发材料放到独立仓库：

**<https://github.com/DannyParticle/strawberry-plugin-sdk>**

核心材料只有三样：

| 路径 | 内容 |
|---|---|
| `include/strawberryplugin.h` | 接口定义，唯一需要包含的头文件 |
| `example/` | 最小示例：加菜单、加停靠面板、显示当前曲目 |
| `LICENSE` | GPL-3.0，和主程序一致 |

一个插件的最小骨架大概是这样：

```cpp
#include "strawberryplugin.h"

class MyPlugin : public QObject, public StrawberryPlugin {
  Q_OBJECT
  Q_PLUGIN_METADATA(IID "org.strawberrymusicplayer.StrawberryPlugin/1.0"
                    FILE "myplugin.json")
  Q_INTERFACES(StrawberryPlugin)
 public:
  QString Name() const override { return QStringLiteral("我的插件"); }
  QString Description() const override { return QStringLiteral("它做什么。"); }
  QString Version() const override { return QStringLiteral("1.0"); }

  bool Initialize(Application *app, StrawberryPluginHost *host) override {
    Q_UNUSED(app);
    auto *menu = host->AddMenu(QStringLiteral("我的插件"));
    menu->addAction(QStringLiteral("显示当前曲目"), [host] {
      const auto track = host->CurrentTrack();
      qInfo() << track.title << track.artist;
    });
    return true;
  }

  void Shutdown() override {}
};
```

编译只需要 CMake 和 Qt：

```bash
cmake -S . -B build -G Ninja \
      -DCMAKE_PREFIX_PATH="C:/msys64/ucrt64" \
      -DSTRAWBERRY_PLUGIN_SDK="../include"
cmake --build build
```

产物 `myplugin.dll` 丢进 `plugins\`，重启即可。

**工具链必须和主程序完全一致**：Qt 6.12.1 + MinGW-w64 GCC 16.2 UCRT64。Qt 插件加载时对 Qt 版本、编译器 ABI、CRT 都很敏感，版本对不上就是一句 `QPluginLoader` 的「找不到模块」，不会告诉你具体哪里错了。

## 七、ABI 稳定性：四条承诺

插件要能跨版本工作，光有头文件不够，还得有承诺。SDK 的 README 里写死了四条：

1. **接口只增不改。** `strawberryplugin.h` 的虚函数永不删除、永不重排、永不改签名；新能力一律追加到末尾。
2. **IID 版本化。** `.../StrawberryPlugin/1.0` 里的 `1.0` 是接口版本；只有破坏性变更才升 `/2.0`，旧插件届时被判定为不兼容，而不是崩溃。
3. **插件不链接主程序。** 只依赖抽象接口，宿主能力由 `StrawberryPluginHost` 在运行时注入。
4. **`api_version()` 自检。** 插件可以主动检查版本，选择拒绝加载。

另外明确建议：**优先用 `StrawberryPluginHost`，别用 `Application*`。** 后者暴露的是主程序内部类型，是跨上游版本最容易变的部分。

这几条听起来像套话，但每一条都对应一个具体的坑：不追加而改签名，旧插件就废了；不版本化 IID，破坏性变更时旧插件会直接崩；让插件链接 exe，Windows 上根本链接不过。

## 八、发布时的两个小坑

**1. token 没有 `workflow` scope。**

插件仓库想带一个 GitHub Actions 的 MSYS2 构建，但当时的 classic token 只勾了 `repo`，没有 `workflow`。GitHub 拒绝推送 `.github/workflows/build.yml`，报错很明确：token 权限不足。

为了不阻塞发布，先把构建模板放在 `scripts/build-workflow.yml`，仓库和 Release 正常发。后来换了一个带 `workflow` scope 的 token，才把 CI 补上：

```text
setup-msys2 → Configure → Build → Upload plugin
completed / success
```

**2. 插件不能混进主程序发布包。**

早期打包时，歌词 DLL 和 CLI 被顺带打进了社区版的 `plugins\` 目录。这会让「主程序」和「插件」的版本绑死，也不利于单独发 Release。

后来做了三件事：

- 发布包里排除 `strawberry-lyrics.dll` 和 `strawberry-lyrics-cli.exe`
- 主仓库删掉歌词插件的下载行和整节说明，只留一句「插件单独分发」，链到 SDK
- `patches/lyrics-host/` 这类重复副本从主仓库删除，真正的代码留在 `src/plugins/` 和主 patch 里

主仓库现在只讲播放器本身，插件开发去 SDK，歌词插件去自己的仓库。三个仓库各自自洽。

## 九、结果

- 社区构建：<https://github.com/DannyParticle/strawberry-community-build>
- 插件 SDK：<https://github.com/DannyParticle/strawberry-plugin-sdk>
- 歌词插件：<https://github.com/DannyParticle/strawberry-lyrics-plugin>

插件系统本身不复杂，`QPluginLoader` 的代码一天就能写完。真正花时间的是后面那些事：接口怎么划、旧插件怎么办、插件能不能改宿主、发布时怎么解耦。

一句话总结：**插件系统 20% 是加载器，80% 是边界和承诺。**

下一篇讲用这套接口写出来的歌词插件：[逐字时间戳、翻译、副屏桌面歌词](/blog/strawberry-lyrics-plugin/)，以及一个「不要为了一个路径去改主程序」的故事。
