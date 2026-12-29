#!/usr/bin/env python3
"""把 iOS 自签构建补丁套到上游 rust-local-force 源码上（幂等）。

用法: python apply_ios_patch.py <repo_root> <stage_root>
"""
import shutil
import sys
from pathlib import Path

ROOT = Path(sys.argv[1]).resolve()
STAGE = Path(sys.argv[2]).resolve()


def patch(path: Path, old: str, new: str, label: str, already: str | None = None):
    if not path.exists():
        raise SystemExit(f"[ios] MISSING {path}")
    s = path.read_text(encoding="utf-8")
    if already and already in s:
        print(f"[ios] skip (already) {label}")
        return
    if old not in s:
        raise SystemExit(f"[ios] PATTERN NOT FOUND {label} in {path}")
    path.write_text(s.replace(old, new, 1), encoding="utf-8")
    print(f"[ios] patched {label}")


# 1. Rust: 增加 iOS 静态库产物
patch(
    ROOT / "kugou_api_server/rust/Cargo.toml",
    'crate-type = ["cdylib", "rlib"]',
    'crate-type = ["cdylib", "rlib", "staticlib"]',
    "Cargo.toml:staticlib",
    already='"staticlib"',
)

# 2. Dart FFI: iOS 上 Rust 静态库已链入主程序，用 process() 查符号
patch(
    ROOT / "lib/services/kugou_server.dart",
    "  static DynamicLibrary _loadLib() {\n"
    "    _lib ??= DynamicLibrary.open(_libraryName());\n"
    "    return _lib!;\n"
    "  }",
    "  static DynamicLibrary _loadLib() {\n"
    "    if (Platform.isIOS) {\n"
    "      // iOS: Rust 静态库已链入主可执行文件，符号在进程全局符号表中。\n"
    "      return DynamicLibrary.process();\n"
    "    }\n"
    "    _lib ??= DynamicLibrary.open(_libraryName());\n"
    "    return _lib!;\n"
    "  }",
    "kugou_server.dart:_loadLib",
    already="DynamicLibrary.process()",
)

# 3. 平台门控: isIOSPlatform + WebView
p = ROOT / "lib/core/platform_capabilities.dart"
if not p.exists():
    raise SystemExit(f"[ios] MISSING {p}")
s = p.read_text(encoding="utf-8")
if "bool get isIOSPlatform" not in s:
    marker = "bool get isDesktopPlatform {"
    if marker not in s:
        raise SystemExit("[ios] platform_capabilities.dart: marker not found")
    ios_getter = (
        "/// iOS（自签版）。\n"
        "bool get isIOSPlatform {\n"
        "  if (kIsWeb) return false;\n"
        "  if (Platform.isIOS) return true;\n"
        "  return defaultTargetPlatform == TargetPlatform.iOS;\n"
        "}\n\n"
    )
    s = s.replace(marker, ios_getter + marker, 1)
    print("[ios] patched platform_capabilities.dart:isIOSPlatform")
old_web = "bool get supportsInAppWebView => isAndroidPlatform && !kTvBuild;"
new_web = "bool get supportsInAppWebView => (isAndroidPlatform && !kTvBuild) || isIOSPlatform;"
if old_web in s:
    s = s.replace(old_web, new_web, 1)
    p.write_text(s, encoding="utf-8")
    print("[ios] patched platform_capabilities.dart:supportsInAppWebView")
elif new_web in s:
    p.write_text(s, encoding="utf-8")
    print("[ios] skip (already) supportsInAppWebView")
else:
    raise SystemExit("[ios] supportsInAppWebView pattern not found")

# 3b. 上游 pubspec 锁 material_ui 1.12.0 与 pub 版 m3e_core 1.1.4 撞 RoundedPolygon；
#     1.8.0 起 material_ui 才导出该符号，降到 1.7.0 根治（hide 不存在的名字在 Dart 中合法）。
patch(
    ROOT / "pubspec.yaml",
    "  material_ui: 1.12.0",
    "  material_ui: 1.7.0",
    "pubspec.yaml:material_ui_downgrade",
    already="  material_ui: 1.7.0",
)

# 3c. pub 版 m3e_core 1.1.4 无 M3EPopupMenuButton/M3EPopupMenuItem，改用 Flutter 标准组件。
for rel in [
    "lib/modules/brush/brush_vertical_page.dart",
    "lib/modules/library/remote_storage_page.dart",
    "lib/widgets/apple_lyrics/preview/lyrics_preview_page.dart",
]:
    p = ROOT / rel
    s = p.read_text(encoding="utf-8")
    if "M3EPopupMenuButton<" in s:
        s = (
            s.replace("M3EPopupMenuButton<", "PopupMenuButton<")
            .replace("triggerStyle: M3EButtonStyle.text,\n", "")
            .replace("M3EPopupMenuItem(", "PopupMenuItem(")
        )
        p.write_text(s, encoding="utf-8")
        print(f"[ios] patched {rel}: M3EPopupMenu -> Flutter PopupMenu")
    else:
        print(f"[ios] skip (already) {rel}: PopupMenu")

# 4. 复制补丁文件
files = [
    (STAGE / "ios_patch/KugouServer/KugouServer.podspec", ROOT / "ios_patch/KugouServer/KugouServer.podspec"),
    (STAGE / "ios_patch/KugouServer/exported_symbols.txt", ROOT / "ios_patch/KugouServer/exported_symbols.txt"),
    (STAGE / "ios_patch/scripts/prepare_ios.py", ROOT / "ios_patch/scripts/prepare_ios.py"),
    (STAGE / "ios-unsigned.yml", ROOT / ".github/workflows/ios-unsigned.yml"),
    (STAGE / ".gitattributes", ROOT / ".gitattributes"),
]
for src, dst in files:
    if not src.exists():
        raise SystemExit(f"[ios] STAGE MISSING {src}")
    dst.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(src, dst)
    # 保证 LF
    dst.write_bytes(dst.read_bytes().replace(b"\r\n", b"\n"))
    print(f"[ios] copied {dst.relative_to(ROOT)}")

print("[ios] ALL PATCHES APPLIED")
