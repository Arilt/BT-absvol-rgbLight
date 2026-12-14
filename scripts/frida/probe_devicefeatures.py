# -*- coding: utf-8 -*-
"""只读探针：读取 Avrcp_ext.deviceFeatures 数组的真实内容，确认
   - mFeatures 是否含 BTRC_FEAT_ABSOLUTE_VOLUME (0x02)
   - isAbsoluteVolumeSupportingDevice 的真实取值
   - 当前远端音量 / 初始音量
不修改任何字段、不触发任何业务方法。"""
import sys
import time

import frida

HOST = "127.0.0.1:27042"
TARGET = "com.android.bluetooth"

JS = r"""
function w(s){ send(String(s)); }
try {
  Java.perform(function(){
    var C = Java.use("com.android.bluetooth.avrcp.Avrcp_ext");

    // 1. 找实例
    var inst = null;
    try {
      var cls = Java.use("com.android.bluetooth.avrcp.Avrcp_ext");
      w("class=" + cls.class.getName());
    } catch(e){ w("use err " + e); }

    // 通过静态字段或已注册实例拿不到，改从 dump 已知字段入手：
    // deviceFeatures 是实例字段数组，需先拿到对象。用 Java.choose 扫描堆。
    var found = 0;
    Java.choose("com.android.bluetooth.avrcp.Avrcp_ext", {
      onMatch: function(o){
        found++;
        w("===== Avrcp_ext instance #" + found + " =====");
        var fields = ["mFeatures","mLocalVolume","mRemoteVolume","mLastLocalVolume",
                      "mAbsVolThreshold","maxAvrcpConnections"];
        fields.forEach(function(fn){
          try { w("  " + fn + " = " + o[fn].value); } catch(e){ w("  " + fn + " N/A"); }
        });
        // deviceFeatures 数组
        try {
          var arr = o.deviceFeatures.value;
          if (arr === null) { w("  deviceFeatures = null"); return; }
          w("  deviceFeatures.length = " + arr.length);
          for (var i = 0; i < arr.length; i++) {
            var d = arr[i];
            if (d === null) { w("  [" + i + "] null"); continue; }
            w("  --- deviceFeatures[" + i + "] ---");
            ["mCurrentDevice","isActiveDevice","isAbsoluteVolumeSupportingDevice",
             "mFeatures","mRemoteVolume","mInitialRemoteVolume","mLocalVolume",
             "mLastLocalVolume","mBlackListVolume","mVolCmdSetInProgress"].forEach(function(fn){
              try {
                var v = d[fn].value;
                if (fn === "mFeatures" && typeof v === "number") {
                  w("    " + fn + " = " + v + " (0x" + v.toString(16) +
                    ") ABS_VOL(0x02)=" + ((v & 0x02) !== 0));
                } else {
                  w("    " + fn + " = " + v);
                }
              } catch(e){ w("    " + fn + " N/A"); }
            });
          }
        } catch(e){ w("  deviceFeatures err: " + e); }
      },
      onComplete: function(){ w("choose complete, instances=" + found); }
    });
  });
} catch(e){ w("JS ERROR: " + e + "\n" + (e.stack||"")); }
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
        print("process not found:", TARGET)
        sys.exit(1)
    session = dev.attach(pid)
    script = session.create_script(JS)
    script.on("message", on_message)
    script.load()
    time.sleep(5)
    session.detach()


if __name__ == "__main__":
    main()
