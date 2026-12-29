# md3Music → iOS 自签版改造清单

> 基于 `zzyoxml/md3Music` 分支 `rust-local-force` 的实际源码核查（2026-12-07）。
> 目标：不上架 App Store，自己侧载使用。以下按执行顺序排列。

## 0. 先修正三个判断（源码核查结果）

1. **Rust 层不用重写**。它已经暴露纯 C FFI：`start_server / stop_server / is_server_running / get_server_port / spectrum_*`
   （`kugou_api_server/rust/src/lib.rs` L34-144），JNI 符号全部用 `#[cfg(target_os = "android")]` 门控（L153+）。
   `Cargo.toml` 的 `crate-type = ["cdylib", "rlib"]` 只需加 `staticlib` 就能编成 iOS 库。
2. **Dart 侧早就优先走 FFI**。`lib/services/kugou_server.dart` L185-212 先试 `dart:ffi`，
   `MethodChannel('com.md3music.md3music/kugou_api')` 只是 Android 兜底；L400-401 明确写了非 Android 不回退。
3. **just_audio fork 不用换**。`third_party/just_audio/pubspec.yaml` 声明了 iOS，
   且 `darwin/` 下 29 个原生源码文件齐全（Swift/ObjC + podspec）。只是 Android 侧的 USB 独占注入在 iOS 不生效。
   另外 `lib/data/db/listen_stats_db.dart` 注释已写明「Android/iOS 移动端 sqflite 走平台实现，不做改动」。

结论：这活是**编译 + 链接 + 功能门控**，不是业务重写。工作量比预估小一档。

---

## 阶段 A：让工程能在 iOS 上编译（硬门槛）

### A1. 补 iOS 工程脚手架
- 命令：`flutter create --platforms=ios .`（仓库当前确实没有 `ios/` 和 `macos/` 目录）
- 生成后改 Bundle ID 为自己的（如 `com.yourname.md3music`），Signing 先留 Automatic
- iOS 部署目标：至少 iOS 13（just_audio 的 podspec 要求），有插件要求更高再看 pod install 报错

### A2. Rust 交叉编译为 iOS 静态库 + XCFramework
- `kugou_api_server/rust/Cargo.toml` L8：`crate-type = ["cdylib", "rlib", "staticlib"]`
- 安装 target：`rustup target add aarch64-apple-ios aarch64-apple-ios-sim`
- 编译：
  ```bash
  cargo build --release --target aarch64-apple-ios
  cargo build --release --target aarch64-apple-ios-sim
  ```
- 合成（在 Mac 上）：
  ```bash
  xcodebuild -create-xcframework \
    -library target/aarch64-apple-ios/release/libkugou_server.a \
    -library target/aarch64-apple-ios-sim/release/libkugou_server.a \
    -output ios/Frameworks/KugouServer.xcframework
  ```
- 在 Xcode Runner target 的 `Frameworks, Libraries, and Embedded Content` 里引入，静态库选 **Do Not Embed**
- 保留现有 `panic = "abort"`、`lto = true`、`strip = "debuginfo"` 配置，不要动
- 注意：此步必须在 macOS + Xcode 命令行工具下完成（GitHub Actions 的 `macos-latest` 即可）

### A3. Dart FFI 加载层适配
- 文件：`lib/services/kugou_server.dart`
  - `_libraryName()` L215-220：加 iOS 分支；静态库方案建议改用 `DynamicLibrary.process()` 而不是 `open()`（不用改文件名）
  - `_startViaFfi()` L227-240：Android 的 `Isolate.run` 分支是给 JNI/dlopen 用的；iOS 可直接走 L242 起的同步分支，
    但要实测 `start_server` 是否阻塞 UI（它只是 bind 端口 + 起 listener 线程，通常亚秒级）
  - `_stopNativeServer()` L380-407：同上；iOS 无 MethodChannel 兜底，FFI 必须成功
  - `getApplicationSupportDirectory()` 在 iOS 可用，不用改
- `lib/main.dart` L234 的 `KugouApiServer.start()` 是 `!kIsWeb` 无条件启动，**A2/A3 没做完前 iOS 必崩**，这是第一优先级

### A4. 平台门控补齐（集中式，改动小）
- 文件：`lib/core/platform_capabilities.dart`（只有 134 行，所有开关都在这）
- 新增 `isIOSPlatform` getter，然后：
  - `supportsInAppWebView` L124：改成 `isAndroidPlatform || isIOSPlatform`（注释已写明 iOS 有 WKWebView 实现）
  - 以下 getter **保持 false**（默认就是），确保 UI 不出现死开关：
    `supportsUsbExclusive` / `supportsFloatingSongRecognition` / `supportsPredictiveGesture` / `supportsHaptics` /
    `supportsDesktopShortcut` / `supportsAudioOffload` / `supportsLoudnessNormalization` / `supportsCarWith` /
    `supportsMusicSpectrum` / `supportsSystemAudioEffects` / `supportsViperMaster`
  - `supportsSongRecognition` L70 目前是 `isAndroidPlatform || isWindowsDesktop`；`record` 插件 iOS 可用，
    想开就改成 `|| isIOSPlatform`，但要补麦克风权限（见 A5）
- `lib/modules/settings/settings_page.dart` 有 5 处直接写 `Platform.isAndroid`，改用门控 getter
- `lib/main.dart` L212（USB init）、L256（QuickActions）已有 Android 守卫，不用动

### A5. 权限与 Info.plist
- `lib/main.dart` L555-560 `requestPermissions()` 当前 `if (!Platform.isAndroid) return`，iOS 要新写分支：
  - 麦克风（听歌识曲）：`NSMicrophoneUsageDescription`
  - 照片库（背景图 / 歌单截图导入）：`NSPhotoLibraryUsageDescription`
  - 通知（just_audio_background 锁屏控制）
  - 本地网络（iOS 14+ 的 DLNA 投屏 / 本地 HTTP server，系统弹窗）
- `ios/Runner/Info.plist`：加上述 usage description + `UIBackgroundModes = audio`（后台播放必需）

### A6. 依赖整理
- `shared_preferences_android: 2.4.28`（pubspec 里为兼容旧 Android 数据钉的版本）iOS 上可删，留着也不会被编译
- `file_selector` 注释写明 Windows 专用，确认调用点有平台守卫
- `quick_actions` 其实 iOS 也支持（主屏快捷操作），想留可以留，但 A4 的 `supportsDesktopShortcut` 默认 false 会隐藏 UI
- `just_audio` fork **不要换回 pub 官方版**：darwin 源码完整，换了反而丢 Android 构建

---

## 阶段 B：建议直接砍掉的 iOS 功能

Dart 侧通过 A4 的门控隐藏即可，原生代码不引入 iOS target，不用逐个删文件：

| 能力 | 对应 Dart 文件 | 原因 |
|---|---|---|
| USB 独占输出 | `usb_audio_service.dart`、`widgets/usb_exclusive_section.dart` | `usbdevfs` 是 Linux 内核接口 |
| Direct PCM / audio offload | `direct_pcm_service.dart`、`audio_offload_service.dart` | 依赖 Media3 / AudioTrack |
| 系统 EQ / 蝰蛇 / 响度 | `equalizer_service.dart`、`viper_master_service.dart`、`volume_normalization_service.dart` | 挂在 Android audio session 上 |
| 频谱 | `spectrum_service.dart`（MethodChannel 在 L90） | iOS 没有 PCM 截获源；Rust 的 `spectrum_*` C FFI 可用但无数据源 |
| 悬浮/状态栏/锁屏歌词 | `desktop_lyric_service.dart`、`lyricon_provider_service.dart`、`lyrico_editor.dart` | Flyme 私有 flag + Android 悬浮窗权限 |
| 桌面小组件 / 图标 | `home_widget_service.dart`、`app_icon_service.dart` | Android launcher 专用 |
| 车机互联 | `car_with_service.dart` | 小米/MIUI 私有接口 |
| 媒体库扫描 / 文件夹选择 / 图片保存 | `media_store_service.dart`、`folder_picker_service.dart`、`image_gallery_saver.dart` | iOS 沙盒模型不同，需另做 PHPhotoLibrary 方案 |
| APK 更新检查 | `modules/update/update_check_service.dart` | 自签无更新渠道 |

保留且 iOS 原生可用：在线搜歌/播放/歌词/MV、just_audio 播放与后台音频、DLNA（AirPlay 另做）、
WebView 曲谱页、sqflite 听歌统计、MCP HTTP 服务（纯 Dart）、本地 Rust API 服务（A2 完成后）。

---

## 阶段 C：出包与自签（Windows 本机也能走通）

### C1. GitHub Actions 编译 unsigned IPA
- 新建 `.github/workflows/build-ios-unsigned.yml`：
  ```yaml
  name: iOS unsigned IPA
  on: [workflow_dispatch]
  jobs:
    build:
      runs-on: macos-latest
      steps:
        - uses: actions/checkout@v4
        - uses: subosito/flutter-action@v2
          with:
            channel: stable
        - run: flutter pub get
        - run: cd ios && pod install --repo-update
        - run: flutter build ios --release --no-codesign
        - name: Pack IPA
          run: |
            mkdir -p Payload
            cp -R build/ios/iphoneos/Runner.app Payload/
            zip -qr md3music-unsigned.ipa Payload
        - uses: actions/upload-artifact@v4
          with:
            name: md3music-unsigned-ipa
            path: md3music-unsigned.ipa
  ```
- Flutter 版本与仓库一致（`environment.sdk: ^3.12.0`，已验证环境 Flutter 3.50.1），需要时用 `flutter-version` 钉住
- 也可改用 Codemagic / Bitrise 的 macOS 构建额度

### C2. Windows 本机签名安装
1. 下载 IPA，装 Sideloadly（Windows 版）或 AltStore + AltServer
2. 数据线连 iPhone，点「信任此电脑」；把 IPA 拖进去，填自己的 Apple ID 签名安装
3. iPhone 上：设置 → 通用 → VPN 与设备管理 → 信任证书；iOS 16+ 还需
   设置 → 隐私与安全性 → 开发者模式 → 开启并重启

### C3. 有效期现实
| 方式 | 有效期 | 限制 |
|---|---|---|
| 免费 Apple ID + Sideloadly | 7 天 | 手动重签；同时最多 3 个侧载 App |
| 免费 Apple ID + AltStore | 7 天 | AltServer 同 Wi-Fi 常驻可自动续签 |
| 付费开发者账号 $99/年 | 证书 1 年 / TestFlight 构建 90 天 | 每年最多 100 台设备；TestFlight 外部测试有一次 Beta 审核 |

---

## 阶段 D：验收清单

- [ ] `flutter build ios --release --no-codesign` 在 macOS Runner 上通过
- [ ] 装到手机后启动日志出现 `Kugou API server ready on http://127.0.0.1:<port>`
- [ ] 搜索 → 播放 → 逐字歌词 → MV 走通
- [ ] 切后台再回前台、锁屏播控正常（验证 `UIBackgroundModes: audio`）
- [ ] 曲谱 H5 页面在 WebView 里打开（验证 `supportsInAppWebView` 改动）
- [ ] 设置页逐页点一遍，没有点了没反应的死开关
- [ ] 听歌识曲（若开启）麦克风权限弹窗正常
- [ ] 7 天后续签流程跑通

---

## 风险与边界

- 自签只解决分发，不解决版权。项目 README 明确「仅供学习、勿商用」，别发给别人。
- 侧载第三方客户端要登录酷狗账号，建议用小号，不要积累重要凭据。
- **公开仓库是按白名单从私有开发仓导出的**（README 原文），上游同步可能覆盖 fork 改动；建议固定到某个 commit 后再改。
- 免费签名下个别 entitlement 要实测（后台音频通常可用；推送、iCloud、Associated Domains 等需付费账号）。
- 本项目只做个人侧载，不涉及 App Store 审核；如将来改主意要上架，阶段 B 砍掉的功能与 API 授权问题都要重新处理。

---

## 附录：2026-12-29 上游合并更新（已出包）

上游 `zzyoxml/md3Music@rust-local-force` 推进到 `2a4cdeede4`（相对原基底 `5410c89` 共 400 个提交、300+ 文件），
`fork(FukuaL/md3Music)` 的 `rust-local-force` 已与上游同步。本次没有做 git merge（历史包袱太重），
而是**以上游最新快照为基底重新套用 iOS 补丁**，并把 `ios-port` 分支同步到 `FukuaL/md3Music` 与构建仓 `FukuaL/md3music-ios-build`。

补丁脚本留在工作区 `.ios-patch-stage/apply_ios_patch.py`，一键幂等套用；CI 仍走 `.github/workflows/ios-unsigned.yml`（`macos-latest` + 直接 `xcodebuild` + 关闭签名 + `exported_symbols_list`）。

### 本次发现的遗留问题（上游公开导出与 pub 依赖不匹配）

1. **`material_ui: 1.12.0` 与 `m3e_core 1.1.4` 撞名**：1.8.0 起 material_ui 导出 `RoundedPolygon`，
   与 m3e_core 内置同名符号冲突，连 pub 包自己的 `m3e_loading_indicator.dart` 都编译不过。
   解决：`dependency_overrides` 降为 `material_ui: 1.7.0`（`hide` 不存在的名字在 Dart 中合法）。
2. **`M3EPopupMenuButton` / `M3EPopupMenuItem` 在 pub 版 m3e_core 1.1.4 中不存在**：
   涉及 `brush_vertical_page.dart`、`remote_storage_page.dart`、`lyrics_preview_page.dart`。
   解决：换回 Flutter 标准 `PopupMenuButton` / `PopupMenuItem`，删 `triggerStyle` 参数。
3. **Rust FFI 符号表未变**：`start_server`/`stop_server`/`is_server_running`/`get_server_port`/`spectrum_*` 九个符号与原 `exported_symbols.txt` 一致，无需更新。
4. **`just_audio` 的 `darwin/` 29 个 iOS 原生源码仍在**，依赖清单相对旧版只新增 `flutter_localizations`，无新 iOS 阻塞插件。

产物：`MD3Music-iOS-unsigned-v2.ipa`（CI RUN `52474782088`，13 步全绿）。
