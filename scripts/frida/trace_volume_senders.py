#!/usr/bin/env python3
"""监视"谁在向音箱下发音量"。

Hook 掉所有可能下发音量的 Java 入口，播放音乐时观察是否被调用：
  - android.bluetooth.BluetoothA2dp.*olume*       (AudioService -> 蓝牙栈)
  - com.android.bluetooth.a2dp.A2dpService.*olume*
  - com.android.bluetooth.avrcp.Avrcp_ext.*olume*
  - com.android.bluetooth.hfp.HeadsetService/HeadsetNativeInterface.*olume*

用法:
    python trace_volume_senders.py               # 只挂 hook，等外部播放
    python trace_volume_senders.py --trigger 20  # 挂上后自动按一次播放/暂停，观察 20 秒
"""

import argparse
import os
import subprocess
import time

import frida

TARGET = "com.android.bluetooth"
DEVICE = "SERIAL01"

JS = r"""
function w(s){ send(String(s)); }
var CLASSES = [
  "android.bluetooth.BluetoothA2dp",
  "com.android.bluetooth.a2dp.A2dpService",
  "com.android.bluetooth.avrcp.Avrcp_ext",
  "com.android.bluetooth.hfp.HeadsetService",
  "com.android.bluetooth.hfp.HeadsetNativeInterface"
];
Java.perform(function(){
  CLASSES.forEach(function(cn){
    var C;
    try { C = Java.use(cn); } catch(e){ return; }
    var hooked = 0;
    C.class.getDeclaredMethods().forEach(function(m){
      var n = m.getName();
      if (!/olume/i.test(n)) return;
      try {
        var overloads = C[n].overloads;
        overloads.forEach(function(ov){
          ov.implementation = function(){
            var args = [];
            for (var i = 0; i < arguments.length; i++) {
              var a = arguments[i];
              try { args.push(a === null ? "null" : String(a)); } catch(e){ args.push("?"); }
            }
            w("HIT " + cn.split(".").pop() + "." + n + "(" + args.join(", ") + ")");
            return ov.apply(this, arguments);
          };
          hooked++;
        });
      } catch(e){ w("hook fail " + cn + "." + n + " : " + e); }
    });
    if (hooked) w("已挂 " + cn + " : " + hooked + " 个重载");
  });
});
"""


def adb(*args: str) -> None:
    subprocess.run(["adb", "-s", DEVICE, "shell", *args], check=False,
                   env={**os.environ, "MSYS_NO_PATHCONV": "1"})


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--trigger", type=int, default=0, help="自动触发播放并观察的秒数")
    a = ap.parse_args()

    d = frida.get_device_manager().add_remote_device("127.0.0.1:27042")
    pid = [p.pid for p in d.enumerate_processes() if p.name == TARGET][0]
    s = d.attach(pid)
    sc = s.create_script(JS)
    sc.on("message", lambda m, _: print(m["payload"] if m["type"] == "send" else m, flush=True))
    sc.load()

    if a.trigger:
        time.sleep(3)
        print("--- 触发播放 ---", flush=True)
        adb("input", "keyevent", "85")
        time.sleep(a.trigger / 2)
        print("--- 暂停 ---", flush=True)
        adb("input", "keyevent", "85")
        time.sleep(a.trigger / 2)
    else:
        time.sleep(30)

    s.detach()


if __name__ == "__main__":
    main()
