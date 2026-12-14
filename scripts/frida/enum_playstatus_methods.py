# -*- coding: utf-8 -*-
"""只读：枚举 Avrcp_ext 中与 PlayStatus / 原生上报相关的方法，
以及 updateCurrentMediaState 可能调用的下游方法。"""
import sys, time
import frida

HOST = "127.0.0.1:27042"
TARGET = "com.android.bluetooth"

JS = r"""
function w(s){ send(String(s)); }
Java.perform(function(){
  var C = Java.use("com.android.bluetooth.avrcp.Avrcp_ext");
  var ms = C.class.getDeclaredMethods();
  var pats = /playstatus|playstate|registernotification|native|updateplay|updatecurrent|sendplay|rsp|notify|setplay/i;
  var hits = [];
  ms.forEach(function(m){
    if (pats.test(m.getName())) {
      var ps = [];
      m.getParameterTypes().forEach(function(p){ ps.push(p.getName()); });
      hits.push("M " + m.getReturnType().getName() + " " + m.getName() + "(" + ps.join(",") + ")");
    }
  });
  w("=== Avrcp_ext playstatus-related methods (" + hits.length + ") ===");
  hits.sort().forEach(function(h){ w(h); });

  // 顶层 native 接口类
  ["com.android.bluetooth.avrcp.AvrcpNativeInterface"].forEach(function(cn){
    try {
      var N = Java.use(cn);
      var nm = N.class.getDeclaredMethods();
      w("=== " + cn + " (" + nm.length + ") ===");
      nm.forEach(function(m){
        var ps = [];
        m.getParameterTypes().forEach(function(p){ ps.push(p.getName()); });
        w("N " + m.getReturnType().getName() + " " + m.getName() + "(" + ps.join(",") + ")");
      });
    } catch(e) { w("NATIVE CLS ERR " + cn + ": " + e); }
  });
});
"""

def on_message(message, data):
    if message["type"] == "send":
        print(message["payload"], flush=True)
    elif message["type"] == "error":
        print("FRIDA ERROR:", message.get("stack", message), flush=True)

def main():
    dev = frida.get_device_manager().add_remote_device(HOST)
    pid = next((p.pid for p in dev.enumerate_processes() if p.name == TARGET), None)
    if pid is None:
        print("process not found:", TARGET); sys.exit(1)
    session = dev.attach(pid)
    script = session.create_script(JS)
    script.on("message", on_message)
    script.load()
    time.sleep(3)
    session.detach()

if __name__ == "__main__":
    main()
