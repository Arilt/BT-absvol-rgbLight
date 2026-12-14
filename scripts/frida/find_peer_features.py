#!/usr/bin/env python3
"""只读侦察：在 native 蓝牙栈里定位"对端特性位"（peer_features）。

背景
----
Java 层把 isAbsoluteVolumeSupportingDevice 强开成 true 后，native 仍拒绝下发：
    bt_btif: set_volume_sho_mcast: Abs Vol not supported: 0x3c
它读的是自己结构体里的 peer_features（SDP 解析结果，本机为 1，缺
BTRC_FEAT_ABSOLUTE_VOLUME=0x02），与 Java 字段无关。

本脚本只做扫描，不写内存：在 libbluetooth_qti.so 的可写段里按对端 MAC 搜索，
把命中处前后的字节打出来，便于确认 peer_features 的相对偏移。

用法:
    python find_peer_features.py [MAC]
"""

import sys
import binascii

import frida

TARGET = "com.android.bluetooth"
MODULE = "libbluetooth_qti.so"
DEFAULT_MAC = "AA:BB:CC:DD:EE:FF"

JS = r"""
function w(s){ send(String(s)); }
var MAC = "%MAC%";
var MOD = "%MOD%";

function hexdumpRange(base, size){
  try {
    var buf = Memory.readByteArray(base, size);
    var u8 = new Uint8Array(buf);
    var lines = [];
    for (var off = 0; off < size; off += 16) {
      var hex = [], asc = [];
      for (var i = 0; i < 16; i++) {
        var v = u8[off + i];
        hex.push(("0" + v.toString(16)).slice(-2));
        asc.push(v >= 32 && v < 127 ? String.fromCharCode(v) : ".");
      }
      lines.push(("0000" + (off).toString(16)).slice(-4) + "  " + hex.join(" ") + "  |" + asc.join("") + "|");
    }
    return lines.join("\n");
  } catch(e){ return "read err " + e; }
}

Java.perform(function(){
  var m = Process.findModuleByName(MOD);
  if (!m) { w("模块未加载: " + MOD); return; }
  w("模块基址 " + m.base + " size " + m.size);

  var parts = MAC.split(":");
  var fwd = [];
  for (var i = 0; i < 6; i++) fwd.push(parseInt(parts[i], 16));
  var rev = fwd.slice().reverse();
  var patFwd = fwd.map(function(b){ return ("0" + b.toString(16)).slice(-2); }).join(" ");
  var patRev = rev.map(function(b){ return ("0" + b.toString(16)).slice(-2); }).join(" ");
  w("正序 " + patFwd + " / 逆序 " + patRev);

  var total = 0;
  m.enumerateRanges("rw-").forEach(function(r){
    [patFwd, patRev].forEach(function(pat){
      try {
        Memory.scanSync(r.base, r.size, pat).forEach(function(hit){
          total++;
          if (total > 8) return;
          w("HIT @" + hit.address + "  （段 " + r.base + " rw-）");
          w(hexdumpRange(hit.address.sub(32), 96));
        });
      } catch(e){}
    });
  });
  w("命中总数 " + total);
});
"""


def main() -> None:
    mac = sys.argv[1] if len(sys.argv) > 1 else DEFAULT_MAC
    js = JS.replace("%MAC%", mac).replace("%MOD%", MODULE)

    d = frida.get_device_manager().add_remote_device("127.0.0.1:27042")
    pid = [p.pid for p in d.enumerate_processes() if p.name == TARGET][0]
    s = d.attach(pid)
    sc = s.create_script(js)
    sc.on("message", lambda m, _: print(m["payload"] if m["type"] == "send" else m))
    sc.load()
    import time

    time.sleep(6)
    s.detach()


if __name__ == "__main__":
    main()
