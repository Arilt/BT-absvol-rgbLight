# -*- coding: utf-8 -*-
"""只读全链路追踪：定位 playStatus 从判定到上报给音箱的完整路径。
只记录入参/返回值，不修改任何内容。"""
import sys, time
import frida

HOST = "127.0.0.1:27042"
TARGET = "com.android.bluetooth"
RUN_SECONDS = 70

JS = r"""
function w(s){ send(String(s)); }
function safe(fn){ try { return fn(); } catch(e){ return "ERR:" + e; } }

Java.perform(function(){
  w("== playstatus chain tracer (READ-ONLY) ==");
  var A = Java.use("com.android.bluetooth.avrcp.Avrcp_ext");

  // 1. updatePlayStatusForDevice(int deviceId, PlaybackState)
  try {
    A.updatePlayStatusForDevice.overload("int","android.media.session.PlaybackState").implementation = function(id, st){
      var state = safe(function(){ return st ? st.getState() : "null"; });
      w("CALL updatePlayStatusForDevice id=" + id + " state=" + state);
      var r = this.updatePlayStatusForDevice(id, st);
      return r;
    };
    w("hooked updatePlayStatusForDevice");
  } catch(e){ w("FAIL updatePlayStatusForDevice: " + e); }

  // 2. updatePlayStatusToStack(int)  -> 返回 boolean
  try {
    A.updatePlayStatusToStack.overload("int").implementation = function(v){
      var r = this.updatePlayStatusToStack(v);
      w("CALL updatePlayStatusToStack arg=" + v + " => ret=" + r);
      return r;
    };
    w("hooked updatePlayStatusToStack");
  } catch(e){ w("FAIL updatePlayStatusToStack: " + e); }

  // 3. sendPlaybackStatus(int, byte)
  try {
    A.sendPlaybackStatus.overload("int","byte").implementation = function(a, b){
      w("CALL sendPlaybackStatus a=" + a + " b(byte)=" + b);
      return this.sendPlaybackStatus(a, b);
    };
    w("hooked sendPlaybackStatus");
  } catch(e){ w("FAIL sendPlaybackStatus: " + e); }

  // 4. registerNotificationRspPlayStatusNative(int,int,[B)
  try {
    A.registerNotificationRspPlayStatusNative.overload("int","int","[B").implementation = function(a, b, c){
      w("NATIVE registerNotificationRspPlayStatusNative a=" + a + " playStatus=" + b);
      return this.registerNotificationRspPlayStatusNative(a, b, c);
    };
    w("hooked registerNotificationRspPlayStatusNative");
  } catch(e){ w("FAIL registerNotificationRspPlayStatusNative: " + e); }

  // 5. getPlayStatusRspNative([B,int,int,int)
  try {
    A.getPlayStatusRspNative.overload("[B","int","int","int").implementation = function(a, songLen, songPos, ps){
      w("NATIVE getPlayStatusRspNative playStatus=" + ps + " len=" + songLen + " pos=" + songPos);
      return this.getPlayStatusRspNative(a, songLen, songPos, ps);
    };
    w("hooked getPlayStatusRspNative");
  } catch(e){ w("FAIL getPlayStatusRspNative: " + e); }

  // 6. isPlayStateToBeUpdated(int) -> 决定是否更新
  try {
    A.isPlayStateToBeUpdated.overload("int").implementation = function(v){
      var r = this.isPlayStateToBeUpdated(v);
      w("CALL isPlayStateToBeUpdated(" + v + ") => " + r);
      return r;
    };
    w("hooked isPlayStateToBeUpdated");
  } catch(e){ w("FAIL isPlayStateToBeUpdated: " + e); }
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
