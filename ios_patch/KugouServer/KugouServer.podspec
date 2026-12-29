Pod::Spec.new do |s|
  s.name         = 'KugouServer'
  s.version      = '0.1.0'
  s.summary      = 'Embedded Rust local API server for MD3Music'
  s.homepage     = 'https://github.com/zzyoxml/md3Music'
  s.license      = { :type => 'AGPL-3.0' }
  s.author       = { 'md3Music contributors' => 'local' }
  s.source       = { :path => '.' }

  # 静态库动态符号导出：Dart FFI 通过 dlsym 查符号，必须关掉 dead strip
  s.source_files         = 'KugouServer.h'
  s.public_header_files  = 'KugouServer.h'
  s.preserve_paths       = 'libkugou_server.a'
  # 不用 vendored_libraries：它会让 CocoaPods 加 -lkugou_server 到 LIBRARY_SEARCH_PATHS，
  # 但我们通过 -force_load 直接链接源文件，避免路径/命名问题。

  s.ios.deployment_target = '13.0'

  # 关键：-force_load 保证 libkugou_server.a 的所有 object 都进主程序，
  # 否则链接器会把「只被 dlsym 引用」的 start_server 等符号 dead-strip 掉。
  # 路径用 SRCROOT（= ios/）指回源目录，CocoaPods 生成的 Pods 子目录名带空格不可靠。
  FORCE_LOAD = '-force_load "$(SRCROOT)/../ios_patch/KugouServer/libkugou_server.a"'
  # dlsym 只能查「导出符号」；用 exported_symbols_list 把 Rust C 函数导出到动态符号表
  EXPORT = '-Wl,-exported_symbols_list,"$(SRCROOT)/../ios_patch/KugouServer/exported_symbols.txt"'
  s.pod_target_xcconfig = {
    'OTHER_LDFLAGS' => "$(inherited) #{FORCE_LOAD} #{EXPORT}",
    'DEAD_CODE_STRIPPING' => 'NO',
    'STRIP_STYLE' => 'non-global',
  }
  s.user_target_xcconfig = {
    'OTHER_LDFLAGS' => "$(inherited) #{FORCE_LOAD} #{EXPORT}",
  }
end
