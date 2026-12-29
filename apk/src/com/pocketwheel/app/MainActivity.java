package com.pocketwheel.app;

import android.app.Activity;
import android.app.AlertDialog;
import android.content.Context;
import android.content.Intent;
import android.graphics.Bitmap;
import android.graphics.Canvas;
import android.view.PixelCopy;
import android.content.SharedPreferences;
import android.content.pm.ActivityInfo;
import android.hardware.Sensor;
import android.hardware.SensorEvent;
import android.hardware.SensorEventListener;
import android.hardware.SensorManager;
import android.net.Uri;
import android.net.http.SslError;
import android.os.Build;
import android.os.Bundle;
import android.os.Handler;
import android.os.Looper;
import android.util.Log;
import android.view.MotionEvent;
import android.view.View;
import android.view.Window;
import android.view.WindowInsets;
import android.view.WindowInsetsController;
import android.view.WindowManager;
import android.webkit.JavascriptInterface;
import android.webkit.SslErrorHandler;
import android.webkit.WebChromeClient;
import android.webkit.WebResourceError;
import android.webkit.WebResourceRequest;
import android.webkit.WebSettings;
import android.webkit.WebView;
import android.webkit.WebViewClient;
import android.webkit.ValueCallback;
import android.widget.Toast;

import org.json.JSONArray;
import org.json.JSONObject;

import java.net.DatagramPacket;
import java.net.DatagramSocket;
import java.net.InetAddress;
import java.net.InterfaceAddress;
import java.net.NetworkInterface;
import java.io.ByteArrayOutputStream;
import java.net.SocketTimeoutException;
import java.nio.charset.StandardCharsets;
import java.util.ArrayList;
import java.util.Collections;
import java.util.HashSet;
import java.util.List;
import java.util.Locale;
import java.util.Set;

/**
 * Crystal Wheel 掌舵 · 手机端
 * WebView 全屏容器：加载电脑端下发的控制页面（横向锁定、沉浸式全屏、常亮）。
 * 首次使用显示配对页（assets/setup.html）：局域网 UDP 自动搜索电脑，输入配对码后记住，
 * 以后打开 App 直接进入驾驶界面。
 */
public class MainActivity extends Activity {
    private static final String TAG = "CrystalWheel";
    private static final int DISCOVERY_PORT = 47777;
    private static final String PROBE = "CRYSTALWHEEL_DISCOVER";
    // 兼容旧版电脑端的发现探测（仅用于协议过渡，界面不再显示旧名称）
    private static final String PROBE_OLD = "PHONEWHEEL_DISCOVER";
    private static final String PROBE_LEGACY = "POCKETWHEEL_DISCOVER";
    private static final String SETUP_URL = "file:///android_asset/setup.html";
    private static final int DEFAULT_PORT = 8443;

    private WebView web;
    private SharedPreferences prefs;
    private boolean onSetup = true;
    private boolean usbMode = false;
    private boolean autoRetried = false;
    private boolean altTried = false;
    private float nativeTouchX = 0f, nativeTouchY = 0f;
    private long nativeScrollAt = 0L;
    private int nativeScrollAcc = 0;
    private boolean destroyed = false;
    private AlertDialog errorDialog = null;
    private Runnable altTimeout = null;
    private List<String> lastDiscoveredAlts = new ArrayList<>();
    private ValueCallback<Uri[]> fileChooserCallback = null;
    private static final int REQ_FILE_CHOOSER = 7301;

    // 陀螺仪兜底：WebView 若没有派发 deviceorientation 事件，直接读取系统旋转矢量传感器
    private SensorManager sensorMgr;
    private Sensor rotationSensor;
    private SensorEventListener sensorListener;
    private boolean sensorWanted = false;
    private boolean sensorRegistered = false;

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        prefs = getSharedPreferences("pw", MODE_PRIVATE);

        Window win = getWindow();
        win.addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON);
        win.setStatusBarColor(0x00000000);
        win.setNavigationBarColor(0x00000000);
        if (Build.VERSION.SDK_INT >= 28) {
            WindowManager.LayoutParams lp = win.getAttributes();
            lp.layoutInDisplayCutoutMode = WindowManager.LayoutParams.LAYOUT_IN_DISPLAY_CUTOUT_MODE_SHORT_EDGES;
            win.setAttributes(lp);
        }

        web = new WebView(this);
        web.setBackgroundColor(0xFF0A0E13);
        web.setOverScrollMode(View.OVER_SCROLL_NEVER);
        web.setVerticalScrollBarEnabled(false);
        web.setHorizontalScrollBarEnabled(false);
        setContentView(web);

        WebSettings s = web.getSettings();
        s.setJavaScriptEnabled(true);
        s.setDomStorageEnabled(true);
        s.setDatabaseEnabled(true);
        s.setAllowFileAccess(true);
        s.setMediaPlaybackRequiresUserGesture(false);
        s.setSupportZoom(false);
        s.setBuiltInZoomControls(false);
        s.setDisplayZoomControls(false);
        s.setUseWideViewPort(true);
        s.setLoadWithOverviewMode(true);
        // 电脑端 exe 每次都会下发最新网页；禁用 WebView 磁盘缓存，
        // 避免不同品牌 WebView 缓存策略不一致导致别人手机还跑着旧界面
        s.setCacheMode(WebSettings.LOAD_NO_CACHE);
        s.setTextZoom(100);

        web.setOverScrollMode(View.OVER_SCROLL_NEVER);
        // MIUI /  HyperOS 等定制 WebView 会把嵌套滚动交给父容器拦截，导致设置页内
        // overflow-y:auto 区域无法滚动。关闭 WebView 的嵌套滚动参与，避免被系统吞手势。
        if (Build.VERSION.SDK_INT >= 21) web.setNestedScrollingEnabled(false);
        // 终极兜底：部分定制内核连 touchmove 都不派发给 DOM（网页端正常、APK 滑不动）。
        // 这里只「观察」原生触摸，不拦截任何事件；若页面 JS 没收到 touchmove，
        // 则由原生按竖向位移调用 window.__pwNativeScroll 补滚，JS 自行接管时自动关闭该通道。
        web.setOnTouchListener((v, ev) -> {
            try {
                int a = ev.getActionMasked();
                if (a == MotionEvent.ACTION_DOWN) {
                    nativeTouchX = ev.getX(); nativeTouchY = ev.getY();
                    nativeScrollAcc = 0; nativeScrollAt = 0;
                } else if (a == MotionEvent.ACTION_MOVE && !onSetup) {
                    float dx = ev.getX() - nativeTouchX;
                    float dy = ev.getY() - nativeTouchY;
                    nativeTouchX = ev.getX(); nativeTouchY = ev.getY();
                    if (Math.abs(dy) >= 1 && Math.abs(dy) > Math.abs(dx)) {
                        nativeScrollAcc += (int) -dy;
                        long now = System.currentTimeMillis();
                        if (nativeScrollAcc != 0 && now - nativeScrollAt >= 16) {
                            final int delta = nativeScrollAcc;
                            nativeScrollAcc = 0; nativeScrollAt = now;
                            web.evaluateJavascript(
                                    "window.__pwNativeScroll&&window.__pwNativeScroll(" + delta + ")", null);
                        }
                    }
                }
            } catch (Exception ignored) {
            }
            return false;
        });
        web.addJavascriptInterface(new Bridge(), "PW");
        web.setWebChromeClient(new WebChromeClient() {
            @Override
            public boolean onShowFileChooser(WebView view, ValueCallback<Uri[]> callback, FileChooserParams params) {
                // 设置页「选择背景图片」需要原生文件选择器；旧实现仅 new WebChromeClient() 在 APK 内点不动
                if (fileChooserCallback != null) {
                    try { fileChooserCallback.onReceiveValue(null); } catch (Exception ignored) {}
                    fileChooserCallback = null;
                }
                fileChooserCallback = callback;
                try {
                    Intent intent = params.createIntent();
                    startActivityForResult(intent, REQ_FILE_CHOOSER);
                    return true;
                } catch (Exception e) {
                    fileChooserCallback = null;
                    Log.w(TAG, "file chooser failed: " + e);
                    return false;
                }
            }
        });
        web.setWebViewClient(new WebViewClient() {
            @Override
            public void onPageFinished(WebView view, String url) {
                onSetup = url != null && url.startsWith("file:///android_asset/");
                if (!onSetup) {
                    // 标记原生 APK 环境：MIUI 等定制 WebView 的嵌套滚动与浏览器不同，
                    // 页面据此启用 JS 透明滚动接管，彻底避免设置页滑不动
                    view.evaluateJavascript(
                            "window.__PW_APK__=true;document.body&&document.body.classList.add('pw-apk')", null);
                }
                if (!onSetup && altTimeout != null) {
                    web.removeCallbacks(altTimeout);
                    altTimeout = null;
                    autoRetried = false;
                    altTried = false;
                    lastDiscoveredAlts = new ArrayList<>();
                }
            }

            @Override
            public void onReceivedSslError(WebView view, SslErrorHandler handler, SslError error) {
                // 电脑端使用本地自签证书：仅对本机/局域网地址放行，其余域名一律拒绝
                String host = "";
                try {
                    host = Uri.parse(error.getUrl()).getHost();
                } catch (Exception ignored) {
                }
                if (isAllowedHost(host)) {
                    handler.proceed();
                } else {
                    handler.cancel();
                }
            }

            @Override
            public void onReceivedError(WebView view, WebResourceRequest request, WebResourceError error) {
                if (Build.VERSION.SDK_INT >= 23 && request != null && request.isForMainFrame()) {
                    handleMainFrameError();
                }
            }

            @SuppressWarnings("deprecation")
            @Override
            public void onReceivedError(WebView view, int errorCode, String description, String failingUrl) {
                if (Build.VERSION.SDK_INT < 23) handleMainFrameError();
            }
        });

        openSavedOrSetup();
    }

    /* ---------------- 连接流程 ---------------- */

    private String savedUrl() {
        String code = prefs.getString("code", "");
        String ip = prefs.getString("ip", "");
        int port = prefs.getInt("port", DEFAULT_PORT);
        if (code.isEmpty() || ip.isEmpty() || port <= 0 || port > 65535) return null;
        return "https://" + ip + ":" + port + "/?p=" + code;
    }

    private void openSavedOrSetup() {
        String url = savedUrl();
        if (url == null) {
            loadSetup();
        } else {
            onSetup = false;
            autoRetried = false;
            altTried = false;
            web.loadUrl(url);
        }
    }

    private void loadSetup() {
        onSetup = true;
        web.loadUrl(SETUP_URL);
    }

    private void handleMainFrameError() {
        if (onSetup || isFinishing() || destroyed) return;
        // 多网卡 / VPN / 加速器电脑可能广播了虚拟网卡 IP：先轮换同电脑的备选局域网地址
        if (!altTried) {
            altTried = true;
            List<String> alts = savedAltIps();
            if (!alts.isEmpty()) {
                tryAltIps(alts, 0);
                return;
            }
        }
        rediscoverOrFail();
    }

    private void rediscoverOrFail() {
        if (autoRetried) {
            showErrorDialog();
            return;
        }
        // 电脑 IP 可能变了或端口被占用换了端口：自动在局域网重新搜索一次
        autoRetried = true;
        runDiscovery(new DiscoverCb() {
            @Override
            public void onResult(List<JSONObject> list) {
                JSONObject pick = pickServer(list);
                if (pick != null) {
                    prefs.edit()
                            .putString("ip", pick.optString("ip", prefs.getString("ip", "")))
                            .putInt("port", pick.optInt("https_port", DEFAULT_PORT))
                            .putString("alt_ips", pick.optString("alt_ips", "[]"))
                            .apply();
                    String url = savedUrl();
                    if (url != null) {
                        onSetup = false;
                        web.loadUrl(url);
                        return;
                    }
                }
                showErrorDialog();
            }
        });
    }

    private void tryAltIps(final List<String> alts, final int idx) {
        if (destroyed || isFinishing() || onSetup) return;
        if (idx >= alts.size()) {
            rediscoverOrFail();
            return;
        }
        final String ip = alts.get(idx);
        prefs.edit().putString("ip", ip).apply();
        String url = savedUrl();
        if (url == null) {
            tryAltIps(alts, idx + 1);
            return;
        }
        if (altTimeout != null) web.removeCallbacks(altTimeout);
        altTimeout = () -> {
            altTimeout = null;
            tryAltIps(alts, idx + 1);
        };
        web.postDelayed(altTimeout, 1800);
        onSetup = false;
        web.loadUrl(url);
    }

    private List<String> savedAltIps() {
        List<String> out = new ArrayList<>();
        String saved = prefs.getString("ip", "");
        try {
            JSONArray arr = new JSONArray(prefs.getString("alt_ips", "[]"));
            for (int i = 0; i < arr.length(); i++) {
                String ip = arr.optString(i, "").trim();
                if (!ip.isEmpty() && !ip.equals(saved) && isPrivateHost(ip) && !out.contains(ip)) {
                    out.add(ip);
                }
            }
        } catch (Exception ignored) {
        }
        return out;
    }

    private boolean isAllowedHost(String host) {
        if (host == null || host.isEmpty()) return false;
        if (isPrivateHost(host) || host.equals(prefs.getString("ip", ""))) return true;
        return savedAltIps().contains(host);
    }

    private void showErrorDialog() {
        if (destroyed || isFinishing() || isDestroyed()) return;
        if (errorDialog != null && errorDialog.isShowing()) return;
        errorDialog = new AlertDialog.Builder(this)
                .setTitle("连接不上电脑")
                .setMessage("请确认：\n· 电脑端 CrystalWheel.exe 已启动\n· Wi-Fi 方式：手机和电脑在同一个 Wi-Fi\n· USB 数据线方式：插好数据线，手机开「USB 网络共享」，或电脑端点「一键建立 USB 直连」并填入 127.0.0.1\n· Windows 防火墙已允许 Crystal Wheel 访问专用网络")
                .setPositiveButton("重试", (d, w) -> openSavedOrSetup())
                .setNeutralButton("重新配对", (d, w) -> {
                    prefs.edit().remove("code").remove("ip").remove("alt_ips").apply();
                    loadSetup();
                })
                .setNegativeButton("退出", (d, w) -> finish())
                .setCancelable(false)
                .setOnDismissListener(d -> errorDialog = null)
                .show();
    }

    private static boolean isPrivateHost(String host) {
        if (host == null) return false;
        if (host.equals("localhost") || host.equals("127.0.0.1")) return true;
        // 手机热点 / AP 直连时 Windows 可能分配 169.254.x.x 链路本地地址
        if (host.startsWith("192.168.") || host.startsWith("10.") || host.startsWith("169.254.")) return true;
        if (host.startsWith("172.")) {
            String[] p = host.split("\\.");
            if (p.length == 4) {
                try {
                    int b = Integer.parseInt(p[1]);
                    return b >= 16 && b <= 31;
                } catch (NumberFormatException ignored) {
                }
            }
        }
        return false;
    }

    private static String[] parseAddr(String raw) {
        String s = raw == null ? "" : raw.trim();
        if (s.startsWith("http://")) s = s.substring(7);
        if (s.startsWith("https://")) s = s.substring(8);
        int slash = s.indexOf('/');
        if (slash >= 0) s = s.substring(0, slash);
        String host = s;
        String port = String.valueOf(DEFAULT_PORT);
        int c = s.lastIndexOf(':');
        if (c > 0 && c < s.length() - 1) {
            host = s.substring(0, c);
            port = s.substring(c + 1);
        }
        return new String[]{host.trim(), port.trim()};
    }

    private JSONObject pickServer(List<JSONObject> list) {
        if (list == null || list.isEmpty()) return null;
        // USB 数据线模式：优先使用 USB 网络共享网卡地址，避免误选 Wi-Fi 地址
        if (usbMode) {
            for (JSONObject o : list) {
                JSONArray usb = o.optJSONArray("usb_ips");
                if (usb != null && usb.length() > 0) {
                    try {
                        JSONObject copy = new JSONObject(o.toString());
                        copy.put("ip", usb.optString(0));
                        return copy;
                    } catch (Exception ignored) {
                    }
                }
            }
        }
        String saved = prefs.getString("ip", "");
        for (JSONObject o : list) {
            if (saved != null && !saved.isEmpty() && saved.equals(o.optString("ip"))) return o;
        }
        return list.get(0);
    }

    /* ---------------- 局域网自动发现（UDP 广播） ---------------- */

    private interface DiscoverCb {
        void onResult(List<JSONObject> list);
    }

    private void runDiscovery(final DiscoverCb cb) {
        new Thread(() -> {
            List<JSONObject> out = new ArrayList<>();
            Set<String> seen = new HashSet<>();
            DatagramSocket sock = null;
            try {
                sock = new DatagramSocket();
                sock.setBroadcast(true);
                sock.setSoTimeout(250);
                byte[][] probes = new byte[][] {
                        PROBE.getBytes(StandardCharsets.UTF_8),
                        PROBE_OLD.getBytes(StandardCharsets.UTF_8),
                        PROBE_LEGACY.getBytes(StandardCharsets.UTF_8)
                };

                Set<String> targets = new HashSet<>();
                targets.add("255.255.255.255");
                try {
                    for (NetworkInterface ni : Collections.list(NetworkInterface.getNetworkInterfaces())) {
                        if (!ni.isUp() || ni.isLoopback()) continue;
                        for (InterfaceAddress ia : ni.getInterfaceAddresses()) {
                            if (ia.getBroadcast() != null) targets.add(ia.getBroadcast().getHostAddress());
                        }
                    }
                } catch (Exception ignored) {
                }

                for (int round = 0; round < 2; round++) {
                    for (byte[] probe : probes) {
                        for (String t : targets) {
                            try {
                                sock.send(new DatagramPacket(probe, probe.length,
                                        InetAddress.getByName(t), DISCOVERY_PORT));
                            } catch (Exception ignored) {
                            }
                        }
                    }
                }

                long end = System.currentTimeMillis() + 1600;
                byte[] buf = new byte[1024];
                while (System.currentTimeMillis() < end) {
                    try {
                        DatagramPacket r = new DatagramPacket(buf, buf.length);
                        sock.receive(r);
                        String txt = new String(r.getData(), r.getOffset(), r.getLength(), StandardCharsets.UTF_8);
                        JSONObject o = new JSONObject(txt);
                        String appId = o.optString("app");
                        if (!"Crystal Wheel".equals(appId) && !"CrystalWheel".equals(appId)
                                && !"Phonewheel".equals(appId) && !"PocketWheel".equals(appId)) continue;
                        String ip = o.optString("ip", "");
                        if (ip.isEmpty()) ip = r.getAddress().getHostAddress();
                        int port = o.optInt("https_port", DEFAULT_PORT);
                        String key = ip + ":" + port;
                        if (!seen.add(key)) continue;
                        JSONObject c = new JSONObject();
                        c.put("name", o.optString("name", "电脑"));
                        c.put("ip", ip);
                        c.put("https_port", port);
                        JSONArray alts = o.optJSONArray("alt_ips");
                        if (alts != null) c.put("alt_ips", alts);
                JSONArray usb = o.optJSONArray("usb_ips");
                if (usb != null) c.put("usb_ips", usb);
                String pair = o.optString("pair", "");
                if (!pair.isEmpty()) c.put("pair", pair);
                out.add(c);
                    } catch (SocketTimeoutException te) {
                        // 继续等到超时截止
                    } catch (Exception e) {
                        Log.w(TAG, "bad discovery packet", e);
                    }
                }
            } catch (Exception e) {
                Log.w(TAG, "discovery failed", e);
            } finally {
                if (sock != null) sock.close();
            }
            final List<JSONObject> res = out;
            runOnUiThread(() -> {
                lastDiscoveredAlts = new ArrayList<>();
                String saved = prefs.getString("ip", "");
                for (JSONObject c : res) {
                    if (!saved.isEmpty() && saved.equals(c.optString("ip", ""))) {
                        JSONArray alts = c.optJSONArray("alt_ips");
                        if (alts != null) {
                            for (int i = 0; i < alts.length(); i++) {
                                String x = alts.optString(i, "");
                                if (!x.isEmpty() && isPrivateHost(x) && !lastDiscoveredAlts.contains(x)) {
                                    lastDiscoveredAlts.add(x);
                                }
                            }
                        }
                        break;
                    }
                }
                cb.onResult(res);
            });
        }, "pw-discover").start();
    }

    /* ---------------- 原生陀螺仪：旋转矢量四元数 → 绕屏幕法线的相对转角 ----------------
     * 不用磁力计/指南针方位角（alpha）：手机静止时也会被环境磁场带得乱跳。
     * 改用 TYPE_GAME_ROTATION_VECTOR（陀螺仪+重力）得到姿态四元数，相对校准姿态 qCal 做
     * q_rel = conj(qCal) * q，取绕机身 Z 轴（屏幕法线）的扭转角作为转向角，
     * 取绕机身 Y 轴（长边）的扭转角作为倾斜模式的倾角。静止时读数稳定在 0° 附近。
     */

    private final float[] qCal = new float[4];    // 校准姿态四元数 [w,x,y,z]
    private final float[] lastQ = new float[4];   // 最近一帧姿态
    private final float[] tmpQ = new float[4];
    private boolean haveCal = false;
    private boolean haveLast = false;
    private final Object qLock = new Object();

    private void startNativeSensor() {
        if (sensorMgr == null) sensorMgr = (SensorManager) getSystemService(SENSOR_SERVICE);
        if (sensorMgr == null || sensorRegistered) return;
        if (rotationSensor == null) {
            rotationSensor = sensorMgr.getDefaultSensor(Sensor.TYPE_GAME_ROTATION_VECTOR);
            if (rotationSensor == null) rotationSensor = sensorMgr.getDefaultSensor(Sensor.TYPE_ROTATION_VECTOR);
        }
        if (rotationSensor == null) {
            Log.w(TAG, "no rotation sensor on this device");
            runOnUiThread(() -> {
                WebView w = web;
                if (w != null) {
                    w.evaluateJavascript("window.__pwNatUnavailable&&window.__pwNatUnavailable()", null);
                }
            });
            return;
        }
        if (sensorListener == null) {
            sensorListener = new SensorEventListener() {
                @Override
                public void onSensorChanged(SensorEvent e) {
                    WebView w = web;
                    if (w == null) return;
                    try {
                        SensorManager.getQuaternionFromVector(tmpQ, e.values); // [w, x, y, z]
                        float qw = tmpQ[0], qx = tmpQ[1], qy = tmpQ[2], qz = tmpQ[3];
                        float steerDeg;
                        float tiltDeg;
                        float axDeg, ayDeg;
                        float worldYawDeg;
                        synchronized (qLock) {
                            if (!haveCal) {
                                qCal[0] = qw; qCal[1] = qx; qCal[2] = qy; qCal[3] = qz;
                                haveCal = true;
                            }
                            lastQ[0] = qw; lastQ[1] = qx; lastQ[2] = qy; lastQ[3] = qz;
                            haveLast = true;
                            // conj(qCal) = [cw, -cx, -cy, -cz]
                            float cw = qCal[0], cx = -qCal[1], cy = -qCal[2], cz = -qCal[3];
                            float rw = cw * qw - cx * qx - cy * qy - cz * qz;
                            float rx = cw * qx + cx * qw + cy * qz - cz * qy;
                            float ry = cw * qy - cx * qz + cy * qw + cz * qx;
                            float rz = cw * qz + cx * qy - cy * qx + cz * qw;
                            if (rw < 0) { rw = -rw; rx = -rx; ry = -ry; rz = -rz; }
                            // 注意：该值从屏幕正面看逆时针（向左打）为正；
                            // 页面端 __pwNatSteer 会取反为「右正左负」再显示/下发
                            steerDeg = (float) Math.toDegrees(2.0 * Math.atan2(rz, rw));
                            tiltDeg = (float) Math.toDegrees(2.0 * Math.atan2(ry, rw));
                            // 绕设备 X / Y 轴的相对姿态角（度），供页面端按屏幕方向换算为视野俯仰 / 偏航
                            axDeg = (float) Math.toDegrees(2.0 * Math.atan2(rx, rw));
                            ayDeg = (float) Math.toDegrees(2.0 * Math.atan2(ry, rw));
                            // 相对校准姿态的「世界水平转角」：绕世界竖直轴俯视顺时针（手机往右转）为正，
                            // 与屏幕方向 0°/90°/180°/270° 完全无关，彻底避免横屏翻转导致转向反号
                            float yawNow = (float) Math.toDegrees(Math.atan2(
                                    2.0f * (qw * qz + qx * qy),
                                    1.0f - 2.0f * (qy * qy + qz * qz)));
                            float cw0 = qCal[0], cx0 = qCal[1], cy0 = qCal[2], cz0 = qCal[3];
                            float yawCal = (float) Math.toDegrees(Math.atan2(
                                    2.0f * (cw0 * cz0 + cx0 * cy0),
                                    1.0f - 2.0f * (cy0 * cy0 + cz0 * cz0)));
                            worldYawDeg = -wrap180(yawNow - yawCal);
                        }
                        w.evaluateJavascript(String.format(Locale.US,
                                "window.__pwNatSteer&&window.__pwNatSteer(%.2f,%.2f);" +
                                "window.__pwNatOrient&&window.__pwNatOrient(%.2f,%.2f,%.2f)",
                                steerDeg, tiltDeg, axDeg, ayDeg, worldYawDeg), null);
                    } catch (Exception ignored) {
                    }
                }

                @Override
                public void onAccuracyChanged(Sensor sensor, int accuracy) {
                }
            };
        }
        sensorRegistered = sensorMgr.registerListener(sensorListener, rotationSensor, SensorManager.SENSOR_DELAY_GAME);
        Log.i(TAG, "native steering sensor registered=" + sensorRegistered);
    }

    private void stopNativeSensor() {
        if (sensorMgr != null && sensorListener != null && sensorRegistered) {
            try {
                sensorMgr.unregisterListener(sensorListener);
            } catch (Exception ignored) {
            }
        }
        sensorRegistered = false;
    }

    private static float wrap180(float d) {
        float r = (d + 180f) % 360f;
        if (r < 0) r += 360f;
        return r - 180f;
    }

    /** 回正校准：把当前姿态设为 0°，之后相对它计算转角。 */
    private void calibrateNativeSensor() {
        synchronized (qLock) {
            if (haveLast) {
                System.arraycopy(lastQ, 0, qCal, 0, 4);
                haveCal = true;
            } else {
                haveCal = false; // 还没有数据：下一帧到达时以当时姿态为基准
            }
        }
    }

    /* ---------------- JS 桥 ---------------- */

    private class Bridge {
        @JavascriptInterface
        public void discover() {
            runOnUiThread(() -> runDiscovery(list -> dispatchDiscovered(list)));
        }

        @JavascriptInterface
        public void usbMode(final boolean on) {
            usbMode = on;
        }

        @JavascriptInterface
        public String savedCode() {
            return prefs.getString("code", "");
        }

        /** 读取手机剪贴板文本（配对页「一键填入配对码」用：可粘贴从电脑端复制的配对码）。 */
        @JavascriptInterface
        public String clipboardText() {
            try {
                android.content.ClipboardManager cm =
                        (android.content.ClipboardManager) getSystemService(CLIPBOARD_SERVICE);
                if (cm != null && cm.hasPrimaryClip()) {
                    android.content.ClipData clip = cm.getPrimaryClip();
                    if (clip != null && clip.getItemCount() > 0) {
                        CharSequence cs = clip.getItemAt(0).coerceToText(MainActivity.this);
                        return cs == null ? "" : cs.toString();
                    }
                }
            } catch (Exception ignored) {
            }
            return "";
        }

        /** 从驾驶页切换到 USB 数据线配对：保留配对码，回到配对页并默认 USB 模式。 */
        @JavascriptInterface
        public void usbSetup() {
            runOnUiThread(() -> {
                usbMode = true;
                prefs.edit().remove("ip").remove("alt_ips").apply();
                autoRetried = false;
                altTried = false;
                lastDiscoveredAlts = new ArrayList<>();
                loadSetup();
            });
        }

        @JavascriptInterface
        public void startSensor() {
            runOnUiThread(() -> {
                sensorWanted = true;
                startNativeSensor();
            });
        }

        @JavascriptInterface
        public void stopSensor() {
            runOnUiThread(() -> {
                sensorWanted = false;
                stopNativeSensor();
            });
        }

        @JavascriptInterface
        public void calibrate() {
            calibrateNativeSensor();
        }

        /** 陀螺仪转向时固定当前横屏朝向，避免倾斜转向触发系统 0°/180° 自动翻转 */
        @JavascriptInterface
        public void lockOrientation(final boolean lock) {
            runOnUiThread(() -> {
                try {
                    if (lock) {
                        // 显式固定正向/反向横屏，比 SCREEN_ORIENTATION_LOCKED 在部分国产 ROM 上更可靠
                        int rot = getWindowManager().getDefaultDisplay().getRotation();
                        setRequestedOrientation((rot >= 2)
                                ? ActivityInfo.SCREEN_ORIENTATION_REVERSE_LANDSCAPE
                                : ActivityInfo.SCREEN_ORIENTATION_LANDSCAPE);
                    } else {
                        setRequestedOrientation(ActivityInfo.SCREEN_ORIENTATION_SENSOR_LANDSCAPE);
                    }
                } catch (Exception ignored) {
                }
            });
        }

        @JavascriptInterface
        public void connect(final String addr, final String code) {
            final String rawAddr = addr == null ? "" : addr.trim();
            final String c = code == null ? "" : code.trim().toUpperCase();
            runOnUiThread(() -> {
                String[] hp = parseAddr(rawAddr);
                String host = hp[0];
                int port = -1;
                try {
                    port = Integer.parseInt(hp[1]);
                } catch (NumberFormatException ignored) {
                }
                String err = null;
                if (host.isEmpty() || !host.matches("[A-Za-z0-9._\\-]+")) {
                    err = "请填写电脑地址，例如 192.168.31.94:8443";
                } else if (port <= 0 || port > 65535) {
                    err = "端口号不正确";
                } else if (!c.matches("[A-Z0-9]{4,12}")) {
                    err = "配对码是 4~12 位字母或数字";
                }
                if (err != null) {
                    jsError(err);
                    return;
                }
                JSONArray alts = new JSONArray();
                for (String x : lastDiscoveredAlts) {
                    if (!x.equals(host)) alts.put(x);
                }
                prefs.edit().putString("ip", host).putInt("port", port).putString("code", c)
                        .putString("alt_ips", alts.toString()).apply();
                autoRetried = false;
                altTried = false;
                onSetup = false;
                web.loadUrl("https://" + host + ":" + port + "/?p=" + c);
            });
        }

        @JavascriptInterface
        public boolean tutorialSeen() {
            return prefs.getBoolean("tutorial_seen", false);
        }

        @JavascriptInterface
        public void markTutorialSeen() {
            prefs.edit().putBoolean("tutorial_seen", true).apply();
        }

        @JavascriptInterface
        public void reset() {
            runOnUiThread(() -> {
                prefs.edit().remove("code").remove("ip").remove("alt_ips").apply();
                autoRetried = false;
                altTried = false;
                lastDiscoveredAlts = new ArrayList<>();
                loadSetup();
            });
        }

        @JavascriptInterface
        public void toast(final String msg) {
            runOnUiThread(() -> {
                if (msg != null) Toast.makeText(MainActivity.this, msg, Toast.LENGTH_SHORT).show();
            });
        }

        @JavascriptInterface
        public String sensorInfo() {
            try {
                JSONObject o = new JSONObject();
                o.put("nativeBridge", true);
                o.put("android", Build.VERSION.RELEASE);
                o.put("sdk", Build.VERSION.SDK_INT);
                o.put("sensorRegistered", sensorRegistered);
                o.put("sensorWanted", sensorWanted);
                o.put("sensorName", rotationSensor != null ? rotationSensor.getName() : "none");
                o.put("sensorType", rotationSensor != null ? rotationSensor.getType() : -1);
                o.put("sensorVendor", rotationSensor != null ? rotationSensor.getVendor() : "");
                return o.toString();
            } catch (Exception e) {
                return "{}";
            }
        }

        @JavascriptInterface
        public void captureScreen(final String callback) {
            runOnUiThread(() -> {
                try {
                    final int w = web.getWidth(), h = web.getHeight();
                    if (w <= 0 || h <= 0) { jsCaptureResult(callback, ""); return; }
                    final Bitmap bmp = Bitmap.createBitmap(w, h, Bitmap.Config.ARGB_8888);
                    if (Build.VERSION.SDK_INT >= 26) {
                        PixelCopy.request(getWindow(), bmp, result -> {
                            jsCaptureResult(callback, result == PixelCopy.SUCCESS ? encodePng(bmp) : "");
                        }, new Handler(Looper.getMainLooper()));
                    } else {
                        @SuppressWarnings("deprecation")
                        android.graphics.Picture pic = web.capturePicture();
                        pic.draw(new Canvas(bmp));
                        jsCaptureResult(callback, encodePng(bmp));
                    }
                } catch (Exception e) {
                    jsCaptureResult(callback, "");
                }
            });
        }
    }

    private static String encodePng(Bitmap bmp) {
        try {
            ByteArrayOutputStream out = new ByteArrayOutputStream();
            bmp.compress(Bitmap.CompressFormat.PNG, 80, out);
            return "data:image/png;base64," + android.util.Base64.encodeToString(out.toByteArray(), android.util.Base64.NO_WRAP);
        } catch (Exception e) {
            return "";
        }
    }

    private void jsCaptureResult(String callback, String data) {
        try {
            if (callback != null && !callback.isEmpty()) {
                final String js = callback + "(" + JSONObject.quote(data) + ")";
                web.evaluateJavascript(js, null);
            }
        } catch (Exception e) {
            Log.w(TAG, "captureScreen callback failed: " + e);
        }
    }

    private void dispatchDiscovered(List<JSONObject> list) {
        JSONArray arr = new JSONArray();
        for (JSONObject o : list) arr.put(o);
        final String js = "window.onPwDiscovered&&window.onPwDiscovered(" + arr.toString() + ")";
        runOnUiThread(() -> web.evaluateJavascript(js, null));
    }

    private void jsError(String msg) {
        final String js = "window.onPwError&&window.onPwError(" + JSONObject.quote(msg) + ")";
        web.evaluateJavascript(js, null);
    }

    /* ---------------- 全屏与生命周期 ---------------- */

    @SuppressWarnings("deprecation")
    private void applyFullscreen() {
        Window w = getWindow();
        if (Build.VERSION.SDK_INT >= 30) {
            w.setDecorFitsSystemWindows(false);
            WindowInsetsController c = w.getInsetsController();
            if (c != null) {
                c.hide(WindowInsets.Type.systemBars());
                c.setSystemBarsBehavior(WindowInsetsController.BEHAVIOR_SHOW_TRANSIENT_BARS_BY_SWIPE);
            }
        } else {
            View d = w.getDecorView();
            d.setSystemUiVisibility(View.SYSTEM_UI_FLAG_LAYOUT_STABLE
                    | View.SYSTEM_UI_FLAG_LAYOUT_HIDE_NAVIGATION
                    | View.SYSTEM_UI_FLAG_LAYOUT_FULLSCREEN
                    | View.SYSTEM_UI_FLAG_HIDE_NAVIGATION
                    | View.SYSTEM_UI_FLAG_FULLSCREEN
                    | View.SYSTEM_UI_FLAG_IMMERSIVE_STICKY);
        }
    }

    @Override
    public void onWindowFocusChanged(boolean hasFocus) {
        super.onWindowFocusChanged(hasFocus);
        if (hasFocus) applyFullscreen();
    }

    @Override
    protected void onResume() {
        super.onResume();
        if (web != null) web.onResume();
        if (sensorWanted) {
            // 休眠 / 切后台回来后手机姿态可能已变化，丢弃旧校准基准并让网页清零平滑量，
            // 下一帧传感器数据自动成为新零点，避免陀螺仪突然偏转
            synchronized (qLock) { haveCal = false; }
            startNativeSensor();
            if (web != null) {
                web.evaluateJavascript("window.__pwNatResume&&window.__pwNatResume()", null);
            }
        }
        applyFullscreen();
    }

    @Override
    protected void onActivityResult(int requestCode, int resultCode, Intent data) {
        if (requestCode == REQ_FILE_CHOOSER) {
            if (fileChooserCallback != null) {
                Uri[] result = null;
                if (resultCode == Activity.RESULT_OK && data != null) {
                    if (data.getClipData() != null) {
                        int n = data.getClipData().getItemCount();
                        result = new Uri[n];
                        for (int i = 0; i < n; i++) result[i] = data.getClipData().getItemAt(i).getUri();
                    } else if (data.getData() != null) {
                        result = new Uri[]{data.getData()};
                    }
                }
                try { fileChooserCallback.onReceiveValue(result); } catch (Exception ignored) {}
                fileChooserCallback = null;
            }
            return;
        }
        super.onActivityResult(requestCode, resultCode, data);
    }

    @Override
    protected void onPause() {
        stopNativeSensor();
        if (web != null) web.onPause();
        super.onPause();
    }

    @Override
    protected void onDestroy() {
        destroyed = true;
        if (altTimeout != null && web != null) web.removeCallbacks(altTimeout);
        altTimeout = null;
        if (errorDialog != null && errorDialog.isShowing()) {
            try { errorDialog.dismiss(); } catch (Exception ignored) {}
        }
        errorDialog = null;
        sensorWanted = false;
        stopNativeSensor();
        if (web != null) {
            try {
                web.loadUrl("about:blank");
                web.destroy();
            } catch (Exception ignored) {
            }
        }
        super.onDestroy();
    }

    @Override
    public void onBackPressed() {
        // 驾驶中误触返回不让连接断开：直接退到后台；配对页按返回则退出
        if (onSetup) {
            super.onBackPressed();
        } else {
            moveTaskToBack(true);
        }
    }
}
