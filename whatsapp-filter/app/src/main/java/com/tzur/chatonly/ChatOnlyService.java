package com.tzur.chatonly;

import android.accessibilityservice.AccessibilityService;
import android.os.SystemClock;
import android.view.accessibility.AccessibilityEvent;
import android.view.accessibility.AccessibilityNodeInfo;

import java.util.List;
import java.util.Locale;

/**
 * Keeps WhatsApp to one-on-one chats only.
 *
 * WhatsApp itself is not changed. This service watches what WhatsApp shows,
 * and the moment one of the blocked parts opens (the Updates tab with statuses
 * and channels, the Communities tab, a status, a channel, or a group chat)
 * it goes straight back to the chats list.
 */
public class ChatOnlyService extends AccessibilityService {

    /** Bottom tabs that may not be opened (Hebrew and English). */
    private static final String[] BLOCKED_TABS = {"עדכונים", "Updates", "קהילות", "Communities"};

    /** The chats tab, to go back to. */
    private static final String[] CHATS_TAB = {"צ'אטים", "צ׳אטים", "צאטים", "Chats"};

    /** WhatsApp screens (by class name) that may not be opened. */
    private static final String[] BLOCKED_SCREENS = {
            "status", "newsletter", "channel", "community", "group", "updates"
    };

    /** Screens that are always allowed, even if their name contains a blocked word:
     *  registration, and the privacy settings (where "who can add me to groups" is set). */
    private static final String[] ALLOWED_SCREENS = {"registration", "privacy", "settings"};

    /** The subtitle under the name at the top of an open chat. */
    private static final String[] SUBTITLE_IDS = {
            "com.whatsapp:id/conversation_contact_status",
            "com.whatsapp.w4b:id/conversation_contact_status"
    };

    private static final long MIN_GAP_MS = 700;
    private long lastActionAt = 0;

    @Override
    public void onAccessibilityEvent(AccessibilityEvent event) {
        if (event == null || event.getPackageName() == null) return;
        String pkg = event.getPackageName().toString();
        if (!pkg.startsWith("com.whatsapp")) return;

        if (event.getEventType() == AccessibilityEvent.TYPE_WINDOW_STATE_CHANGED
                && event.getClassName() != null
                && isBlockedScreen(event.getClassName().toString())) {
            goBack();
            return;
        }

        AccessibilityNodeInfo root = getRootInActiveWindow();
        if (root == null) return;
        if (root.getPackageName() == null || !root.getPackageName().toString().startsWith("com.whatsapp")) return;

        if (blockedTabSelected(root)) {
            AccessibilityNodeInfo chats = findTab(root, CHATS_TAB);
            if (chats != null && clickNode(chats)) {
                lastActionAt = SystemClock.uptimeMillis();
            } else {
                goBack();
            }
            return;
        }

        if (isGroupChatOpen(root)) {
            goBack();
        }
    }

    private static boolean isBlockedScreen(String className) {
        if (!className.startsWith("com.whatsapp")) return false;
        String c = className.toLowerCase(Locale.ROOT);
        for (String ok : ALLOWED_SCREENS) if (c.contains(ok)) return false;
        for (String bad : BLOCKED_SCREENS) if (c.contains(bad)) return true;
        return false;
    }

    /** True when the Updates or Communities tab is the selected tab. */
    private boolean blockedTabSelected(AccessibilityNodeInfo root) {
        for (String label : BLOCKED_TABS) {
            List<AccessibilityNodeInfo> found = root.findAccessibilityNodeInfosByText(label);
            if (found == null) continue;
            for (AccessibilityNodeInfo n : found) {
                if (isTabLabel(n, label) && selectedSelfOrParent(n)) return true;
            }
        }
        return false;
    }

    private AccessibilityNodeInfo findTab(AccessibilityNodeInfo root, String[] labels) {
        for (String label : labels) {
            List<AccessibilityNodeInfo> found = root.findAccessibilityNodeInfosByText(label);
            if (found == null) continue;
            for (AccessibilityNodeInfo n : found) {
                if (isTabLabel(n, label)) return n;
            }
        }
        return null;
    }

    /** The node is the tab itself, not a chat message that happens to contain the word. */
    private static boolean isTabLabel(AccessibilityNodeInfo n, String label) {
        CharSequence text = n.getText();
        if (text != null && text.toString().trim().equals(label)) return true;
        CharSequence desc = n.getContentDescription();
        if (desc != null) {
            String d = desc.toString().trim();
            return d.equals(label) || d.startsWith(label + ",") || d.startsWith(label + " ");
        }
        return false;
    }

    private static boolean selectedSelfOrParent(AccessibilityNodeInfo n) {
        AccessibilityNodeInfo cur = n;
        for (int i = 0; i < 4 && cur != null; i++) {
            if (cur.isSelected()) return true;
            cur = cur.getParent();
        }
        return false;
    }

    private static boolean clickNode(AccessibilityNodeInfo n) {
        AccessibilityNodeInfo cur = n;
        for (int i = 0; i < 5 && cur != null; i++) {
            if (cur.isClickable()) return cur.performAction(AccessibilityNodeInfo.ACTION_CLICK);
            cur = cur.getParent();
        }
        return false;
    }

    /**
     * In a group chat the subtitle under the name lists the members
     * ("את/ה, דני, יוסי") or says "group" ("…למידע על הקבוצה").
     * In a one-on-one chat it says "online" / "last seen…" / "typing…".
     */
    private static boolean isGroupChatOpen(AccessibilityNodeInfo root) {
        for (String id : SUBTITLE_IDS) {
            List<AccessibilityNodeInfo> found = root.findAccessibilityNodeInfosByViewId(id);
            if (found == null) continue;
            for (AccessibilityNodeInfo n : found) {
                CharSequence t = n.getText();
                if (t == null) continue;
                String s = t.toString();
                String lower = s.toLowerCase(Locale.ROOT);
                if (s.contains(",") || s.contains("،") || s.contains("קבוצה")
                        || lower.contains("group") || s.contains("קהילה")
                        || lower.contains("communit")) {
                    return true;
                }
            }
        }
        return false;
    }

    private void goBack() {
        long now = SystemClock.uptimeMillis();
        if (now - lastActionAt < MIN_GAP_MS) return;
        lastActionAt = now;
        performGlobalAction(GLOBAL_ACTION_BACK);
    }

    @Override
    public void onInterrupt() {
    }
}
