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
  s.vendored_libraries   = 'libkugou_server.a'
  s.preserve_paths       = 'libkugou_server.a'

  s.ios.deployment_target = '13.0'

  # 关键：-force_load 保证 libkugou_server.a 的所有 object 都进主程序，
  # 否则链接器会把「只被 dlsym 引用」的 start_server 等符号 dead-strip 掉。
  s.pod_target_xcconfig = {
    'OTHER_LDFLAGS' => '$(inherited) -force_load "$(PODS_ROOT)/KugouServer/libkugou_server.a"',
    'DEAD_CODE_STRIPPING' => 'NO',
    'STRIP_STYLE' => 'non-global',
  }
  s.user_target_xcconfig = {
    'OTHER_LDFLAGS' => '$(inherited) -force_load "$(PODS_ROOT)/KugouServer/libkugou_server.a"',
  }
end
