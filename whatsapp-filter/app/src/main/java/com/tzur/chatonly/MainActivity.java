package com.tzur.chatonly;

import android.app.Activity;
import android.content.ComponentName;
import android.content.Intent;
import android.graphics.Color;
import android.graphics.drawable.GradientDrawable;
import android.net.Uri;
import android.os.Build;
import android.os.Bundle;
import android.provider.Settings;
import android.text.TextUtils;
import android.view.Gravity;
import android.view.View;
import android.widget.Button;
import android.widget.LinearLayout;
import android.widget.ScrollView;
import android.widget.TextView;

/** One screen: shows whether the blocking is on, and how to turn it on. */
public class MainActivity extends Activity {

    private static final int GREEN = Color.rgb(37, 211, 102);
    private static final int DARK = Color.rgb(7, 94, 84);

    private TextView status;
    private TextView steps;
    private Button enableBtn;
    private Button whatsappBtn;

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        getWindow().getDecorView().setLayoutDirection(View.LAYOUT_DIRECTION_RTL);

        LinearLayout col = new LinearLayout(this);
        col.setOrientation(LinearLayout.VERTICAL);
        col.setLayoutDirection(View.LAYOUT_DIRECTION_RTL);
        int pad = dp(24);
        col.setPadding(pad, dp(48), pad, pad);

        TextView title = text("צ'אטים בלבד", 28, DARK, true);
        title.setGravity(Gravity.CENTER);
        col.addView(title);

        TextView sub = text("ווטסאפ רק עם שיחות של אחד על אחד.\nבלי סטטוסים, בלי ערוצים, בלי קהילות ובלי קבוצות.", 16, Color.DKGRAY, false);
        sub.setGravity(Gravity.CENTER);
        sub.setPadding(0, dp(8), 0, dp(24));
        col.addView(sub);

        status = text("", 20, Color.BLACK, true);
        status.setGravity(Gravity.CENTER);
        status.setPadding(dp(16), dp(16), dp(16), dp(16));
        col.addView(status);

        steps = text("", 16, Color.BLACK, false);
        steps.setPadding(0, dp(20), 0, dp(20));
        steps.setLineSpacing(0, 1.3f);
        col.addView(steps);

        enableBtn = button("פתיחת הגדרות הנגישות");
        enableBtn.setOnClickListener(v ->
                startActivity(new Intent(Settings.ACTION_ACCESSIBILITY_SETTINGS)));
        col.addView(enableBtn);

        Button appInfo = button("פרטי האפליקציה (להרשאה מוגבלת)");
        appInfo.setOnClickListener(v -> startActivity(new Intent(
                Settings.ACTION_APPLICATION_DETAILS_SETTINGS,
                Uri.parse("package:" + getPackageName()))));
        LinearLayout.LayoutParams lp = new LinearLayout.LayoutParams(
                LinearLayout.LayoutParams.MATCH_PARENT, LinearLayout.LayoutParams.WRAP_CONTENT);
        lp.topMargin = dp(12);
        appInfo.setLayoutParams(lp);
        col.addView(appInfo);

        whatsappBtn = button("פתיחת ווטסאפ");
        whatsappBtn.setLayoutParams(lp);
        whatsappBtn.setOnClickListener(v -> {
            Intent i = getPackageManager().getLaunchIntentForPackage("com.whatsapp");
            if (i == null) i = getPackageManager().getLaunchIntentForPackage("com.whatsapp.w4b");
            if (i != null) {
                startActivity(i);
            } else {
                android.widget.Toast.makeText(this, "ווטסאפ לא נמצא בטלפון", android.widget.Toast.LENGTH_LONG).show();
            }
        });
        col.addView(whatsappBtn);

        TextView help = text("לא עובד? פתח בווטסאפ את הלשונית שלא נחסמה (או את הקבוצה), חזור לכאן, לחץ על הכפתור למטה והדבק את הדוח בשיחה עם Claude. הדוח כולל רק את השורה העליונה ואת סרגל הלשוניות, בלי תוכן של הודעות.", 14, Color.DKGRAY, false);
        help.setPadding(0, dp(28), 0, dp(8));
        col.addView(help);

        Button report = button("העתקת דוח בדיקה");
        report.setBackground(rounded(Color.rgb(84, 101, 111)));
        report.setOnClickListener(v -> {
            android.content.ClipboardManager cm =
                    (android.content.ClipboardManager) getSystemService(CLIPBOARD_SERVICE);
            String r = "גרסה " + BuildConfigVersion() + "\n" + ChatOnlyService.report();
            cm.setPrimaryClip(android.content.ClipData.newPlainText("דוח", r));
            android.widget.Toast.makeText(this, "הדוח הועתק. הדבק אותו בשיחה.", android.widget.Toast.LENGTH_LONG).show();
        });
        col.addView(report);

        ScrollView scroll = new ScrollView(this);
        scroll.setBackgroundColor(Color.WHITE);
        scroll.addView(col);
        setContentView(scroll);
    }

    @Override
    protected void onResume() {
        super.onResume();
        boolean on = isServiceEnabled();
        GradientDrawable bg = new GradientDrawable();
        bg.setCornerRadius(dp(14));
        if (on && !ChatOnlyService.connected) {
            status.setText("⚠️ החסימה מופעלת בהגדרות אבל לא רצה");
            bg.setColor(Color.rgb(255, 243, 205));
            steps.setText("אנדרואיד עצר את השירות. כבה והדלק אותו שוב בהגדרות הנגישות, "
                    + "ובהגדרות הסוללה של \"צ'אטים בלבד\" בחר \"ללא הגבלה\".");
            enableBtn.setVisibility(View.VISIBLE);
        } else if (on) {
            status.setText("✅ החסימה פועלת");
            bg.setColor(Color.rgb(220, 248, 198));
            steps.setText("זהו, אפשר לסגור את האפליקציה.\n"
                    + "בווטסאפ, כשתיכנס לעדכונים, לקהילות או לקבוצה, תחזור מיד לצ'אטים.\n\n"
                    + "כדאי גם: בווטסאפ ← הגדרות ← פרטיות ← קבוצות ← \"אנשי הקשר שלי, למעט…\" ← לסמן את כולם. "
                    + "ככה אף אחד לא יוכל לצרף אותך לקבוצה.");
            enableBtn.setVisibility(View.GONE);
        } else {
            status.setText("⛔ החסימה כבויה");
            bg.setColor(Color.rgb(255, 228, 225));
            steps.setText("כדי להפעיל (פעם אחת בלבד):\n"
                    + "1. לחץ על \"פתיחת הגדרות הנגישות\".\n"
                    + "2. בחר \"אפליקציות שהורדו\" / \"שירותים מותקנים\" ← \"צ'אטים בלבד לווטסאפ\".\n"
                    + "3. הפעל ואשר.\n\n"
                    + "אם ההפעלה אפורה ומופיע \"הגדרה מוגבלת\":\n"
                    + "לחץ על \"פרטי האפליקציה\" ← שלוש הנקודות למעלה ← \"התר הגדרות מוגבלות\", ואז חזור לשלב 1.");
            enableBtn.setVisibility(View.VISIBLE);
        }
        status.setBackground(bg);
    }

    private String BuildConfigVersion() {
        try {
            return getPackageManager().getPackageInfo(getPackageName(), 0).versionName;
        } catch (Exception e) {
            return "?";
        }
    }

    private GradientDrawable rounded(int color) {
        GradientDrawable bg = new GradientDrawable();
        bg.setCornerRadius(dp(26));
        bg.setColor(color);
        return bg;
    }

    private boolean isServiceEnabled() {
        String enabled = Settings.Secure.getString(getContentResolver(),
                Settings.Secure.ENABLED_ACCESSIBILITY_SERVICES);
        if (enabled == null) return false;
        ComponentName me = new ComponentName(this, ChatOnlyService.class);
        TextUtils.SimpleStringSplitter split = new TextUtils.SimpleStringSplitter(':');
        split.setString(enabled);
        while (split.hasNext()) {
            ComponentName c = ComponentName.unflattenFromString(split.next());
            if (me.equals(c)) return true;
        }
        return false;
    }

    private TextView text(String s, int sp, int color, boolean bold) {
        TextView t = new TextView(this);
        t.setText(s);
        t.setTextSize(sp);
        t.setTextColor(color);
        t.setTextDirection(View.TEXT_DIRECTION_RTL);
        if (bold) t.setTypeface(null, android.graphics.Typeface.BOLD);
        return t;
    }

    private Button button(String s) {
        Button b = new Button(this);
        b.setText(s);
        b.setTextSize(17);
        b.setTextColor(Color.WHITE);
        b.setAllCaps(false);
        GradientDrawable bg = new GradientDrawable();
        bg.setCornerRadius(dp(26));
        bg.setColor(GREEN);
        b.setBackground(bg);
        b.setPadding(dp(16), dp(14), dp(16), dp(14));
        if (Build.VERSION.SDK_INT >= 21) b.setElevation(0);
        return b;
    }

    private int dp(int v) {
        return Math.round(v * getResources().getDisplayMetrics().density);
    }
}
