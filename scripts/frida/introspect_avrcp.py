# -*- coding: utf-8 -*-
"""只读：反射打印 Avrcp_ext 与 AvrcpMessageHandler 的字段/方法签名。
不修改任何状态。"""
import sys, time
import frida

HOST = "127.0.0.1:27042"
TARGET = "com.android.bluetooth"

JS = r"""
function w(s){ send(String(s)); }
try {
  Java.perform(function(){
    function dump(clsName){
      w("===== " + clsName + " =====");
      var C = Java.use(clsName);
      var fields = C.class.getDeclaredFields();
      w("-- fields (" + fields.length + ") --");
      fields.forEach(function(f){
        f.setAccessible(true);
        w("F " + f.getType().getName() + " " + f.getName());
      });
      var methods = C.class.getDeclaredMethods();
      w("-- methods (" + methods.length + ") --");
      methods.forEach(function(m){
        var ps = [];
        m.getParameterTypes().forEach(function(p){ ps.push(p.getName()); });
        w("M " + m.getReturnType().getName() + " " + m.getName() + "(" + ps.join(",") + ")");
      });
    }
    dump("com.android.bluetooth.avrcp.Avrcp_ext");
    dump("com.android.bluetooth.avrcp.Avrcp_ext$AvrcpMessageHandler");
    dump("com.android.bluetooth.avrcp.Avrcp_ext$AudioManagerPlaybackListener");
    // 常量（static final int）
    var A = Java.use("com.android.bluetooth.avrcp.Avrcp_ext");
    ["MSG_SET_A2DP_AUDIO_STATE"].forEach(function(n){
      try { w("CONST " + n + " = " + A[n].value); } catch(e){ w("CONST " + n + " N/A"); }
    });
  });
} catch(e){ w("JS ERROR: " + e + "\n" + (e.stack||"")); }
"""

def on_message(message, data):
    if message["type"] == "send":
        print(message["payload"])
    elif message["type"] == "error":
        print("FRIDA ERROR:", message.get("stack", message))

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
