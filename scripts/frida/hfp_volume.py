#!/usr/bin/env python3
"""通过 HFP（+VGS）设置蓝牙音箱自身的音量。

原理
----
HeadsetNativeInterface.setVolume(device, speakerVol, micVol)
  -> setVolumeNative(...)  -> bta_ag 向 HF 发 +VGS=<speakerVol>

这走的是免提协议通道，与 AVRCP 绝对音量无关——后者在本机被 SDP 特性位与
native 校验双重拦截（见 docs/VOLUME_CURVE_SOLUTION.md）。

用法
----
    python hfp_volume.py --status            # 读取当前 mSpeakerVolume / mMicVolume
    python hfp_volume.py --set 3             # 设为 3（范围 0..15）
    python hfp_volume.py --set 3 --mic 3

注意：部分音箱把 VGS 0..15 映射成显示 1..16；设为 3 时显示可能是 4。
"""

import argparse
import sys

import frida

TARGET = "com.android.bluetooth"
SPEAKER_DEFAULT = "AA:BB:CC:DD:EE:FF"

JS_STATUS = r"""
function w(s){ send(String(s)); }
Java.perform(function(){
  Java.choose("com.android.bluetooth.hfp.HeadsetStateMachine", {
    onMatch: function(o){
      try {
        var d = o.mDevice.value;
        var addr = d ? (d.getAddress() + " " + d.getName()) : "(none)";
        w("dev=" + addr + " speakerVolume=" + o.mSpeakerVolume.value + " micVolume=" + o.mMicVolume.value);
      } catch(e){ w("ERR " + e); }
    },
    onComplete: function(){}
  });
});
"""

JS_SET = r"""
function w(s){ send(String(s)); }
var ADDR = "%s";
var VOL = %d;
var MIC = %d;
Java.perform(function(){
  var adapter = Java.use("android.bluetooth.BluetoothAdapter").getDefaultAdapter();
  var dev = adapter.getRemoteDevice(ADDR);
  Java.choose("com.android.bluetooth.hfp.HeadsetNativeInterface", {
    onMatch: function(o){
      try {
        var ok = o.setVolume(dev, VOL, MIC);
        w("setVolume(" + ADDR + ", " + VOL + ", " + MIC + ") 返回 " + ok);
      } catch(e){ w("setVolume 调用失败: " + e); }
    },
    onComplete: function(){}
  });
});
"""


def session():
    d = frida.get_device_manager().add_remote_device("127.0.0.1:27042")
    procs = [p.pid for p in d.enumerate_processes() if p.name == TARGET]
    if not procs:
        sys.exit("未找到蓝牙进程，请确认 frida-server 已启动")
    s = d.attach(procs[0])
    return s


def run(js: str, seconds: float = 3.0) -> None:
    s = session()
    sc = s.create_script(js)
    sc.on("message", lambda m, d: print(m["payload"] if m["type"] == "send" else m))
    sc.load()
    import time

    time.sleep(seconds)
    s.detach()


def main() -> None:
    ap = argparse.ArgumentParser()
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--status", action="store_true", help="读取当前 HFP 音量")
    g.add_argument("--set", type=int, help="设置音箱音量 0..15")
    ap.add_argument("--mic", type=int, default=None, help="麦克风音量，默认与扬声器相同")
    ap.add_argument("--addr", default=SPEAKER_DEFAULT, help="设备 MAC")
    a = ap.parse_args()

    if a.status:
        run(JS_STATUS)
        return

    if not 0 <= a.set <= 15:
        sys.exit("音量需在 0..15")
    mic = a.set if a.mic is None else a.mic
    run(JS_SET % (a.addr, a.set, mic))


if __name__ == "__main__":
    main()
