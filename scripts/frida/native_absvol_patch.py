#!/usr/bin/env python3
"""实验：让本机对这台音箱启用 AVRCP 绝对音量（绕过 native 的特性位校验）。

背景
----
音箱 SDP 只申报 features=1，缺 BTRC_FEAT_ABSOLUTE_VOLUME(0x02)。
Java 层把 isAbsoluteVolumeSupportingDevice 强开成 true 后，native 仍拒绝：
    E/bt_btif: set_volume_sho_mcast: Abs Vol not supported: 0x3c
    E/BluetoothAvrcpServiceJni: Failed set_volume, status: 6

该分支位于 libbluetooth_qti.so（被 strip，无符号）中 _ZL10set_volumehP10RawAddress
（模块偏移 0xfbc0c）。关键指令（偏移相对模块基址）：

    +fc1c0  madd x8, x22, x9, x8     ; x8 = &rcb[i]   （步长 0x1640）
    +fc1c4  ldrh w9, [x8, #4]        ; w9 = rcb[i].peer_features
    +fc1d0  mov  w10, #0x201         ; 掩码 = bit0|bit9
    +fc1d4  bics wzr, w10, w9
    +fc1dc  b.ne #日志/失败分支       ; (w10 & ~features) != 0 → 拒绝

本脚本在 +fc1c4 处挂 hook：进入时把 [x8+4] 与 0x201 或上，随后原指令重新读出该值
→ bics 结果为 0 → 不走 b.ne → 进入"支持绝对音量"路径。

同时（同 force_absvol.py）翻转 Java 判定并通知 AudioService。

注意：仅改运行时内存，不落盘；退出或重启蓝牙即可完全恢复。

脚本会常驻并每 1.5 秒复查一次 Java 判定——因此蓝牙断连重连、
SDP 重新协商把 features 写回 1 之后会自动重新生效，无需手动重跑。

用法:
    python native_absvol_patch.py             # 应用并常驻（Ctrl+C 退出即失效）
    python native_absvol_patch.py --hold 60   # 应用并保持 60 秒
    python native_absvol_patch.py --revert    # 立即还原 Java 侧判定
"""

import argparse
import os
import subprocess
import time

import frida

TARGET = "com.android.bluetooth"
MODULE = "libbluetooth_qti.so"
DEVICE = "SERIAL01"

# 实测地址（相对模块基址），见文件头说明
OFF_FEATURE_LOAD = 0xFC1C4   # ldrh w9, [x8, #4]
OFF_BRANCH_FAIL = 0xFC1DC    # b.ne 失败分支
REQUIRED_MASK = 0x201

JS_APPLY = r"""
function w(s){ send(String(s)); }
var MOD = "%MOD%";
var OFF_LOAD = %OFF_LOAD%;
var MASK = %MASK%;

// ---------- 1. native：抬高 peer_features ----------
(function(){
  var m = Process.findModuleByName(MOD);
  if (!m) { w("!! 模块未加载 " + MOD); return; }
  w("模块基址 " + m.base);
  var p = m.base.add(OFF_LOAD);
  Interceptor.attach(p, {
    onEnter: function(){
      try {
        var rcb = this.context.x8;          // &rcb[i]
        var featPtr = rcb.add(4);
        var old = featPtr.readU16();
        if ((old & MASK) !== MASK) {
          featPtr.writeU16(old | MASK);
          w("[native] peer_features " + old + " -> " + featPtr.readU16() + " @" + featPtr);
        }
      } catch(e){ w("[native] write err " + e); }
    }
  });
  w("[native] hook 已挂 @" + p);
})();

// ---------- 2. Java：翻转判定 ----------
Java.perform(function(){
  var C = Java.use("com.android.bluetooth.avrcp.Avrcp_ext");
  try {
    C.setVolumeNative.overloads.forEach(function(ol){
      ol.implementation = function(){
        var r = ol.apply(this, arguments);
        w("[java] setVolumeNative(" + arguments[0] + ") -> " + r);
        return r;
      };
    });
  } catch(e){ w("[java] hook setVolumeNative 失败 " + e); }

  Java.choose("com.android.bluetooth.avrcp.Avrcp_ext", {
    onMatch: function(o){
      var arr = o.deviceFeatures.value;
      for (var i = 0; i < arr.length; i++) {
        var d = arr[i];
        if (d === null) continue;
        var dev = d.mCurrentDevice.value;
        if (dev === null) continue;
        d.mFeatures.value = d.mFeatures.value | 0x02;
        d.isAbsoluteVolumeSupportingDevice.value = true;
        if (d.mInitialRemoteVolume.value === -1) d.mInitialRemoteVolume.value = 0x40;
        if (d.mRemoteVolume.value === -1) d.mRemoteVolume.value = 0x40;
        try {
          o.mAudioManager.value.avrcpSupportsAbsoluteVolume(dev.getAddress(), true);
          w("[java] 已对 " + dev.getAddress() + " 打开绝对音量并通知 AudioService");
        } catch(e){ w("[java] 通知失败 " + e); }
      }

      // 常驻复查：断连重连后 MSG_GET_RC_FEATURES 会把 features 写回 1，这里自动补回
      var lastState = "";
      setInterval(function(){
        try {
          var arr2 = o.deviceFeatures.value;
          for (var k = 0; k < arr2.length; k++) {
            var d2 = arr2[k];
            if (d2 === null) continue;
            var dev2 = d2.mCurrentDevice.value;
            if (dev2 === null) continue;
            var f = d2.mFeatures.value;
            if ((f & 0x02) === 0) {
              d2.mFeatures.value = f | 0x02;
              d2.isAbsoluteVolumeSupportingDevice.value = true;
              o.mAudioManager.value.avrcpSupportsAbsoluteVolume(dev2.getAddress(), true);
              w("[java] 重新补回 absVol (" + dev2.getAddress() + ") features " + f + " -> " + d2.mFeatures.value);
            }
            var st = dev2.getAddress() + ":" + d2.mFeatures.value + ":" + d2.isAbsoluteVolumeSupportingDevice.value;
            if (st !== lastState) { lastState = st; w("[state] " + st); }
          }
        } catch(e){}
      }, 1500);
    },
    onComplete: function(){}
  });
});
"""

JS_REVERT = r"""
function w(s){ send(String(s)); }
Java.perform(function(){
  Java.choose("com.android.bluetooth.avrcp.Avrcp_ext", {
    onMatch: function(o){
      var arr = o.deviceFeatures.value;
      for (var i = 0; i < arr.length; i++) {
        var d = arr[i];
        if (d === null) continue;
        var dev = d.mCurrentDevice.value;
        if (dev === null) continue;
        d.isAbsoluteVolumeSupportingDevice.value = false;
        d.mFeatures.value = d.mFeatures.value & ~0x02;
        try { o.mAudioManager.value.avrcpSupportsAbsoluteVolume(dev.getAddress(), false); } catch(e){}
        w("[revert] " + dev.getAddress() + " mFeatures=" + d.mFeatures.value);
      }
    },
    onComplete: function(){}
  });
});
"""


def ensure_frida() -> None:
    """确保设备上的 frida-server 可用。

    直接重启服务端：上一次会话异常退出时 frida 可能卡住（attach 无响应），
    重启是最省事的兜底。
    """
    env = {**os.environ, "MSYS_NO_PATHCONV": "1"}
    subprocess.run(["adb", "-s", DEVICE, "shell", "su -c 'killall frida-server 2>/dev/null; true'"],
                   check=False, env=env, capture_output=True)
    subprocess.run(["adb", "-s", DEVICE, "shell",
                    "su -c 'setsid /data/local/tmp/frida-server -l 0.0.0.0:27042 </dev/null >/dev/null 2>&1 &'"],
                   check=False, env=env, capture_output=True)
    time.sleep(3)
    subprocess.run(["adb", "-s", DEVICE, "forward", "tcp:27042", "tcp:27042"],
                   check=False, env=env, capture_output=True)
    time.sleep(1)


def connect_device():
    for i in range(3):
        try:
            d = frida.get_device_manager().add_remote_device("127.0.0.1:27042")
            d.enumerate_processes()
            return d
        except Exception as e:  # noqa: BLE001
            print(f"连接重试 {i + 1}/3: {e}", flush=True)
            time.sleep(2)
    raise SystemExit("无法连接 frida-server，请检查设备 root 与 /data/local/tmp/frida-server")


def adb_shell(*args: str) -> str:
    env = {**os.environ, "MSYS_NO_PATHCONV": "1"}
    r = subprocess.run(["adb", "-s", DEVICE, "shell", *args], capture_output=True, text=True, env=env)
    return r.stdout.strip()


def run(js: str, seconds: float) -> None:
    d = connect_device()
    pid = [p.pid for p in d.enumerate_processes() if p.name == TARGET][0]
    s = d.attach(pid)
    sc = s.create_script(js)
    sc.on("message", lambda m, _: print(m["payload"] if m["type"] == "send" else m, flush=True))
    sc.load()
    time.sleep(seconds)
    s.detach()


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--revert", action="store_true")
    ap.add_argument("--hold", type=int, default=0, help="保持秒数，0 = 常驻直到 Ctrl+C")
    a = ap.parse_args()

    if a.revert:
        ensure_frida()
        run(JS_REVERT, 4)
        return

    js = JS_APPLY.replace("%MOD%", MODULE).replace("%OFF_LOAD%", str(OFF_FEATURE_LOAD)).replace("%MASK%", str(REQUIRED_MASK))

    ensure_frida()
    d = connect_device()
    pid = [p.pid for p in d.enumerate_processes() if p.name == TARGET][0]
    s = d.attach(pid)
    sc = s.create_script(js)
    sc.on("message", lambda m, _: print(m["payload"] if m["type"] == "send" else m, flush=True))
    sc.load()
    time.sleep(2)

    if a.hold == 0:
        print("[常驻] 已生效，Ctrl+C 退出（退出即失效）", flush=True)
        try:
            while True:
                time.sleep(1)
        except KeyboardInterrupt:
            print("\n退出，恢复原样", flush=True)
            s.detach()
            return

    print("--- 把手机媒体音量在 8 / 12 之间切换 ---", flush=True)
    adb_shell("media", "volume", "--stream", "3", "--set", "8")
    time.sleep(3)
    adb_shell("media", "volume", "--stream", "3", "--set", "12")
    time.sleep(max(3, a.hold - 6))
    s.detach()
    # 退出前把 Java 判定还原：否则 AudioService 以为走 AVRCP 而不再衰减 PCM，
    # 但 native hook 已随断开设没，音量命令会被丢弃（表现为音量键失效、一直最大声）
    print("--- 还原 Java 侧判定 ---", flush=True)
    run(JS_REVERT, 3)


if __name__ == "__main__":
    main()
