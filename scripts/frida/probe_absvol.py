# -*- coding: utf-8 -*-
"""只读探针：枚举 Avrcp_ext 中绝对音量/音量相关方法，并读取关键字段当前值。

不修改任何字段、不调用任何会改变状态的业务方法（仅调用无副作用的 getter）。
用法：python scripts/frida/probe_absvol.py [--live]
  不加 --live 只做枚举 + 字段快照；
  加 --live 则挂上 setAbsVolumeFlag/getVolume 等方法的调用追踪，运行 30 秒。
"""
import sys
import time

import frida

HOST = "127.0.0.1:27042"
TARGET = "com.android.bluetooth"

JS_ENUM = r"""
function w(s){ send(String(s)); }
try {
  Java.perform(function(){
    var C = Java.use("com.android.bluetooth.avrcp.Avrcp_ext");
    w("===== Avrcp_ext 中 volume / abs 相关方法 =====");
    C.class.getDeclaredMethods().forEach(function(m){
      var n = m.getName().toLowerCase();
      if (n.indexOf("volume") >= 0 || n.indexOf("abs") >= 0) {
        var ps = [];
        m.getParameterTypes().forEach(function(p){ ps.push(p.getName()); });
        w("M " + m.getReturnType().getName() + " " + m.getName() + "(" + ps.join(",") + ")");
      }
    });
    w("===== 相关字段 =====");
    C.class.getDeclaredFields().forEach(function(f){
      var n = f.getName().toLowerCase();
      if (n.indexOf("volume") >= 0 || n.indexOf("abs") >= 0 || n.indexOf("device") >= 0) {
        f.setAccessible(true);
        var v;
        try { v = String(f.get(null)); } catch(e){ v = "<instance field>"; }
        w("F " + f.getType().getName() + " " + f.getName() + " = " + v);
      }
    });
    w("===== VolumeManager 类 =====");
    ["com.android.bluetooth.avrcp.VolumeManager",
     "com.android.bluetooth.avrcp.AvrcpTargetService"].forEach(function(cn){
      try {
        var V = Java.use(cn);
        w("--- " + cn + " ---");
        V.class.getDeclaredMethods().forEach(function(m){
          var n = m.getName().toLowerCase();
          if (n.indexOf("volume") >= 0 || n.indexOf("abs") >= 0) {
            var ps = [];
            m.getParameterTypes().forEach(function(p){ ps.push(p.getName()); });
            w("M " + m.getReturnType().getName() + " " + m.getName() + "(" + ps.join(",") + ")");
          }
        });
      } catch(e){ w("N/A " + cn + " : " + e); }
    });
  });
} catch(e){ w("JS ERROR: " + e + "\n" + (e.stack||"")); }
"""

JS_LIVE = r"""
function w(s){ send(String(s)); }
function hex(b){ try { return b ? Java.array('byte', b).length : -1; } catch(e){ return -1; } }
try {
  Java.perform(function(){
    var C = Java.use("com.android.bluetooth.avrcp.Avrcp_ext");
    var seen = {};

    function hookOne(name){
      var ov = C[name];
      if (!ov || !ov.overloads) { w("[skip] " + name); return; }
      ov.overloads.forEach(function(ol){
        var sig = name + "(" + ol.argumentTypes.map(function(t){return t.className;}).join(",") + ")";
        if (seen[sig]) return;
        seen[sig] = true;
        ol.implementation = function(){
          var args = [];
          for (var i = 0; i < arguments.length; i++) {
            var a = arguments[i];
            args.push(a === null ? "null" : String(a));
          }
          var r;
          try { r = ol.call(this, ...arguments); } catch(e){ w("CALL ERR " + sig + " " + e); throw e; }
          w("[CALL] " + sig + " args=[" + args.join(", ") + "] -> " + r);
          return r;
        };
      });
      w("[hook] " + name + " overloads=" + ov.overloads.length);
    }

    ["getVolume","setVolume","hasAbsoluteVolumeSupport","isAbsoluteVolumeSupported",
     "setAbsVolumeFlag","getDeviceIndex","getAbsVolumeSupport","setAbsVolumeSupport",
     "isAbsVolumeSupported","getAbsoluteVolume","handleAbsVolChanged"].forEach(function(n){
      try { hookOne(n); } catch(e){ w("[miss] " + n + " : " + e); }
    });

    w("=== hooks installed, waiting ===");
  });
} catch(e){ w("JS ERROR: " + e + "\n" + (e.stack||"")); }
"""


def on_message(message, data):
    if message["type"] == "send":
        print(message["payload"], flush=True)
    elif message["type"] == "error":
        print("FRIDA ERROR:", message.get("stack", message), flush=True)


def main():
    live = "--live" in sys.argv
    dev = frida.get_device_manager().add_remote_device(HOST)
    pid = next((p.pid for p in dev.enumerate_processes() if p.name == TARGET), None)
    if pid is None:
        print("process not found:", TARGET)
        sys.exit(1)
    session = dev.attach(pid)
    script = session.create_script(JS_LIVE if live else JS_ENUM)
    script.on("message", on_message)
    script.load()
    time.sleep(30 if live else 3)
    session.detach()


if __name__ == "__main__":
    main()
