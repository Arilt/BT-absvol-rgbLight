#!/usr/bin/env python3
"""只读定位：用日志钩子抓出打印 "Abs Vol not supported" 的代码位置。

做法
----
libbluetooth_qti.so 被 strip，符号全无。但该分支会调用 __android_log_print，
因此 hook liblog 的 __android_log_print，比对 format 指针是否指向这条字符串；
命中时打印调用栈（libbluetooth_qti.so 内的返回地址即目标函数内部）。

同时用反射调用 Avrcp_ext.setVolumeNative() 触发该分支（native 会拒绝，正是我们要观察的）。

用法:
    python trap_absvol_log.py
"""

import frida

TARGET = "com.android.bluetooth"
MODULE = "libbluetooth_qti.so"
NEEDLE = "Abs Vol not supported"
MAC = "AA:BB:CC:DD:EE:FF"

JS = r"""
function w(s){ send(String(s)); }
var MOD = "%MOD%";
var NEEDLE = "%NEEDLE%";
var MAC = "%MAC%";

var strAddr = null;

function findString(){
  var m = Process.findModuleByName(MOD);
  var out = null;
  m.enumerateRanges("r--").forEach(function(r){
    if (out) return;
    try {
      var res = Memory.scanSync(r.base, r.size, NEEDLE);
      if (res.length) out = res[0].address;
    } catch(e){}
  });
  return out;
}

function attachLog(){
  var p = Module.findExportByName("liblog.so", "__android_log_print");
  if (!p) { w("找不到 __android_log_print"); return; }
  w("hook __android_log_print @" + p);
  Interceptor.attach(p, {
    onEnter: function(args){
      if (!strAddr) return;
      var fmt = null;
      try { fmt = args[2].readUtf8String(); } catch(e){ return; }
      if (fmt && fmt.indexOf("Abs Vol not supported") >= 0) {
        w("=== 命中 Abs Vol 分支 ===");
        w("  0x%x 后的调用栈:");
        var bt = Thread.backtrace(this.context, Backtracer.ACCURATE).map(function(a){
          var sym = DebugSymbol.fromAddress(a);
          return "   " + a + "  " + sym.name + " " + sym.moduleName;
        });
        bt.slice(0, 8).forEach(function(l){ w(l); });
        // 直接反汇编命中点附近
        try {
          var caller = Thread.backtrace(this.context, Backtracer.ACCURATE)[1];
          w("  反汇编 caller 附近:");
          var cur = caller.sub(48);
          for (var i = 0; i < 40; i++){
            var ins = Instruction.parse(cur);
            w("    " + cur + "  " + ins.mnemonic + " " + ins.opStr);
            cur = ins.next;
          }
        } catch(e){ w("  反汇编失败 " + e); }
      }
    }
  });
}

function forceOn(){
  Java.perform(function(){
    Java.choose("com.android.bluetooth.avrcp.Avrcp_ext", {
      onMatch: function(o){
        var arr = o.deviceFeatures.value;
        for (var i = 0; i < arr.length; i++){
          var d = arr[i];
          if (d === null) continue;
          var dev = d.mCurrentDevice.value;
          if (dev === null) continue;
          d.isAbsoluteVolumeSupportingDevice.value = true;
          d.mFeatures.value = d.mFeatures.value | 0x02;
          try { o.mAudioManager.value.avrcpSupportsAbsoluteVolume(dev.getAddress(), true); } catch(e){}
          w("已强制 absVol=true, mFeatures=" + d.mFeatures.value + " dev=" + dev.getAddress());
        }
      },
      onComplete: function(){}
    });
  });
}

function forceOff(){
  Java.perform(function(){
    Java.choose("com.android.bluetooth.avrcp.Avrcp_ext", {
      onMatch: function(o){
        var arr = o.deviceFeatures.value;
        for (var i = 0; i < arr.length; i++){
          var d = arr[i];
          if (d === null) continue;
          var dev = d.mCurrentDevice.value;
          if (dev === null) continue;
          d.isAbsoluteVolumeSupportingDevice.value = false;
          d.mFeatures.value = d.mFeatures.value & ~0x02;
          try { o.mAudioManager.value.avrcpSupportsAbsoluteVolume(dev.getAddress(), false); } catch(e){}
          w("[已复位] mFeatures=" + d.mFeatures.value);
        }
      },
      onComplete: function(){}
    });
  });
}

function trigger(){
  Java.perform(function(){
    var parts = MAC.split(":");
    var arr = [];
    for (var i = 0; i < 6; i++) {
      var b = parseInt(parts[i], 16);
      arr.push(b > 127 ? b - 256 : b);
    }
    var byteArr = Java.array("byte", arr);
    var C = Java.use("com.android.bluetooth.avrcp.Avrcp_ext");
    Java.choose("com.android.bluetooth.avrcp.Avrcp_ext", {
      onMatch: function(o){
        try {
          var r = C.setVolumeNative.overload("int", "[B").call(o, 60, byteArr);
          w("setVolumeNative(60) 返回 " + r);
        } catch(e){ w("调用失败： " + e); }
      },
      onComplete: function(){}
    });
  });
}

strAddr = findString();
w("字符串地址 " + strAddr);
attachLog();
setTimeout(forceOn, 2500);
setTimeout(trigger, 4500);
setTimeout(forceOff, 8000);
setTimeout(function(){ send("done"); }, 9500);
"""


def main() -> None:
    hexneedle = " ".join("%02x" % ord(c) for c in NEEDLE)
    js = (JS.replace("%MOD%", MODULE).replace("%NEEDLE%", hexneedle).replace("%MAC%", MAC))
    d = frida.get_device_manager().add_remote_device("127.0.0.1:27042")
    pid = [p.pid for p in d.enumerate_processes() if p.name == TARGET][0]
    s = d.attach(pid)
    sc = s.create_script(js)
    sc.on("message", lambda m, _: print(m["payload"] if m["type"] == "send" else m))
    sc.load()
    import time

    import os
    import subprocess

    def key(code):
        subprocess.run(["adb", "-s", "SERIAL01", "shell", "input", "keyevent", code],
                       check=False, env={**os.environ, "MSYS_NO_PATHCONV": "1"})

    time.sleep(0.8)
    key("85")          # 开始播放，让 AVRCP 控制通道活跃
    print("--- 已触发播放 ---", flush=True)
    time.sleep(11)
    key("85")          # 恢复暂停
    time.sleep(0.5)
    s.detach()


if __name__ == "__main__":
    main()
