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
    pod_line = "  pod 'KugouServer', :path => '../ios_patch/KugouServer'\n"
    # Flutter 3.50 的 Podfile 可能是 target 'Runner' do 带不同缩进/引号，
    # 用正则宽松匹配；匹配不到就插到最后一个 flutter_install_all_ios_pods 之后。
    m = re.search(r"^(\s*)target ['\"]Runner['\"] do\s*$", s, re.M)
    if m:
        indent = m.group(1) + "  "
        insert_at = m.end()
        s = s[:insert_at] + "\n" + indent + pod_line.strip() + "\n" + s[insert_at:]
        print("[prepare_ios] patched Podfile (via target 'Runner' regex)")
    else:
        m2 = re.search(r"^(\s*)flutter_install_all_ios_pods[^\n]*$", s, re.M)
        if m2:
            insert_at = m2.end()
            indent = m2.group(1)
            s = (
                s[:insert_at]
                + "\n"
                + indent
                + pod_line.strip()
                + "\n"
                + s[insert_at:]
            )
            print("[prepare_ios] patched Podfile (after flutter_install_all_ios_pods)")
        else:
            # 兜底：打印内容便于诊断，然后插到文件末尾
            print("[prepare_ios] WARN: could not find Podfile anchors; dumping Podfile:")
            print("----- Podfile START -----")
            print(s)
            print("----- Podfile END -----")
            s = s + "\n" + pod_line
            print("[prepare_ios] patched Podfile (appended to end)")
p.write_text(s, encoding="utf-8")

# ---------- 4b. 关闭 Xcode 签名（避免 Flutter 要求 Development Team） ----------
pbx = IOS / "Runner.xcodeproj" / "project.pbxproj"
if pbx.exists():
    s = pbx.read_text(encoding="utf-8")
    n = s.count("CODE_SIGNING_ALLOWED")
    if n == 0:
        # 在每个 buildSettings = { 后插入禁用签名配置
        s = s.replace(
            "buildSettings = {",
            "buildSettings = {\n\t\t\t\tCODE_SIGNING_ALLOWED = NO;\n\t\t\t\tCODE_SIGNING_REQUIRED = NO;\n\t\t\t\tCODE_SIGN_IDENTITY = \"\";",
        )
    else:
        s = re.sub(r"CODE_SIGNING_ALLOWED = [^;]+;", "CODE_SIGNING_ALLOWED = NO;", s)
    pbx.write_text(s, encoding="utf-8")
    print("[prepare_ios] patched project.pbxproj: code signing disabled")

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
