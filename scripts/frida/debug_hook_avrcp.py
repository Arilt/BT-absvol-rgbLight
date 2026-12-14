# -*- coding: utf-8 -*-
"""调试 Hook（只读，不修改任何参数/返回值/字段）。

Hook com.android.bluetooth 中：
  1) Avrcp_ext$AvrcpMessageHandler.handleMessage(Message)
     - 记录 msg.what / arg1 / arg2
  2) Avrcp_ext.updateCurrentMediaState(BluetoothDevice)
     - 在调用原方法【前】【后】读取 mA2dpState / mCurrentPlayerState 的
       getBluetoothPlayState / isMusicActive，验证竞态窗口与新PlayStatus。

目的：确认播放中灯光熄灭的根因是否与开源 Avrcp_ext 实现一致：
  isPlaying = (playState==PLAYING) && (mA2dpState==STATE_PLAYING || isMusicActive)
  即 MediaSession 已 PLAYING 但 mA2dpState 滞后时误报 PAUSED。

本脚本绝不 set 任何值、不改 msg.arg1、不改返回，仅 send 日志。
"""
import sys, time, signal
import frida

HOST = "127.0.0.1:27042"
TARGET = "com.android.bluetooth"
RUN_SECONDS = 75  # 覆盖一次播放/停止/再播放周期

JS = r"""
function w(s){ send(String(s)); }
function safe(fn){ try { return fn(); } catch(e){ return "ERR:" + e; } }

var STATE_PLAYING = 10; // BluetoothA2dp.STATE_PLAYING
var STATE_NOT_PLAYING = 11;

// 读取 Avrcp_ext 实例上关键字段（以 this 为主， fallback 到遍历实例）
function readFields(inst){
  var out = {};
  out.mA2dpState = safe(function(){ return inst.mA2dpState.value; });
  out.mAudioManagerIsPlaying = safe(function(){ return inst.mAudioManagerIsPlaying.value; });
  var ps = safe(function(){ return inst.mCurrentPlayerState.value; });
  out.mCurrentPlayerState = (ps === null || ps === undefined) ? "null" : String(ps);
  out.playState = safe(function(){ return inst.getBluetoothPlayState(ps); });
  out.isMusicActive = safe(function(){
    var am = inst.mAudioManager.value;
    return am ? am.isMusicActive() : "no-mAudioManager";
  });
  return out;
}
function fmt(o){
  return "mA2dpState=" + o.mA2dpState
    + " playState=" + o.playState
    + " isMusicActive=" + o.isMusicActive
    + " mAudioMgrPlaying=" + o.mAudioManagerIsPlaying
    + " playerState=" + o.mCurrentPlayerState;
}

Java.perform(function(){
  w("== debug hook installed (READ-ONLY) ==");

  // 1) handleMessage
  try {
    var H = Java.use("com.android.bluetooth.avrcp.Avrcp_ext$AvrcpMessageHandler");
    H.handleMessage.overload("android.os.Message").implementation = function(msg){
      var what = safe(function(){ return msg.what.value; });
      var arg1 = safe(function(){ return msg.arg1.value; });
      var arg2 = safe(function(){ return msg.arg2.value; });
      if (what === 18) {
        w("HANDLE what=18(SET_A2DP_AUDIO_STATE) arg1=" + arg1 + " arg2=" + arg2
          + " [10=PLAYING,11=NOT_PLAYING]");
      }
      return this.handleMessage(msg); // 原样放行，不改 msg
    };
    w("hooked handleMessage");
  } catch(e){ w("hook handleMessage FAILED: " + e); }

  // 2) updateCurrentMediaState
  try {
    var A = Java.use("com.android.bluetooth.avrcp.Avrcp_ext");
    A.updateCurrentMediaState.overload("android.bluetooth.BluetoothDevice").implementation = function(dev){
      var before = readFields(this);
      w("UCMS before: " + fmt(before));
      var r = this.updateCurrentMediaState(dev);
      var after = readFields(this);
      w("UCMS after : " + fmt(after));
      return r;
    };
    w("hooked updateCurrentMediaState");
  } catch(e){ w("hook updateCurrentMediaState FAILED: " + e); }

  // 3) 补一个：convertPlayStateToPlayStatus 入参状态 -> 返回 newPlayStatus
  try {
    var A2 = Java.use("com.android.bluetooth.avrcp.Avrcp_ext");
    A2.convertPlayStateToPlayStatus.overload("android.media.session.PlaybackState").implementation = function(st){
      var r = this.convertPlayStateToPlayStatus(st);
      var state = safe(function(){ return st.getState(); });
      w("convPlay->status state=" + state + " => playStatus=" + r + " [1=PLAYING,2=PAUSED]");
      return r;
    };
    w("hooked convertPlayStateToPlayStatus");
  } catch(e){ w("hook convert FAILED: " + e); }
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
    print("attaching to", TARGET, "pid", pid, "for", RUN_SECONDS, "s", flush=True)
    session = dev.attach(pid)
    script = session.create_script(JS)
    script.on("message", on_message)
    script.load()

    def stop(sig, frm):
        print("signal, detaching", flush=True)
        try: session.detach()
        except Exception: pass
        sys.exit(0)
    signal.signal(signal.SIGINT, stop)

    time.sleep(RUN_SECONDS)
    print("== done, detaching ==", flush=True)
    session.detach()

if __name__ == "__main__":
    main()
