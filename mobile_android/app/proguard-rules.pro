# Keep JavaScriptInterface methods used by WebView
-keepattributes JavascriptInterface
-keepclassmembers class pe.tractocamiones.tractopulso.MainActivity$TractoAndroidBridge {
    public *;
}
