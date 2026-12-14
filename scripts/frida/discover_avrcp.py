# -*- coding: utf-8 -*-
"""只读：枚举 com.android.bluetooth 进程中的 AVRCP 类、方法与字段。
不修改任何运行时状态。仅用于调试验证，确认 Hook 切入点。"""
import sys
import frida

HOST = "127.0.0.1:27042"
TARGET = "com.android.bluetooth"

JS = r"""
function w(s){ send(String(s)); }
try {
  w("JS loaded, typeof Java=" + (typeof Java));
  w("Process.arch=" + Process.arch + " runtime available");
  Java.perform(function(){
    w("=== Java.perform ready ===");
    var all = [];
    Java.enumerateLoadedClasses({
      onMatch: function(name){ all.push(name); },
      onComplete: function(){
        w("=== total loaded classes: " + all.length + " ===");
        var bt = all.filter(function(n){ return n.indexOf("com.android.bluetooth") === 0; });
        w("=== com.android.bluetooth classes: " + bt.length + " ===");
        bt.slice(0, 25).forEach(function(n){ w("BT " + n); });
        var matches = all.filter(function(n){ return /avrcp/i.test(n); });
        w("=== avrcp matches: " + matches.length + " ===");
        matches.forEach(function(n){ w("CLASS " + n); });
      }
    });
  });
} catch(e) {
  w("JS ERROR: " + e + "\n" + (e.stack || ""));
}
"""

def on_message(message, data):
    if message["type"] == "send":
        print(message["payload"])
    elif message["type"] == "error":
        print("FRIDA ERROR:", message.get("stack", message))

def main():
    dev = frida.get_device_manager().add_remote_device(HOST)
    pid = None
    for p in dev.enumerate_processes():
        if p.name == TARGET:
            pid = p.pid
            break
    if pid is None:
        print("process not found:", TARGET)
        sys.exit(1)
    print("attaching to", TARGET, "pid", pid)
    session = dev.attach(pid)
    script = session.create_script(JS)
    script.on("message", on_message)
    script.load()
    import time
    time.sleep(3)
    session.detach()

if __name__ == "__main__":
    main()
