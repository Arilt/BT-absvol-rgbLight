package io.github.arlilt.btabsvol;

import android.bluetooth.BluetoothDevice;
import android.os.Handler;
import android.os.Looper;
import android.util.Log;

import java.util.HashMap;
import java.util.Map;

import de.robv.android.xposed.IXposedHookLoadPackage;
import de.robv.android.xposed.XC_MethodHook;
import de.robv.android.xposed.XposedBridge;
import de.robv.android.xposed.XposedHelpers;
import de.robv.android.xposed.callbacks.XC_LoadPackage;

/**
 * 在系统蓝牙进程（com.android.bluetooth）里强制启用 AVRCP 绝对音量（Java 侧）。
 *
 * <p>背景：音箱（KUANGXIANG K3）SDP 上报的远端特性缺 BTRC_FEAT_ABSOLUTE_VOLUME(0x02)，
 * 手机因此认为它不支持绝对音量：音量键只在手机侧衰减 PCM（幅度低了律动灯就灭），
 * 音箱等不到音量同步、播放瞬间把自己顶到最大。实测唯一可行解法是让双方都走绝对音量：
 * <ul>
 *   <li>native 侧：Magisk 模块 bt_absvol_persist 把 libbluetooth_qti.so 里对
 *       peer_features(0x201) 的校验分支打平（b.ne → NOP）；</li>
 *   <li>Java 侧：本模块把 DeviceDependentFeature 的特性位或上 0x02、把
 *       isAbsoluteVolumeSupportingDevice 置 true，并调用
 *       AudioManager.avrcpSupportsAbsoluteVolume(addr, true) 通知 AudioService。</li>
 * </ul>
 *
 * <p>做法与已验证的 Frida 脚本（scripts/frida/native_absvol_patch.py）完全一致：
 * 连接建立/重连后立即生效，之后每秒复查一次；蓝牙断连重连、SDP 重协商把 mFeatures
 * 写回 1 之后会自动补回，无需手动干预。
 *
 * <p>副作用提醒：与 native 补丁一致，对<b>所有</b>走 AVRCP 的设备生效（不区分 MAC）。
 */
public final class AbsVolHook implements IXposedHookLoadPackage {

    private static final String TAG = "BTAbsVolPersist";
    private static final String PKG_BLUETOOTH = "com.android.bluetooth";
    private static final String CLS_AVRCP = "com.android.bluetooth.avrcp.Avrcp_ext";

    /** BTRC_FEAT_ABSOLUTE_VOLUME，对应 Avrcp_ext 里的同名字段。 */
    private static final int BTRC_FEAT_ABSOLUTE_VOLUME = 0x02;
    /** AVRCP 音量中间值（0..0x7f 的 0x40），用于替换未初始化的 -1。 */
    private static final int AVRC_VOL_HALF = 0x40;
    /** 复查周期：与 Frida 版 1.5s 同量级，取 1s 让重连后的空窗更短。 */
    private static final long WATCHDOG_MS = 1000L;
    /** 构造后延迟多久开始第一次复查（等构造函数把字段初始化完）。 */
    private static final long FIRST_DELAY_MS = 600L;

    private static final Object LOCK = new Object();
    /** 已成功通知过 AudioService 的地址；值为 false 表示上次通知失败、需要重试。 */
    private static final Map<String, Boolean> sNotified = new HashMap<String, Boolean>();

    @Override
    public void handleLoadPackage(final XC_LoadPackage.LoadPackageParam lpparam) {
        if (!PKG_BLUETOOTH.equals(lpparam.packageName)) {
            return;
        }
        log("loaded: package=" + lpparam.packageName + " process=" + lpparam.processName);

        // 1) 构造时拿到 Avrcp_ext 实例，启动周期复查
        try {
            Class<?> avrcpClass = XposedHelpers.findClass(CLS_AVRCP, lpparam.classLoader);
            XposedBridge.hookAllConstructors(avrcpClass, new XC_MethodHook() {
                @Override
                protected void afterHookedMethod(final MethodHookParam param) {
                    final Object instance = param.thisObject;
                    log("Avrcp_ext constructed: " + instance);
                    final Handler handler = new Handler(Looper.getMainLooper());
                    handler.postDelayed(new Runnable() {
                        @Override
                        public void run() {
                            safeEnforce(instance, false, "init");
                            handler.postDelayed(new Runnable() {
                                @Override
                                public void run() {
                                    safeEnforce(instance, false, "init2");
                                    startWatchdog(instance, handler);
                                }
                            }, WATCHDOG_MS);
                        }
                    }, FIRST_DELAY_MS);
                }
            });
            log("hook Avrcp_ext constructors: OK");
        } catch (Throwable t) {
            log("hook constructors FAILED: " + t);
        }

        // 2) 系统自己调用 setAbsVolumeFlag（连接/断连/切换设备）后立刻补回
        try {
            XposedHelpers.findAndHookMethod(CLS_AVRCP, lpparam.classLoader, "setAbsVolumeFlag",
                    BluetoothDevice.class, new XC_MethodHook() {
                        @Override
                        protected void afterHookedMethod(MethodHookParam param) {
                            safeEnforce(param.thisObject, true, "setAbsVolumeFlag");
                        }
                    });
            log("hook setAbsVolumeFlag: OK");
        } catch (Throwable t) {
            log("hook setAbsVolumeFlag FAILED: " + t);
        }
    }

    private static void startWatchdog(final Object instance, final Handler handler) {
        handler.postDelayed(new Runnable() {
            @Override
            public void run() {
                safeEnforce(instance, false, "watchdog");
                handler.postDelayed(this, WATCHDOG_MS);
            }
        }, WATCHDOG_MS);
    }

    private static void safeEnforce(Object instance, boolean forceNotify, String why) {
        try {
            enforce(instance, forceNotify, why);
        } catch (Throwable t) {
            log("[" + why + "] enforce error: " + t);
        }
    }

    /**
     * 对一个 Avrcp_ext 实例的全部 DeviceDependentFeature 施加绝对音量强开。
     *
     * <p>字段/方法与 scripts/frida/native_absvol_patch.py 中 JS_APPLY 一一对应：
     * mFeatures |= 0x02、isAbsoluteVolumeSupportingDevice = true、
     * mInitialRemoteVolume/mRemoteVolume 为 -1 时补 0x40、
     * mAudioManager.avrcpSupportsAbsoluteVolume(addr, true)。
     */
    private static void enforce(Object avrcp, boolean forceNotify, String why) {
        if (avrcp == null) {
            return;
        }
        synchronized (LOCK) {
            Object arrObj = XposedHelpers.getObjectField(avrcp, "deviceFeatures");
            if (!(arrObj instanceof Object[])) {
                return;
            }
            Object[] features = (Object[]) arrObj;
            for (int i = 0; i < features.length; i++) {
                Object d = features[i];
                if (d == null) {
                    continue;
                }
                try {
                    enforceOne(avrcp, d, forceNotify, why, i);
                } catch (Throwable t) {
                    log("[" + why + "] slot " + i + " error: " + t);
                }
            }
        }
    }

    private static void enforceOne(Object avrcp, Object d, boolean forceNotify, String why, int slot) {
        Object dev = XposedHelpers.getObjectField(d, "mCurrentDevice");
        if (dev == null) {
            return; // 该槽位没有绑定设备
        }
        String addr = String.valueOf(XposedHelpers.callMethod(dev, "getAddress"));
        int mFeatures = XposedHelpers.getIntField(d, "mFeatures");
        boolean absVol = XposedHelpers.getBooleanField(d, "isAbsoluteVolumeSupportingDevice");
        int initVol = XposedHelpers.getIntField(d, "mInitialRemoteVolume");
        int remoteVol = XposedHelpers.getIntField(d, "mRemoteVolume");

        boolean changed = false;
        if ((mFeatures & BTRC_FEAT_ABSOLUTE_VOLUME) == 0) {
            int nv = mFeatures | BTRC_FEAT_ABSOLUTE_VOLUME;
            XposedHelpers.setIntField(d, "mFeatures", nv);
            log("[" + why + "] slot " + slot + " " + addr + " mFeatures " + mFeatures + " -> " + nv);
            changed = true;
        }
        if (!absVol) {
            XposedHelpers.setBooleanField(d, "isAbsoluteVolumeSupportingDevice", true);
            log("[" + why + "] slot " + slot + " " + addr + " isAbsoluteVolumeSupportingDevice false -> true");
            changed = true;
        }
        if (initVol == -1) {
            XposedHelpers.setIntField(d, "mInitialRemoteVolume", AVRC_VOL_HALF);
            changed = true;
        }
        if (remoteVol == -1) {
            XposedHelpers.setIntField(d, "mRemoteVolume", AVRC_VOL_HALF);
            changed = true;
        }

        Boolean notified = sNotified.get(addr);
        boolean needNotify = changed || forceNotify || notified == null || !notified.booleanValue();
        if (!needNotify) {
            return;
        }
        boolean ok = notifyAudioService(avrcp, addr, why);
        sNotified.put(addr, Boolean.valueOf(ok));
    }

    /**
     * 告知 AudioService：该地址走 AVRCP 绝对音量（AudioService 据此停止软件衰减 PCM、
     * 把音量键改成下发 AVRCP SET_ABSOLUTE_VOLUME）。
     *
     * <p>avrcpSupportsAbsoluteVolume 是 @hide 方法，只能反射调用——这里交给 LSPosed 的
     * XposedHelpers.callMethod，与 Frida 脚本里 o.mAudioManager.value.xxx 等价。
     */
    private static boolean notifyAudioService(Object avrcp, String addr, String why) {
        try {
            Object audioManager = XposedHelpers.getObjectField(avrcp, "mAudioManager");
            if (audioManager == null) {
                log("[" + why + "] mAudioManager is null, skip notify");
                return false;
            }
            XposedHelpers.callMethod(audioManager, "avrcpSupportsAbsoluteVolume", addr, Boolean.TRUE);
            log("[" + why + "] avrcpSupportsAbsoluteVolume(" + addr + ", true) OK");
            return true;
        } catch (Throwable t) {
            log("[" + why + "] avrcpSupportsAbsoluteVolume FAILED: " + t);
            return false;
        }
    }

    private static void log(String msg) {
        Log.i(TAG, msg);
        XposedBridge.log(TAG + ": " + msg);
    }
}
