package io.github.arlilt.btabsvol;

import android.app.Notification;
import android.app.NotificationChannel;
import android.app.NotificationManager;
import android.app.PendingIntent;
import android.content.Context;
import android.content.Intent;
import android.net.Uri;
import android.os.Build;
import android.os.Handler;
import android.os.Looper;

import org.json.JSONObject;

import java.io.BufferedReader;
import java.io.File;
import java.io.InputStream;
import java.io.InputStreamReader;
import java.net.HttpURLConnection;
import java.net.URL;
import java.nio.charset.Charset;

import de.robv.android.xposed.IXposedHookLoadPackage;
import de.robv.android.xposed.callbacks.XC_LoadPackage;

/**
 * 轻量在线更新检查（兜底通道，与功能主 hook AbsVolHook 完全分离）。
 *
 * <p>仅作用于系统蓝牙进程：模块加载后延迟一次检查，之后每 6 小时复查。
 * 读取仓库 raw 上的 lsposed-update.json，与本地 assets/module_version 比较，
 * 发现更新则发一条系统通知，点击跳转到 Releases 页面由用户手动下载安装——
 * 不会静默下载、不会自动安装、不改动主 hook 的任何行为。
 *
 * <p>稳定性优先：本类每个入口都包裹 try-catch(Throwable)，任何网络异常、
 * 无网络、Context 取不到、JSON 异常都静默忽略，绝不影响蓝牙绝对音量功能。
 *
 * <p>关闭方式：在设备上创建空文件 /data/local/tmp/btabsvol_no_updatecheck
 * （如通过 root 文件管理器或 adb shell touch），重启蓝牙进程后即不再检查。
 */
public final class UpdateCheckHook implements IXposedHookLoadPackage {

    private static final String TARGET_PKG = "com.android.bluetooth";
    private static final String CHECK_URL =
            "https://raw.githubusercontent.com/Arilt/BT-absvol-rgbLight/main/lsposed-update.json";
    private static final String DISABLE_FLAG = "/data/local/tmp/btabsvol_no_updatecheck";
    private static final String CHANNEL_ID = "btabsvol_update";
    private static final int NOTIFICATION_ID = 20261216;
    private static final long FIRST_DELAY_MS = 15L * 1000L;
    private static final long INTERVAL_MS = 6L * 60L * 60L * 1000L;

    private static volatile boolean sStarted = false;

    @Override
    public void handleLoadPackage(final XC_LoadPackage.LoadPackageParam lpparam) {
        if (!TARGET_PKG.equals(lpparam.packageName)) {
            return;
        }
        if (sStarted) {
            return;
        }
        sStarted = true;
        try {
            final Context ctx = currentApplication();
            if (ctx == null) {
                return;
            }
            final Handler handler = new Handler(Looper.getMainLooper());
            handler.postDelayed(new Runnable() {
                @Override
                public void run() {
                    try {
                        checkOnce(ctx);
                    } catch (Throwable ignored) {
                        // 更新检查失败不影响任何功能
                    }
                    try {
                        handler.postDelayed(this, INTERVAL_MS);
                    } catch (Throwable ignored) {
                        // 忽略
                    }
                }
            }, FIRST_DELAY_MS);
        } catch (Throwable ignored) {
            // 忽略
        }
    }

    /** 反射拿当前进程的 Application Context（LSPosed/Xposed 下可用）。 */
    private static Context currentApplication() {
        try {
            Class<?> at = Class.forName("android.app.ActivityThread");
            Object app = at.getMethod("currentApplication").invoke(null);
            return (app instanceof Context) ? (Context) app : null;
        } catch (Throwable t) {
            return null;
        }
    }

    private static void checkOnce(final Context ctx) {
        if (new File(DISABLE_FLAG).exists()) {
            return;
        }
        int local = readLocalVersion(ctx);
        String[] remote = fetchRemote();
        if (local <= 0 || remote == null) {
            return;
        }
        int remoteCode;
        try {
            remoteCode = Integer.parseInt(remote[1]);
        } catch (Throwable t) {
            return;
        }
        if (remoteCode <= local) {
            return;
        }
        postNotification(ctx, remote[0], remoteCode, local, remote[3]);
    }

    /** 本地版本写在 assets/module_version，由构建脚本从 VERSION 注入。 */
    private static int readLocalVersion(Context ctx) {
        InputStream in = null;
        try {
            in = ctx.getAssets().open("module_version");
            BufferedReader r = new BufferedReader(new InputStreamReader(in, Charset.forName("UTF-8")));
            String line = r.readLine();
            return (line == null) ? -1 : Integer.parseInt(line.trim());
        } catch (Throwable t) {
            return -1;
        } finally {
            if (in != null) {
                try {
                    in.close();
                } catch (Throwable ignored) {
                    // 忽略
                }
            }
        }
    }

    /** 返回 {version, versionCode, apkUrl, releaseUrl}。 */
    private static String[] fetchRemote() {
        HttpURLConnection conn = null;
        try {
            URL url = new URL(CHECK_URL);
            conn = (HttpURLConnection) url.openConnection();
            conn.setConnectTimeout(8000);
            conn.setReadTimeout(8000);
            conn.setRequestMethod("GET");
            if (conn.getResponseCode() != HttpURLConnection.HTTP_OK) {
                return null;
            }
            InputStream in = conn.getInputStream();
            BufferedReader r = new BufferedReader(new InputStreamReader(in, Charset.forName("UTF-8")));
            StringBuilder sb = new StringBuilder();
            String line;
            while ((line = r.readLine()) != null) {
                sb.append(line);
            }
            JSONObject o = new JSONObject(sb.toString());
            return new String[]{
                    o.optString("version", ""),
                    String.valueOf(o.optInt("versionCode", 0)),
                    o.optString("apkUrl", ""),
                    o.optString("releaseUrl", "https://github.com/Arilt/BT-absvol-rgbLight/releases")
            };
        } catch (Throwable t) {
            return null;
        } finally {
            if (conn != null) {
                try {
                    conn.disconnect();
                } catch (Throwable ignored) {
                    // 忽略
                }
            }
        }
    }

    private static void postNotification(Context ctx, String version, int remoteCode,
                                         int localCode, String releaseUrl) {
        NotificationManager nm =
                (NotificationManager) ctx.getSystemService(Context.NOTIFICATION_SERVICE);
        if (nm == null) {
            return;
        }
        try {
            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
                NotificationChannel ch = new NotificationChannel(
                        CHANNEL_ID, "模块更新", NotificationManager.IMPORTANCE_LOW);
                nm.createNotificationChannel(ch);
            }
            Intent intent = new Intent(Intent.ACTION_VIEW, Uri.parse(releaseUrl));
            intent.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK);
            PendingIntent pi = PendingIntent.getActivity(
                    ctx, 0, intent, PendingIntent.FLAG_UPDATE_CURRENT);
            Notification.Builder builder;
            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
                builder = new Notification.Builder(ctx, CHANNEL_ID);
            } else {
                builder = new Notification.Builder(ctx);
            }
            builder.setSmallIcon(android.R.drawable.stat_sys_download_done)
                    .setContentTitle("蓝牙绝对音量模块有新版本")
                    .setContentText("已装 " + localCode + " · 最新 " + version + " (" + remoteCode + ")，点击查看")
                    .setContentIntent(pi)
                    .setAutoCancel(true);
            nm.notify(NOTIFICATION_ID, builder.build());
        } catch (Throwable ignored) {
            // 通知失败不影响任何功能
        }
    }
}
