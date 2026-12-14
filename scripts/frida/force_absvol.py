# -*- coding: utf-8 -*-
"""运行时实验（可逆）：强制对当前音箱启用 AVRCP 绝对音量，并观察下发链路。

背景
----
音箱 SDP 只申报 AVRCP CATEGORY_1(0x01)，未置 BTRC_FEAT_ABSOLUTE_VOLUME(0x02)，
因此 Avrcp_ext 判定 isAbsoluteVolumeSupportingDevice=false，AudioService 收到
avrcpSupportsAbsoluteVolume(false)，手机只能在软件侧衰减 PCM（→ 灯灭）。

本脚本在内存中把该判定翻成 true，并通知 AudioService，随后观察：
  1. AudioService 是否回调 setAbsoluteVolume(int)      ← 决定音量是否改走 AVRCP
  2. setVolumeNative(int,byte[]) 是否下发、返回值        ← 决定 0x54 是否发出
  3. volumeChangeRequestFromNative 是否有回包            ← 决定音箱是否真的响应

只改运行时内存，不写任何文件；断开 Frida 或重启蓝牙进程即完全恢复。
用法：
    python scripts/frida/force_absvol.py              # 应用 + 观察 120 秒
    python scripts/frida/force_absvol.py --revert     # 立即恢复
    python scripts/frida/force_absvol.py --status     # 只看当前值
"""
import sys
import time

import frida

HOST = "127.0.0.1:27042"
TARGET = "com.android.bluetooth"

JS_COMMON = r"""
function w(s){ send(String(s)); }
Java.perform(function(){
  var INST = null;
  Java.choose("com.android.bluetooth.avrcp.Avrcp_ext", {
    onMatch: function(o){ INST = o; },
    onComplete: function(){
      if (INST === null) { w("!! Avrcp_ext 实例未找到"); return; }
      var arr = INST.deviceFeatures.value;
      for (var i = 0; i < arr.length; i++) {
        var d = arr[i];
        if (d === null) continue;
        var dev = d.mCurrentDevice.value;
        if (dev === null) continue;
        w("[dev" + i + "] " + dev.getAddress() + " name=" + dev.getName() +
          " mFeatures=" + d.mFeatures.value + " absVol=" + d.isAbsoluteVolumeSupportingDevice.value +
          " initRemote=" + d.mInitialRemoteVolume.value + " remote=" + d.mRemoteVolume.value +
          " local=" + d.mLocalVolume.value + " active=" + d.isActiveDevice.value);
      }
      w("[sys] mAudioStreamMax=" + INST.mAudioStreamMax.value +
        " mAbsVolThreshold=" + INST.mAbsVolThreshold.value +
        " mLocalVolume=" + INST.mLocalVolume.value);
    }
  });
});
"""


def build_js(mode):
    if mode == "status":
        return JS_COMMON

    if mode == "revert":
        return r"""
function w(s){ send(String(s)); }
Java.perform(function(){
  var INST = null;
  Java.choose("com.android.bluetooth.avrcp.Avrcp_ext", {
    onMatch: function(o){ INST = o; },
    onComplete: function(){
      if (INST === null) { w("!! 实例未找到"); return; }
      var arr = INST.deviceFeatures.value;
      for (var i = 0; i < arr.length; i++) {
        var d = arr[i];
        if (d === null) continue;
        var dev = d.mCurrentDevice.value;
        if (dev === null) continue;
        d.isAbsoluteVolumeSupportingDevice.value = false;
        d.mFeatures.value = d.mFeatures.value & ~0x02;
        try {
          INST.mAudioManager.value.avrcpSupportsAbsoluteVolume(dev.getAddress(), false);
          w("[revert] 已对 " + dev.getAddress() + " 关闭绝对音量并通知 AudioService");
        } catch(e) { w("[revert] 通知失败: " + e); }
      }
      w("[revert] 完成（蓝牙重启即为彻底复位）");
    }
  });
});
"""

    # apply + watch
    return r"""
function w(s){ send(String(s)); }
Java.perform(function(){
  // ---------- 1. 安装观察 Hook ----------
  var C = Java.use("com.android.bluetooth.avrcp.Avrcp_ext");

  function hook(name, tag){
    try {
      var ov = C[name];
      ov.overloads.forEach(function(ol){
        ol.implementation = function(){
          var a = [];
          for (var i = 0; i < arguments.length; i++) {
            var v = arguments[i];
            if (v !== null && v.getClass && v.getClass().getName() === "[B") {
              a.push("<byte[] len=" + v.length + ">");
            } else { a.push(String(v)); }
          }
          var r = ol.apply(this, arguments);
          w("[HIT] " + tag + "(" + a.join(",") + ") -> " + r);
          return r;
        };
      });
      w("[hook] " + tag);
    } catch(e){ w("[hook miss] " + tag + " : " + e); }
  }

  hook("setAbsoluteVolume", "setAbsoluteVolume");
  hook("setVolumeNative", "setVolumeNative");
  hook("volumeChangeRequestFromNative", "volChangeReqFromNative");
  hook("setAbsVolumeFlag", "setAbsVolumeFlag");
  hook("adjustVolume", "adjustVolume");

  // ---------- 2. 翻转判定 ----------
  var INST = null;
  Java.choose("com.android.bluetooth.avrcp.Avrcp_ext", {
    onMatch: function(o){ INST = o; },
    onComplete: function(){
      if (INST === null) { w("!! 实例未找到"); return; }
      var arr = INST.deviceFeatures.value;
      var done = 0;
      for (var i = 0; i < arr.length; i++) {
        var d = arr[i];
        if (d === null) continue;
        var dev = d.mCurrentDevice.value;
        if (dev === null) continue;
        if (!d.isActiveDevice.value) { w("[skip] dev" + i + " 非活动设备"); continue; }

        var oldF = d.mFeatures.value;
        d.mFeatures.value = oldF | 0x02;
        d.isAbsoluteVolumeSupportingDevice.value = true;
        // 伪造“音箱曾上报初始音量”，避开 blackListCurrentDevice 分支
        if (d.mInitialRemoteVolume.value === -1) d.mInitialRemoteVolume.value = 0x40;
        if (d.mRemoteVolume.value === -1) d.mRemoteVolume.value = 0x40;

        try {
          INST.mAudioManager.value.avrcpSupportsAbsoluteVolume(dev.getAddress(), true);
          w("[apply] " + dev.getAddress() + " mFeatures " + oldF + " -> " + d.mFeatures.value +
            ", absVol=true, initRemote=" + d.mInitialRemoteVolume.value +
            ", 已通知 AudioService(avrcpSupportsAbsoluteVolume=true)");
        } catch(e){
          w("[apply] 通知 AudioService 失败: " + e);
        }
        done++;
      }
      w("[apply] 生效设备数=" + done);
      w("[ready] 现在请调节手机媒体音量，观察是否出现 setVolumeNative");
    }
  });
});
"""


def on_message(message, data):
    if message["type"] == "send":
        print(message["payload"], flush=True)
    elif message["type"] == "error":
        print("FRIDA ERROR:", message.get("stack", message), flush=True)


def main():
    mode = "apply"
    if "--revert" in sys.argv:
        mode = "revert"
    elif "--status" in sys.argv:
        mode = "status"
    hold = 120
    for a in sys.argv:
        if a.startswith("--hold="):
            hold = int(a.split("=")[1])

    dev = frida.get_device_manager().add_remote_device(HOST)
    pid = next((p.pid for p in dev.enumerate_processes() if p.name == TARGET), None)
    if pid is None:
        print("process not found:", TARGET)
        sys.exit(1)

    session = dev.attach(pid)
    script = session.create_script(build_js(mode))
    script.on("message", on_message)
    script.load()
    if mode == "apply":
        print(f"[i] 观察窗口 {hold}s，Ctrl-C 结束（不改动任何持久状态）", flush=True)
    time.sleep(hold if mode == "apply" else 4)
    session.detach()


if __name__ == "__main__":
    main()
