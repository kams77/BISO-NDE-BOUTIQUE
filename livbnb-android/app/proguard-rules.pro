# Garder les méthodes appelées depuis la page LivBNB (window.LivBNBNative) et leur annotation,
# que le WebView vérifie avant de les exposer à la page
-keepattributes *Annotation*
-keepclassmembers class cd.bisondeboutique.livbnb.NativeBridge {
    @android.webkit.JavascriptInterface <methods>;
}
