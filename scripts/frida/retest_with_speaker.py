# -*- coding: utf-8 -*-
"""音箱已连接后的复测脚本（只读）。

前置：音箱 KUANGXIANG K3 已开机并成功连接（A2dpStateMachine state=Connected）。
用法：先启动本脚本，再在手机上播放音乐，脚本会全程记录：
  - handleMessage 的 what=18 与 arg1
  - mA2dpState / playState / isMusicActive 快照
  - 调用链 updatePlayStatusForDevice -> updatePlayStatusToStack
    -> registerNotificationRspPlayStatusNative 的入参
不做任何修改。
"""
import sys, time, subprocess, re
import frida

HOST = "127.0.0.1:27042"
TARGET = "com.android.bluetooth"
RUN_SECONDS = 90

JS = r"""
function w(s){ send(String(s)); }
function safe(fn){ try { return fn(); } catch(e){ return "ERR:" + e; } }
var STATE_PLAYING = 10;

Java.perform(function(){
  w("== 复测 tracer (READ-ONLY) ==");

  // A2DP 状态回调
  try {
    var H = Java.use("com.android.bluetooth.avrcp.Avrcp_ext$AvrcpMessageHandler");
    H.handleMessage.overload("android.os.Message").implementation = function(msg){
      var what = safe(function(){ return msg.what.value; });
      var arg1 = safe(function(){ return msg.arg1.value; });
      var tag = (what === 18) ? "*** " : "";
      w(tag + "HANDLE what=" + what + " arg1=" + arg1);
      return this.handleMessage(msg);
    };
    w("hooked handleMessage");
  } catch(e){ w("FAIL handleMessage: " + e); }

  try {
    var A = Java.use("com.android.bluetooth.avrcp.Avrcp_ext");
    // 关键字段快照
    A.updateCurrentMediaState.overload("android.bluetooth.BluetoothDevice").implementation = function(dev){
      var ps = safe(function(){ return this.mCurrentPlayerState.value; });
      var snap = "mA2dpState=" + safe(function(){ return this.mA2dpState.value; })
        + " playState=" + safe(function(){ return this.getBluetoothPlayState(ps); })
        + " isMusicActive=" + safe(function(){ return this.mAudioManager.value.isMusicActive(); })
        + " mAudioMgrPlaying=" + safe(function(){ return this.mAudioManagerIsPlaying.value; })
        + " playerState=" + safe(function(){ return ps ? ps.getState() : "null"; });
      w("UCMS " + snap);
      return this.updateCurrentMediaState(dev);
    };
    // 转换函数：playState -> playStatus
    A.convertPlayStateToPlayStatus.overload("android.media.session.PlaybackState").implementation = function(st){
      var r = this.convertPlayStateToPlayStatus(st);
      var s = safe(function(){ return st ? st.getState() : "null"; });
      w("CONV state=" + s + " => playStatus=" + r);
      return r;
    };
    // 上报链
    A.updatePlayStatusForDevice.overload("int","android.media.session.PlaybackState").implementation = function(id, st){
      var s = safe(function(){ return st ? st.getState() : "null"; });
      w("CHAIN updatePlayStatusForDevice id=" + id + " state=" + s);
      return this.updatePlayStatusForDevice(id, st);
    };
    A.updatePlayStatusToStack.overload("int").implementation = function(v){
      var r = this.updatePlayStatusToStack(v);
      w("CHAIN updatePlayStatusToStack(" + v + ") => " + r);
      return r;
    };
    A.registerNotificationRspPlayStatusNative.overload("int","int","[B").implementation = function(a, b, c){
      w("CHAIN registerNotificationRspPlayStatusNative playStatus=" + b + " [1=PLAYING,2=PAUSED]");
      return this.registerNotificationRspPlayStatusNative(a, b, c);
    };
    A.sendPlaybackStatus.overload("int","byte").implementation = function(a, b){
      w("CHAIN sendPlaybackStatus b=" + b);
      return this.sendPlaybackStatus(a, b);
    };
    w("hooked chain methods");
  } catch(e){ w("FAIL chain: " + e); }
});
"""

def on_message(message, data):
    if message["type"] == "send":
        print(message["payload"], flush=True)
    elif message["type"] == "error":
        print("FRIDA ERROR:", message.get("stack", message), flush=True)

def a2dp_connected():
    try:
        out = subprocess.run(
            ["adb", "-s", "SERIAL01", "shell",
             "dumpsys bluetooth_manager | grep 'A2dpStateMachine state=' | head -1"],
            capture_output=True, text=True, timeout=15).stdout
        return "Connected" in out
    except Exception:
        return False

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
