#!/usr/bin/env python3
"""生成"蓝牙可用音量曲线"配置。

背景
----
本机 A2DP 归属 DEVICE_CATEGORY_HEADSET（与有线耳机共用）。音箱律动灯依据
PCM 幅度判定，手机衰减过深时灯不亮。故把该 category 下 AUDIO_STREAM_MUSIC
的曲线整体抬平，使最低档位也在灯的检测阈值之上。

用法
----
    python make_bt_curve.py --atten-mb -900
    python make_bt_curve.py --atten-mb -900 --dry-run      # 只打印各档位 dB

--atten-mb 为曲线首点（音量索引 1）的衰减毫贝，0 dB 为满幅。
Android 的档位→曲线坐标换算：percent = index * 100 / index_max（本机 max=15）。
"""

import argparse
import math
import pathlib
import re
import sys
import xml.etree.ElementTree as ET

HERE = pathlib.Path(__file__).resolve().parent
ASSETS = HERE / "../../assets/audio"
STOCK = ASSETS / "audio_policy_volumes.stock.xml"
OUT = ASSETS / "audio_policy_volumes.bt-curve.xml"

INDEX_MAX = 15  # STREAM_MUSIC 的 index 上限（本机 0..15）


def db_at_index(atten_mb: int, index: int) -> float:
    """按 (1,atten_mb)-(100,0) 两点线性插值，估算某档位实际衰减（dB）。"""
    percent = index * 100.0 / INDEX_MAX
    mb = atten_mb * (1.0 - (percent - 1.0) / 99.0)
    return mb / 100.0


def build(atten_mb: int) -> str:
    src = STOCK.read_text(encoding="utf-8")

    # 1) HEADSET 类别（A2DP 实际落在这里）：替换整段
    src, n_headset = re.subn(
        r'[ \t]*<volume stream="AUDIO_STREAM_MUSIC" deviceCategory="DEVICE_CATEGORY_HEADSET">.*?</volume>',
        f'''    <!-- A2DP/headset: keep PCM above the speaker lamp detection threshold
         at EVERY volume index; raise the first point to trade range for margin. -->
    <volume stream="AUDIO_STREAM_MUSIC" deviceCategory="DEVICE_CATEGORY_HEADSET">
        <point>1,{atten_mb}</point>
        <point>100,0</point>
    </volume>''',
        src,
        flags=re.S,
    )

    # 2) EXT_MEDIA 类别（部分机型/外设走这里）：同样处理，保持行为一致
    src, n_ext = re.subn(
        r'[ \t]*<volume stream="AUDIO_STREAM_MUSIC" deviceCategory="DEVICE_CATEGORY_EXT_MEDIA"\s*\n\s*ref="DEFAULT_MEDIA_VOLUME_CURVE"\s*/>',
        f'''    <volume stream="AUDIO_STREAM_MUSIC" deviceCategory="DEVICE_CATEGORY_EXT_MEDIA">
        <point>1,{atten_mb}</point>
        <point>100,0</point>
    </volume>''',
        src,
    )

    if n_headset != 1 or n_ext != 1:
        sys.exit(f"替换失败：HEADSET={n_headset} EXTERNAL_MEDIA={n_ext}（应各 1 处）")

    ET.fromstring(src.encode("utf-8"))  # 语法校验
    return src


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--atten-mb", type=int, default=-900, help="首点衰减（毫贝），默认 -900")
    ap.add_argument("--dry-run", action="store_true", help="不写文件，只打印各档位 dB")
    args = ap.parse_args()

    print(f"首点衰减 {args.atten_mb} mB 下的档位增益：")
    for i in range(1, INDEX_MAX + 1):
        print(f"  idx {i:2d} -> {db_at_index(args.atten_mb, i):6.2f} dB")

    if args.dry_run:
        return

    OUT.write_text(build(args.atten_mb), encoding="utf-8", newline="\n")
    print(f"已写入 {OUT}（LF 换行，与设备逐字节一致）")


if __name__ == "__main__":
    main()
