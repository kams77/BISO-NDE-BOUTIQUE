# Garder les méthodes appelées depuis la page LivBNB (window.LivBNBNative)
-keepclassmembers class cd.bisondeboutique.livbnb.NativeBridge {
    @android.webkit.JavascriptInterface <methods>;
}
