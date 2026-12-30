import sys
def swap(path, *pairs):
    text = open(path).read()
    for old, new in pairs:
        assert text.count(old) == 1, old
        text = text.replace(old, new)
    open(path, "w").write(text)
if sys.argv[1] == "reader":
    swap("reader/src/main/java/com/pizzatechnologies/boma/reader/Reader.java",
         ("if (Build.VERSION.SDK_INT >= 34) eyes.clearCache();", """if (Build.VERSION.SDK_INT >= 34) eyes.clearCache();
          if (caller.getInputStream().read() == 'b') {
              caller.getOutputStream().write(buttons(eyes).getBytes(StandardCharsets.UTF_8));
              continue;
          }"""),
         ("    private static String words(", """    private AccessibilityNodeInfo page(AccessibilityNodeInfo node) {
        if (node == null) return null;
        for (AccessibilityNodeInfo.AccessibilityAction can : node.getActionList())
  if (can.getId() == AccessibilityNodeInfo.ACTION_NEXT_HTML_ELEMENT) return node;
        for (int i = 0; i < node.getChildCount(); i++) {
  AccessibilityNodeInfo found = page(node.getChild(i));
  if (found != null) return found;
        }
        return null;
    }

    private String buttons(UiAutomation eyes) {
        StringBuilder said = new StringBuilder("asked for the next control: ");
        AccessibilityNodeInfo at = page(eyes.getRootInActiveWindow());
        Bundle what = new Bundle();
        what.putString(AccessibilityNodeInfo.ACTION_ARGUMENT_HTML_ELEMENT_STRING, "CONTROL");
        for (int i = 0; at != null && i < 4; i++) {
  boolean moved = at.performAction(AccessibilityNodeInfo.ACTION_NEXT_HTML_ELEMENT, what);
  android.os.SystemClock.sleep(500);
  AccessibilityNodeInfo now = eyes.findFocus(AccessibilityNodeInfo.FOCUS_ACCESSIBILITY);
  said.append(moved).append(' ').append(now == null ? "nowhere" : now.getClassName() + " '" + now.getText() + "'").append("; ");
  if (now != null) at = now;
        }
        return said.toString();
    }

    private static String words("""))
else:
    # A bare app with two plain pages and ordinary links between them. Nothing of Boma's is in it.
    import os
    os.makedirs("../build/plain", exist_ok=True)
    page = "<!doctype html><meta name=viewport content='width=device-width'><title>Plain</title><h1>Plain</h1><p>{}</p><form><label for=a>Words</label><input id=a><button type=button>Go</button></form><p><a href={}.html>{}</a></p><p>The end</p>"
    open("../build/plain/a.html", "w").write(page.format("Don't have Boma at home yet?", "b", "Try the practice house"))
    open("../build/plain/b.html", "w").write(page.format("Unlock the front door", "a", "Connect your home"))
    open("src/main/java/com/pizzatechnologies/boma/MainActivity.java", "w").write("""package com.pizzatechnologies.boma;

import android.app.Activity;
import android.os.Bundle;
import android.webkit.WebView;
import android.webkit.WebViewClient;

public final class MainActivity extends Activity {
    @Override
    protected void onCreate(Bundle state) {
        super.onCreate(state);
        WebView web = new WebView(this);
        web.getSettings().setAllowFileAccess(true);
        web.setWebViewClient(new WebViewClient());
        web.setFitsSystemWindows(true);
        setContentView(web);
        web.loadUrl("file:///android_asset/plain/a.html");
    }
}
""")
