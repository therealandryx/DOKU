package doku.telefono;

import android.app.Activity;
import android.content.*;
import android.graphics.Color;
import android.net.Uri;
import android.os.*;
import android.view.*;
import android.webkit.*;
import org.json.JSONObject;

/** Una finestra sola: la schermata è assets/index.html, il collegamento con DOKU è Filo. */
public class App extends Activity {
    static final String APK = "https://github.com/therealandryx/DOKU/raw/main/telefono/DOKU.apk";
    WebView web;
    Filo filo, abbina;
    SharedPreferences note;
    boolean davanti, pronta;

    @Override protected void onCreate(Bundle b) {
        super.onCreate(b);
        note = getSharedPreferences("doku", MODE_PRIVATE);
        getWindow().setStatusBarColor(Color.rgb(12, 18, 18)); getWindow().setNavigationBarColor(Color.rgb(12, 18, 18));
        web = new WebView(this);
        web.setBackgroundColor(Color.rgb(12, 18, 18)); web.setOverScrollMode(View.OVER_SCROLL_NEVER);
        WebSettings s = web.getSettings(); s.setJavaScriptEnabled(true); s.setAllowContentAccess(false); s.setTextZoom(100);
        web.addJavascriptInterface(new Ponte(), "ponte");
        web.setWebViewClient(new WebViewClient() {                    // qui dentro si vede solo la schermata dell'app
            @Override public boolean shouldOverrideUrlLoading(WebView w, WebResourceRequest r) { return true; }
        });
        android.widget.FrameLayout f = new android.widget.FrameLayout(this); f.setBackgroundColor(Color.rgb(12, 18, 18)); f.addView(web);
        f.setOnApplyWindowInsetsListener((v, i) -> { v.setPadding(i.getSystemWindowInsetLeft(), i.getSystemWindowInsetTop(), i.getSystemWindowInsetRight(), i.getSystemWindowInsetBottom()); return i.consumeSystemWindowInsets(); });
        setContentView(f);
        web.loadUrl("file:///android_asset/index.html");
    }
    @Override protected void onStart() { super.onStart(); davanti = true; if (pronta) collega(); }
    @Override protected void onStop() { super.onStop(); davanti = false; stacca(); }          // con l'app chiusa non resta niente acceso
    @Override public void onBackPressed() { web.evaluateJavascript("indietro()", v -> { if (!"true".equals(v)) finish(); }); }

    String sito() { return note.getString("sito", "https://ntfy.sh"); }
    void js(String f, Object... a) {
        StringBuilder s = new StringBuilder("window." + f + "&&" + f + "(");
        for (int i = 0; i < a.length; i++) s.append(i > 0 ? "," : "").append(a[i] instanceof String ? JSONObject.quote((String) a[i]) : a[i].toString());
        String t = s.append(")").toString(); web.post(() -> web.evaluateJavascript(t, null));
    }
    void collega() {
        stacca();
        String x = note.getString("segreto", ""); if (x.isEmpty() || !davanti) return;
        filo = new Filo(sito(), x, new Filo.Ascolta() {
            public void arriva(String via, String j) { js("arriva", via, j); }
            public void stato(String via, boolean si, String e) { js("statoFilo", via, si, e); }
        });
        filo.apriCasa(); filo.apriFuori();
    }
    void stacca() { if (filo != null) filo.ferma(); filo = null; if (abbina != null) abbina.ferma(); abbina = null; js("staccato"); }

    class Ponte {
        @JavascriptInterface public void pronto() { runOnUiThread(() -> { pronta = true; collega(); }); }      // la schermata è caricata: prima perderebbe gli avvisi
        @JavascriptInterface public boolean collegato() { return !note.getString("segreto", "").isEmpty(); }
        @JavascriptInterface public int versione() { try { return (int) getPackageManager().getPackageInfo(getPackageName(), 0).getLongVersionCode(); } catch (Exception e) { return 0; } }
        @JavascriptInterface public String indirizzi() { Filo f = filo; return f == null ? "[]" : f.indirizzi(); }
        @JavascriptInterface public String chi() {                    // un nome a caso per questo telefono: serve solo a contare i comandi
            String c = note.getString("chi", ""); if (c.isEmpty()) { c = UUID(); note.edit().putString("chi", c).apply(); } return c;
        }
        @JavascriptInterface public void manda(boolean casa, String j) { Filo f = filo; if (f != null) { if (casa) f.mandaCasa(j); else f.mandaFuori(j); } }
        @JavascriptInterface public void abbina(String codice) {
            Filo.nuovo(() -> {
                try {
                    if (abbina != null) abbina.ferma();
                    abbina = new Filo(sito(), Filo.daCodice(codice), new Filo.Ascolta() {
                        public void arriva(String via, String j) {
                            try {
                                String x = new JSONObject(j).getString("segreto"); if (!x.matches("[0-9a-f]{40}")) return;
                                note.edit().putString("segreto", x).apply(); runOnUiThread(() -> { js("abbinato"); collega(); });
                            } catch (Exception e) { }
                        }
                        public void stato(String via, boolean si, String e) { if (si) abbina.mandaFuori("{\"ciao\":1}"); else js("statoFilo", "abbina", false, e); }
                    });
                    abbina.apriFuori();
                } catch (Exception e) { js("statoFilo", "abbina", false, "rete"); }
            });
        }
        @JavascriptInterface public void smetti() { Filo a = abbina; abbina = null; if (a != null) a.ferma(); }
        @JavascriptInterface public void scollega() { note.edit().remove("segreto").apply(); runOnUiThread(App.this::stacca); }
        @JavascriptInterface public void scarica() { try { startActivity(new Intent(Intent.ACTION_VIEW, Uri.parse(APK))); } catch (Exception e) { } }
    }
    static String UUID() { return java.util.UUID.randomUUID().toString().substring(0, 8); }
}
