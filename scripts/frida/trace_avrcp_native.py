# -*- coding: utf-8 -*-
"""只读捕获 Avrcp_ext 所有 *Native 方法的调用与参数。

用途：确认手机经 AVRCP 原生层实际发给音箱的每一条响应/通知，
排查是否存在 playStatus 之外导致音箱关灯的信号。
不修改任何参数、返回值或字段。
"""
import sys, time
import frida

HOST = "127.0.0.1:27042"
TARGET = "com.android.bluetooth"
RUN_SECONDS = int(sys.argv[1]) if len(sys.argv) > 1 else 60

JS = r"""
function w(s){ send(String(s)); }
Java.perform(function(){
  w("== avrcp native tracer (READ-ONLY) ==");
  var A = Java.use("com.android.bluetooth.avrcp.Avrcp_ext");
  var cls = A.class;
  var methods = cls.getDeclaredMethods();
  var hooked = 0;
  for (var i = 0; i < methods.length; i++) {
    var m = methods[i];
    var name = m.getName();
    if (!/Native$/.test(name)) continue;
    try {
      var types = m.getParameterTypes();
      var ov = A[name];
      if (!ov) continue;
      var overloads = ov.overloads;
      for (var k = 0; k < overloads.length; k++) {
        (function(nm, o){
          o.implementation = function(){
            var args = [];
            for (var a = 0; a < arguments.length; a++) {
              var v = arguments[a];
              try {
                if (v === null || v === undefined) { args.push("null"); }
                else if (typeof v === "number" || typeof v === "string") { args.push(String(v)); }
                else if (v.getClass && v.getClass().isArray && v.getClass().isArray()) { args.push("byte[" + v.length + "]"); }
                else { args.push(String(v)); }
              } catch(e) { args.push("?"); }
            }
            w("NATIVE " + nm + "(" + args.join(", ") + ")");
            return o.apply(this, arguments);
          };
          hooked++;
        })(name, overloads[k]);
      }
    } catch(e) { w("FAIL " + name + ": " + e); }
  }
  w("hooked native overloads: " + hooked);
  // 位置通知也一并看
  try {
    A.sendPlayPosNotificationRsp.overload("long","long").implementation = function(a,b){
      w("POSNOTI pos=" + a + " dur=" + b);
      return this.sendPlayPosNotificationRsp(a,b);
    };
    w("hooked sendPlayPosNotificationRsp");
  } catch(e){ w("skip posnoti: " + e); }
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
    print("attaching", TARGET, "pid", pid, "for", RUN_SECONDS, "s", flush=True)
    session = dev.attach(pid)
    script = session.create_script(JS)
    script.on("message", on_message)
    script.load()
    time.sleep(RUN_SECONDS)
    print("== done ==", flush=True)
    session.detach()

if __name__ == "__main__":
    main()
