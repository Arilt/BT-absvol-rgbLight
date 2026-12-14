#!/usr/bin/env python3
"""只读侦察：定位 native 中 "Abs Vol not supported" 的代码引用点。

思路
----
libbluetooth_qti.so 被 strip，没有符号。但错误日志字符串在 .rodata 里，
AArch64 通过 ADRP + ADD 取它的地址。所以在运行中的进程里：
  1) 在模块内存里搜 ASCII 字符串，得到地址 S；
  2) 在可执行段里扫描 ADRP/ADD 指令对，找出 target == S 的那条；
  3) 反汇编附近指令，定位特性位比较与跳转分支。

全程只读，不写内存。

用法:
    python find_absvol_check.py
"""

import frida

TARGET = "com.android.bluetooth"
MODULE = "libbluetooth_qti.so"
NEEDLE = b"Abs Vol not supported"

JS = r"""
function w(s){ send(String(s)); }
var MOD = "%MOD%";
var NEEDLE = "%NEEDLE%";

function findString() {
  var hits = [];
  var m = Process.findModuleByName(MOD);
  m.enumerateRanges("r--").forEach(function(r){
    try {
      var res = Memory.scanSync(r.base, r.size, NEEDLE);
      res.forEach(function(h){ hits.push(h.address); });
    } catch(e){}
  });
  return hits;
}

function scanXrefs(target) {
  var out = [];
  var page = target.and(ptr("0xfffffffffffff000"));
  var low = target.and(ptr("0xfff")).toInt32();
  var mod = Process.findModuleByName(MOD);
  mod.enumerateRanges("r-x").forEach(function(r){
    var size = Math.min(r.size, 8 * 1024 * 1024);
    var buf;
    try { buf = Memory.readByteArray(r.base, size); } catch(e){ return; }
    var u8 = new Uint8Array(buf);
    var dv = new DataView(buf);
    var n = Math.floor(size / 4);
    // 记录最近一条 ADRP 的 (目标页, 寄存器, 地址)
    var lastAdrp = null;
    for (var i = 0; i < n; i++) {
      var insn = dv.getUint32(i * 4, true);
      var addr = r.base.add(i * 4);
      // ADRP: bit31=1, bits28..24=10000
      if ((insn & 0x9F000000) === 0x90000000) {
        var immlo = (insn >>> 29) & 0x3;
        var immhi = (insn >>> 5) & 0x7FFFF;
        var imm = (immhi << 2) | immlo;
        if (imm & (1 << 20)) imm -= (1 << 21);
        var pageAddr = addr.and(ptr("0xfffffffffffff000")).add(imm * 0x1000);
        lastAdrp = { page: pageAddr, rd: insn & 0x1F, addr: addr };
        continue;
      }
      if (lastAdrp && lastAdrp.page.equals(page)) {
        // ADD (imm): 0x91.. / 0x11..
        var base = insn & 0xFF000000;
        if (base === 0x91000000 || base === 0x11000000) {
          var imm12 = (insn >>> 10) & 0xFFF;
          var sh = (insn >>> 22) & 1;
          var val = sh ? (imm12 << 12) : imm12;
          var rn = (insn >>> 5) & 0x1F;
          var rd = insn & 0x1F;
          if (val === low && rn === lastAdrp.rd) {  // 允许 add x0, x8, #low 形式
            out.push({ adrp: lastAdrp.addr, add: addr, rd: rd });
          } else if (false) {
            out.push({ adrp: lastAdrp.addr, add: addr });
          }
        }
      }
      if (lastAdrp && !addr.equals(lastAdrp.addr) && i % 8 === 0) lastAdrp = lastAdrp;
    }
  });
  return out;
}

(function(){
  var m = Process.findModuleByName(MOD);
  if (!m) { w("模块未加载"); return; }
  w("模块基址 " + m.base + " size " + m.size);

  var hits = findString();
  w("字符串命中 " + hits.length + " 处");
  if (!hits.length) return;
  hits.slice(0, 3).forEach(function(a){ w("  S = " + a); });

  hits.slice(0, 2).forEach(function(S){
    w("--- 查找对 " + S + " 的引用 ---");
    var xrefs = scanXrefs(S);
    w("  引用点 " + xrefs.length + " 处");
    xrefs.slice(0, 3).forEach(function(x){
      w("  ADRP@" + x.adrp + " ADD@" + x.add);
      // 从 ADD 往前 40 条、往后 24 条反汇编
      var cur = x.add.sub(40 * 4);
      for (var k = 0; k < 64; k++) {
        try {
          var ins = Instruction.parse(cur);
          var mark = cur.equals(x.add) ? ">>" : "  ";
          w("   " + mark + " " + cur + "  " + ins.mnemonic + " " + ins.opStr);
          cur = ins.next;
        } catch(e){ cur = cur.add(4); }
      }
    });
  });
})();
"""


def main() -> None:
    js = JS.replace("%MOD%", MODULE).replace("%NEEDLE%", " ".join("%02x" % b for b in NEEDLE))
    d = frida.get_device_manager().add_remote_device("127.0.0.1:27042")
    pid = [p.pid for p in d.enumerate_processes() if p.name == TARGET][0]
    s = d.attach(pid)
    sc = s.create_script(js)
    sc.on("message", lambda m, _: print(m["payload"] if m["type"] == "send" else m))
    sc.load()
    import time

    time.sleep(20)
    s.detach()


if __name__ == "__main__":
    main()
