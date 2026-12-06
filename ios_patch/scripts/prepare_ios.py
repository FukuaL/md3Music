#!/usr/bin/env python3
"""在 macOS runner 上、flutter create --platforms=ios 之后运行。

负责：
1. 让 kugou_server.dart 在 iOS 上用 DynamicLibrary.process() 查静态库符号；
2. 给 platform_capabilities.dart 增加 isIOSPlatform 并开放 WebView；
3. 给 Info.plist 增加权限与后台音频；
4. 给 Podfile 注入 KugouServer 本地 pod（vendored 静态库 + force_load）；
5. 把编译好的 libkugou_server.a 复制到 podspec 目录。
"""
import re
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
IOS = ROOT / "ios"


def fail(msg):
    print("[prepare_ios] ERROR: " + msg, file=sys.stderr)
    sys.exit(1)


def patch_text(path, old, new, label, count=1, already=None):
    """幂等 patch：already 标记已存在则跳过。"""
    if not path.exists():
        fail(f"{label}: file not found: {path}")
    text = path.read_text(encoding="utf-8")
    if already and already in text:
        print(f"[prepare_ios] skipped {label} (already patched)")
        return
    if old not in text:
        fail(f"{label}: pattern not found")
    text = text.replace(old, new, count)
    path.write_text(text, encoding="utf-8")
    print(f"[prepare_ios] patched {label}")


# ---------- 1. Dart FFI 加载方式 ----------
old_load = (
    "  static DynamicLibrary _loadLib() {\n"
    "    _lib ??= DynamicLibrary.open(_libraryName());\n"
    "    return _lib!;\n"
    "  }"
)
new_load = (
    "  static DynamicLibrary _loadLib() {\n"
    "    if (Platform.isIOS) {\n"
    "      // iOS: Rust 静态库已链入主可执行文件，符号在进程全局符号表中。\n"
    "      return DynamicLibrary.process();\n"
    "    }\n"
    "    _lib ??= DynamicLibrary.open(_libraryName());\n"
    "    return _lib!;\n"
    "  }"
)
patch_text(
    ROOT / "lib/services/kugou_server.dart",
    old_load,
    new_load,
    "kugou_server.dart:_loadLib",
    already="DynamicLibrary.process()",
)

# ---------- 2. 平台门控 ----------
p = ROOT / "lib/core/platform_capabilities.dart"
if not p.exists():
    fail("platform_capabilities.dart not found")
s = p.read_text(encoding="utf-8")
if "bool get isIOSPlatform" not in s:
    marker = "bool get isDesktopPlatform {"
    ios_getter = (
        "/// iOS（自签版）。\n"
        "bool get isIOSPlatform {\n"
        "  if (kIsWeb) return false;\n"
        "  if (Platform.isIOS) return true;\n"
        "  return defaultTargetPlatform == TargetPlatform.iOS;\n"
        "}\n\n"
    )
    if marker not in s:
        fail("platform_capabilities.dart: isDesktopPlatform marker not found")
    s = s.replace(marker, ios_getter + marker, 1)
old_web = "bool get supportsInAppWebView => isAndroidPlatform && !kTvBuild;"
new_web = "bool get supportsInAppWebView => (isAndroidPlatform && !kTvBuild) || isIOSPlatform;"
if old_web in s:
    s = s.replace(old_web, new_web, 1)
    p.write_text(s, encoding="utf-8")
    print("[prepare_ios] patched platform_capabilities.dart:supportsInAppWebView")
elif new_web in s:
    print("[prepare_ios] skipped platform_capabilities.dart:supportsInAppWebView (already patched)")
else:
    fail("platform_capabilities.dart: supportsInAppWebView pattern not found")
print("[prepare_ios] platform_capabilities.dart ready")

# ---------- 3. Info.plist ----------
p = IOS / "Runner" / "Info.plist"
if not p.exists():
    fail(f"Info.plist not found: {p}")
s = p.read_text(encoding="utf-8")
if "NSMicrophoneUsageDescription" not in s:
    additions = (
        "\t<key>NSMicrophoneUsageDescription</key>\n"
        "\t<string>听歌识曲需要使用麦克风</string>\n"
        "\t<key>NSPhotoLibraryUsageDescription</key>\n"
        "\t<string>更换背景图需要访问相册</string>\n"
        "\t<key>NSLocalNetworkUsageDescription</key>\n"
        "\t<string>用于局域网 DLNA 投屏</string>\n"
        "\t<key>UIBackgroundModes</key>\n"
        "\t<array>\n"
        "\t\t<string>audio</string>\n"
        "\t</array>\n"
    )
    if "</dict>" not in s:
        fail("Info.plist: </dict> not found")
    s = s.replace("</dict>", additions + "</dict>", 1)
    p.write_text(s, encoding="utf-8")
print("[prepare_ios] patched Info.plist")

# ---------- 4. Podfile ----------
p = IOS / "Podfile"
if not p.exists():
    fail(f"Podfile not found: {p}")
s = p.read_text(encoding="utf-8")
# 静态库直接链接，避免 use_frameworks! 把 vendored .a 包成动态 framework
s = re.sub(r"^\s*use_frameworks!.*\n", "", s, flags=re.M)
if "pod 'KugouServer'" not in s:
    needle = "  target 'Runner' do\n"
    if needle not in s:
        fail("Podfile: target 'Runner' do not found")
    s = s.replace(
        needle,
        needle + "  pod 'KugouServer', :path => '../ios_patch/KugouServer'\n",
        1,
    )
p.write_text(s, encoding="utf-8")
print("[prepare_ios] patched Podfile")

# ---------- 5. 静态库复制到 podspec 目录 ----------
src = (
    ROOT
    / "kugou_api_server/rust/target/aarch64-apple-ios/release/libkugou_server.a"
)
dst_dir = ROOT / "ios_patch" / "KugouServer"
dst_dir.mkdir(parents=True, exist_ok=True)
if not src.exists():
    fail(f"Rust static library not found: {src}")
shutil.copy2(src, dst_dir / "libkugou_server.a")
(dst_dir / "KugouServer.h").write_text(
    "#ifndef KUGOU_SERVER_H\n#define KUGOU_SERVER_H\n#endif\n", encoding="utf-8"
)
print("[prepare_ios] copied libkugou_server.a -> ios_patch/KugouServer/")
print("[prepare_ios] DONE")
