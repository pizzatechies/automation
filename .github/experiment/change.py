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
    swap("src/main/java/com/pizzatechnologies/boma/MainActivity.java",
         ("    private WebView web;\n", "    private Page web;\n"),
         ("web = new WebView(this);", "web = new Page(this);"),
         ("    private final class Pages extends WebViewClient {\n", """    private static final class Page extends WebView {
        private boolean ready;
        Page(android.content.Context context) { super(context); }
        @Override
        public android.view.accessibility.AccessibilityNodeProvider getAccessibilityNodeProvider() {
  return ready ? super.getAccessibilityNodeProvider() : null;
        }
        void ready(boolean now) {
  ready = now;
  sendAccessibilityEvent(android.view.accessibility.AccessibilityEvent.TYPE_WINDOW_CONTENT_CHANGED);
        }
    }

    private final class Pages extends WebViewClient {
        @Override
        public void onPageStarted(WebView view, String url, android.graphics.Bitmap icon) { web.ready(false); }

"""),
         ("            if (opening == null || !url.startsWith(opening + \"/\")) return;\n",
          "            web.ready(true);\n            if (opening == null || !url.startsWith(opening + \"/\")) return;\n"))
