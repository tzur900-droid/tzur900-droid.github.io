package com.tzur.chatonly;

import android.accessibilityservice.AccessibilityService;
import android.graphics.Rect;
import android.os.SystemClock;
import android.view.accessibility.AccessibilityEvent;
import android.view.accessibility.AccessibilityNodeInfo;

import java.text.SimpleDateFormat;
import java.util.ArrayDeque;
import java.util.ArrayList;
import java.util.Date;
import java.util.List;
import java.util.Locale;

/**
 * Keeps WhatsApp to one-on-one chats only.
 *
 * WhatsApp itself is not changed. This service looks at what WhatsApp shows,
 * and the moment one of the blocked parts is on screen (the Updates tab with
 * statuses and channels, the Communities tab, a status, a channel, or a group
 * chat) it presses Back, which in WhatsApp returns to the chats list.
 *
 * It also keeps a short report of what it saw (MainActivity can copy it),
 * so the detection can be fixed when WhatsApp changes.
 */
public class ChatOnlyService extends AccessibilityService {

    private static final String[] UPDATES_TAB = {"עדכונים", "Updates"};
    private static final String[] COMMUNITIES_TAB = {"קהילות", "Communities"};
    private static final String[] CHATS_TAB = {"צ'אטים", "צ׳אטים", "צאטים", "Chats"};


    /** WhatsApp screens (by class name) that may not be opened. */
    private static final String[] BLOCKED_SCREENS = {
            "status", "newsletter", "channel", "community", "group", "updates"
    };
    /** Always allowed, even if the name contains a blocked word. */
    private static final String[] ALLOWED_SCREENS = {
            "registration", "privacy", "settings", "blacklist", "blocklist", "exclude",
            "picker", "contact", "setting", "prefs"
    };

    /** Text in an open chat that means it is a group. */
    private static final String[] GROUP_HINTS = {
            "למידע על הקבוצה", "פרטי הקבוצה", "tap here for group info", "group info"
    };

    private static final long MIN_GAP_MS = 600;
    private static final int MAX_NODES = 2500;

    private long lastActionAt = 0;
    /** True while a settings / privacy / picker screen of WhatsApp is open: never block there. */
    private boolean onSettingsScreen = false;

    // ---- report (for fixing the detection) ----
    static volatile boolean connected = false;
    private static final ArrayDeque<String> log = new ArrayDeque<>();
    private static volatile String lastScreen = "";
    private long lastDumpAt = 0;
    private final android.os.Handler handler = new android.os.Handler(android.os.Looper.getMainLooper());
    private final Runnable settledDump = () -> {
        AccessibilityNodeInfo r = getRootInActiveWindow();
        if (r != null && r.getPackageName() != null
                && r.getPackageName().toString().startsWith("com.whatsapp")) {
            lastScreen = dump(collect(r));
        }
    };

    @Override
    protected void onServiceConnected() {
        super.onServiceConnected();
        connected = true;
        addLog("השירות התחבר");
    }

    @Override
    public boolean onUnbind(android.content.Intent intent) {
        connected = false;
        return super.onUnbind(intent);
    }

    @Override
    public void onAccessibilityEvent(AccessibilityEvent event) {
        if (event == null || event.getPackageName() == null) return;
        String pkg = event.getPackageName().toString();
        if (!pkg.startsWith("com.whatsapp")) return;

        if (event.getEventType() == AccessibilityEvent.TYPE_WINDOW_STATE_CHANGED
                && event.getClassName() != null) {
            String cls = event.getClassName().toString();
            addLog("מסך: " + cls);
            if (cls.startsWith("com.whatsapp")) onSettingsScreen = isAllowedScreen(cls);
            if (isBlockedScreen(cls)) {
                goBack("מסך חסום " + cls);
                return;
            }
        }

        AccessibilityNodeInfo root = getRootInActiveWindow();
        if (root == null || root.getPackageName() == null
                || !root.getPackageName().toString().startsWith("com.whatsapp")) return;

        List<AccessibilityNodeInfo> nodes = collect(root);

        // Keep a picture of the screen for the report: now and then, and once more
        // when the screen settles, so the report always shows the last screen.
        long now = SystemClock.uptimeMillis();
        if (now - lastDumpAt > 800) {
            lastDumpAt = now;
            lastScreen = dump(nodes);
        }
        handler.removeCallbacks(settledDump);
        handler.postDelayed(settledDump, 1000);

        String why = blockedReason(nodes);
        if (why == null) return;
        if (why.startsWith("לשונית") && tapChatsTab(nodes, why)) return;
        goBack(why);
    }

    // ---------- detection ----------

    private static boolean isAllowedScreen(String className) {
        String c = className.toLowerCase(Locale.ROOT);
        for (String ok : ALLOWED_SCREENS) if (c.contains(ok)) return true;
        return false;
    }

    private static boolean isBlockedScreen(String className) {
        if (!className.startsWith("com.whatsapp")) return false;
        String c = className.toLowerCase(Locale.ROOT);
        for (String ok : ALLOWED_SCREENS) if (c.contains(ok)) return false;
        for (String bad : BLOCKED_SCREENS) if (c.contains(bad)) return true;
        return false;
    }

    private String blockedReason(List<AccessibilityNodeInfo> nodes) {
        // The chats tab is the selected one: nothing to do (and Back here would close WhatsApp).
        boolean chatsSelected = false;
        for (AccessibilityNodeInfo n : nodes) {
            String t = exact(n);
            if (t != null && (in(t, CHATS_TAB) || startsWithAny(t, CHATS_TAB)) && isSelectedTab(n)) {
                chatsSelected = true;
                break;
            }
        }
        if (!chatsSelected && !onSettingsScreen) {
            String r = tabRules(nodes);
            if (r != null) return r;
        }
        // A channel opens in the same screen as a chat; it has its own parts.
        if (!onSettingsScreen && isChannelOpen(nodes)) return "ערוץ";
        // 3. An open group chat.
        if (!onSettingsScreen && isInConversation(nodes) && isGroupChat(nodes)) return "צ'אט קבוצתי";
        return null;
    }

    private static boolean isInConversation(List<AccessibilityNodeInfo> nodes) {
        for (AccessibilityNodeInfo n : nodes) {
            String id = n.getViewIdResourceName();
            if (id != null && (id.endsWith("/conversation_contact_name")
                    || id.endsWith("/conversation_contact_status")
                    || id.endsWith("/entry"))) return true;
        }
        return false;
    }

    /** View ids found only in a channel (seen in a report from WhatsApp). */
    private static final String[] CHANNEL_IDS = {
            "/follow_channel_button", "/newsletter_follow_privacy_banner",
            "/newsletter_banner_swap_slot"
    };

    private static boolean isChannelOpen(List<AccessibilityNodeInfo> nodes) {
        for (AccessibilityNodeInfo n : nodes) {
            String id = n.getViewIdResourceName();
            if (id == null) continue;
            for (String c : CHANNEL_IDS) if (id.endsWith(c)) return true;
            if (id.endsWith("/conversation_contact_status") && n.getText() != null) {
                String s = n.getText().toString().toLowerCase(Locale.ROOT);
                if (s.contains("עוקבים") || s.contains("followers") || s.contains("subscribers")) return true;
            }
        }
        return false;
    }

    private static boolean startsWithAny(String s, String[] arr) {
        for (String a : arr) if (s.startsWith(a + ",") || s.startsWith(a + " ")) return true;
        return false;
    }

    private String tabRules(List<AccessibilityNodeInfo> nodes) {
        // The tab bar item whose label is Updates / Communities is marked selected.
        for (AccessibilityNodeInfo n : nodes) {
            String label = tabLabel(n);
            if (label == null) continue;
            if (isSelectedTab(n)) return "לשונית נבחרת: " + label;
        }
        return null;
    }

    /** The node is one of the blocked tabs in the tab bar (by its text or description). */
    private static String tabLabel(AccessibilityNodeInfo n) {
        String t = exact(n);
        if (t != null && (in(t, UPDATES_TAB) || in(t, COMMUNITIES_TAB))) return t;
        String s = norm(n.getContentDescription());
        if (s != null) {
            for (String l : concat(UPDATES_TAB, COMMUNITIES_TAB)) {
                if (s.equals(l) || s.startsWith(l + ",") || s.startsWith(l + " ")) return l;
            }
        }
        return null;
    }

    private static boolean isSelectedTab(AccessibilityNodeInfo n) {
        AccessibilityNodeInfo cur = n;
        for (int i = 0; i < 4 && cur != null; i++) {
            if (cur.isSelected() || (cur.isCheckable() && cur.isChecked())) return true;
            CharSequence st = android.os.Build.VERSION.SDK_INT >= 30 ? cur.getStateDescription() : null;
            if (st != null) {
                String s = st.toString();
                if (s.contains("נבחר") || s.toLowerCase(Locale.ROOT).contains("selected")) {
                    if (!s.contains("לא נבחר") && !s.toLowerCase(Locale.ROOT).contains("not selected")) return true;
                }
            }
            cur = cur.getParent();
        }
        return false;
    }

    /**
     * In a group chat the line under the name lists the members ("את/ה, דני, יוסי")
     * or says "…למידע על הקבוצה". In a one-on-one chat it says "online" / "last seen…".
     */
    private static boolean isGroupChat(List<AccessibilityNodeInfo> nodes) {
        for (AccessibilityNodeInfo n : nodes) {
            String id = n.getViewIdResourceName();
            if (id == null || !id.endsWith("/conversation_contact_status")) continue;
            String s = norm(n.getText());
            if (s != null && isGroupSubtitle(s)) return true;
        }
        return false;
    }

    /** Words that appear under the name only in a one-on-one chat. */
    private static final String[] PRIVATE_SUBTITLE_WORDS = {
            "לאחרונה", "מחובר", "מקליד", "מקליט", "עסקי", "last seen", "online",
            "typing", "recording", "business"
    };

    /**
     * The line under the name at the top of an open chat.
     * One-on-one: "מחובר/ת", "נראה/תה לאחרונה: 23.11.2026, 10:00", "מקליד/ה…".
     * Group: the members ("את/ה, דני, יוסי") or "…למידע על הקבוצה".
     * Only this line is checked, never the messages.
     */
    static boolean isGroupSubtitle(String s) {
        String lower = s.toLowerCase(Locale.ROOT);
        for (String h : GROUP_HINTS) if (lower.contains(h.toLowerCase(Locale.ROOT))) return true;
        if (s.contains("קבוצה") || s.contains("קהילה") || lower.contains("group")
                || lower.contains("communit")) return true;
        for (String w : PRIVATE_SUBTITLE_WORDS) if (lower.contains(w)) return false;
        // A list of names: has a comma, and no digits (a date or an hour means "last seen").
        boolean comma = s.contains(",") || s.contains("،");
        boolean digits = s.matches(".*\\d.*");
        return comma && !digits;
    }

    // ---------- helpers ----------

    private static List<AccessibilityNodeInfo> collect(AccessibilityNodeInfo root) {
        List<AccessibilityNodeInfo> out = new ArrayList<>();
        ArrayDeque<AccessibilityNodeInfo> q = new ArrayDeque<>();
        q.add(root);
        while (!q.isEmpty() && out.size() < MAX_NODES) {
            AccessibilityNodeInfo n = q.poll();
            if (n == null) continue;
            out.add(n);
            for (int i = 0; i < n.getChildCount(); i++) {
                AccessibilityNodeInfo c = n.getChild(i);
                if (c != null) q.add(c);
            }
        }
        return out;
    }

    /** WhatsApp puts invisible direction marks (U+200F etc.) around its texts; remove them. */
    static String norm(CharSequence cs) {
        if (cs == null) return null;
        return cs.toString()
                .replaceAll("[\\u200B-\\u200F\\u202A-\\u202E\\u2066-\\u2069\\uFEFF]", "")
                .trim();
    }

    private static String exact(AccessibilityNodeInfo n) {
        if (!n.isVisibleToUser()) return null;
        String t = norm(n.getText());
        if (t != null && t.length() > 0) return t;
        String d = norm(n.getContentDescription());
        if (d != null && d.length() > 0) return d;
        return null;
    }

    private static boolean in(String s, String[] arr) {
        for (String a : arr) if (s.equals(a)) return true;
        return false;
    }

    private static String[] concat(String[] a, String[] b) {
        String[] r = new String[a.length + b.length];
        System.arraycopy(a, 0, r, 0, a.length);
        System.arraycopy(b, 0, r, a.length, b.length);
        return r;
    }

    private boolean tapChatsTab(List<AccessibilityNodeInfo> nodes, String why) {
        long now = SystemClock.uptimeMillis();
        if (now - lastActionAt < MIN_GAP_MS) return true;
        for (AccessibilityNodeInfo n : nodes) {
            String t = exact(n);
            if (t == null || !in(t, CHATS_TAB)) continue;
            AccessibilityNodeInfo cur = n;
            for (int i = 0; i < 5 && cur != null; i++) {
                if (cur.isClickable() && cur.performAction(AccessibilityNodeInfo.ACTION_CLICK)) {
                    lastActionAt = now;
                    addLog("חסימה: " + why + " (מעבר לצ'אטים)");
                    return true;
                }
                cur = cur.getParent();
            }
        }
        return false;
    }

    private void goBack(String why) {
        long now = SystemClock.uptimeMillis();
        if (now - lastActionAt < MIN_GAP_MS) return;
        lastActionAt = now;
        addLog("חסימה: " + why);
        performGlobalAction(GLOBAL_ACTION_BACK);
    }

    // ---------- report ----------

    private static void addLog(String line) {
        String time = new SimpleDateFormat("HH:mm:ss", Locale.ROOT).format(new Date());
        synchronized (log) {
            log.addLast(time + " " + line);
            while (log.size() > 40) log.removeFirst();
        }
    }

    /** Only the top bar and the bottom tab bar, with short texts: no chat contents. */
    private String dump(List<AccessibilityNodeInfo> nodes) {
        int h = getResources().getDisplayMetrics().heightPixels;
        StringBuilder sb = new StringBuilder();
        Rect r = new Rect();
        int count = 0;
        for (AccessibilityNodeInfo n : nodes) {
            n.getBoundsInScreen(r);
            boolean edge = r.top < h * 0.2 || r.bottom > h * 0.8;
            String id = n.getViewIdResourceName();
            CharSequence t = n.getText();
            CharSequence d = n.getContentDescription();
            if (!edge) continue;
            if (t == null && d == null && id == null) continue;
            sb.append(cls(n));
            if (id != null) sb.append(" id=").append(id.replace("com.whatsapp:id/", ""));
            if (t != null) sb.append(" t=\"").append(cut(t)).append('"');
            if (d != null) sb.append(" d=\"").append(cut(d)).append('"');
            if (n.isSelected()) sb.append(" SELECTED");
            if (n.isChecked()) sb.append(" CHECKED");
            CharSequence st = android.os.Build.VERSION.SDK_INT >= 30 ? n.getStateDescription() : null;
            if (st != null) sb.append(" state=\"").append(cut(st)).append('"');
            sb.append('\n');
            if (++count > 120) break;
        }
        return sb.toString();
    }

    private static String cls(AccessibilityNodeInfo n) {
        CharSequence c = n.getClassName();
        if (c == null) return "?";
        String s = c.toString();
        int dot = s.lastIndexOf('.');
        return dot >= 0 ? s.substring(dot + 1) : s;
    }

    private static String cut(CharSequence cs) {
        String s = cs.toString().replace('\n', ' ');
        return s.length() > 30 ? s.substring(0, 30) + "…" : s;
    }

    static String report() {
        StringBuilder sb = new StringBuilder();
        sb.append("שירות מחובר: ").append(connected ? "כן" : "לא").append('\n');
        sb.append("--- יומן ---\n");
        synchronized (log) {
            for (String l : log) sb.append(l).append('\n');
        }
        sb.append("--- מסך אחרון בווטסאפ ---\n").append(lastScreen);
        return sb.toString();
    }

    @Override
    public void onInterrupt() {
    }
}
