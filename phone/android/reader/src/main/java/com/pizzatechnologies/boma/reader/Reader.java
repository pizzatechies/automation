package com.pizzatechnologies.boma.reader;

import android.accessibilityservice.AccessibilityServiceInfo;
import android.app.Instrumentation;
import android.app.UiAutomation;
import android.graphics.Rect;
import android.net.LocalServerSocket;
import android.net.LocalSocket;
import android.os.Build;
import android.os.Bundle;
import android.view.accessibility.AccessibilityNodeInfo;
import java.io.IOException;
import java.nio.charset.StandardCharsets;
import org.json.JSONArray;
import org.json.JSONException;
import org.json.JSONObject;

/**
 * Tells the trial what is on the screen, the way a screen reader sees it: it stays on the whole time. Android's own
 * "uiautomator dump" turns screen reader support on and off at every look, which no real screen reader does.
 */
public class Reader extends Instrumentation {
    @Override
    public void onCreate(Bundle arguments) {
        super.onCreate(arguments);
        start();
    }

    @Override
    public void onStart() {
        UiAutomation eyes = getUiAutomation();
        AccessibilityServiceInfo info = eyes.getServiceInfo();
        info.flags |= AccessibilityServiceInfo.FLAG_INCLUDE_NOT_IMPORTANT_VIEWS;
        eyes.setServiceInfo(info);
        try (LocalServerSocket door = new LocalServerSocket("boma-reader")) {
            while (true) {
                try (LocalSocket caller = door.accept()) {
                    if (Build.VERSION.SDK_INT >= 34) eyes.clearCache();
                    JSONArray seen = new JSONArray();
                    AccessibilityNodeInfo top = eyes.getRootInActiveWindow();
                    if (top != null) {
                        Rect whole = new Rect();
                        top.getBoundsInScreen(whole);
                        list(top, whole, seen);
                    }
                    caller.getOutputStream().write(seen.toString().getBytes(StandardCharsets.UTF_8));
                }
            }
        } catch (IOException | JSONException problem) {
            throw new IllegalStateException(problem);
        }
    }

    private void list(AccessibilityNodeInfo node, Rect whole, JSONArray seen) throws JSONException {
        Rect place = new Rect();
        node.getBoundsInScreen(place);
        if (!place.intersect(whole)) place.setEmpty();
        seen.put(new JSONObject()
                .put("text", words(node.getText()))
                .put("content-desc", words(node.getContentDescription()))
                .put("class", words(node.getClassName()))
                .put("package", words(node.getPackageName()))
                .put("bounds", place.toShortString()));
        for (int i = 0; i < node.getChildCount(); i++) {
            AccessibilityNodeInfo child = node.getChild(i);
            if (child != null && child.isVisibleToUser()) list(child, whole, seen);
        }
    }

    private static String words(CharSequence text) {
        return text == null ? "" : text.toString();
    }
}
