import android.graphics.*;
import android.view.Surface;
import android.view.SurfaceControl;
import java.io.*;
import java.util.*;

/** Disegna le info di CS2 sopra al video, sullo schermo del dissipatore. Lo lancia DOKU via adb e vive solo finché DOKU resta collegato:
 *  non installa niente. Riceve una riga per volta: "C" + sei caselle divise da \t, ognuna etichetta \u001f barra \u001f RRGGBBtesto [\u001f RRGGBBtesto...];
 *  "P" = sono ancora qui; "V" = togli il quadratino di prova. */
public class Info {
    static final int LARGO = 700, ALTO = 1080, SEGNO = 24;
    static final Map<Character, Path> FORME = new HashMap<>();
    static final Map<Character, Float> PASSO = new HashMap<>();

    static class Casella { String nome = "", tutto = ""; int barra = -1; String[] pezzi = {}; long cambiata = -9999; }
    static final Casella[] c = new Casella[6];
    static boolean segno = true, nuovo = true;
    static long sentito;
    // Tenuti qui e non dentro a main: lì, dopo l'ultimo uso, Android li considera buttati e alla prima pulizia della memoria
    // cancella i riquadri. Le scritte sparivano a metà partita, col programmino ancora vivo (28/12/2026).
    static final SurfaceControl[] sc = new SurfaceControl[2];
    static final Surface[] su = new Surface[2];

    static void lettere() {
        for (String r : Lettere.TUTTE) {
            String[] p = r.split(" ");
            char k = (char) Integer.parseInt(p[0]);
            PASSO.put(k, Integer.parseInt(p[1]) / 1000f);
            Path f = new Path();
            f.setFillType(Path.FillType.WINDING);
            for (int i = 2; i < p.length; ) {
                float[] n = new float[4];
                char o = p[i].charAt(0);
                int q = o == 'Z' ? 0 : o == 'Q' ? 4 : 2;
                for (int j = 0; j < q; j++) n[j] = Integer.parseInt(p[i + 1 + j]) / 1000f;
                if (o == 'M') f.moveTo(n[0], n[1]);
                else if (o == 'L') f.lineTo(n[0], n[1]);
                else if (o == 'Q') f.quadTo(n[0], n[1], n[2], n[3]);
                else f.close();
                i += 1 + q;
            }
            FORME.put(k, f);
        }
    }

    static float lungo(String s) {
        float x = 0;
        for (char k : s.toCharArray()) x += PASSO.containsKey(k) ? PASSO.get(k) : 0.3f;
        return x;
    }

    static Path scritta(String s, float x, float y, float alto) {
        Path tutto = new Path();
        Matrix m = new Matrix();
        for (char k : s.toCharArray()) {
            Path f = FORME.get(k);
            if (f != null) {
                m.setScale(alto, alto);
                m.postTranslate(x, y);
                tutto.addPath(f, m);
            }
            x += (PASSO.containsKey(k) ? PASSO.get(k) : 0.3f) * alto;
        }
        return tutto;
    }

    static void lato(Canvas g, int quale, long ora) {
        g.drawColor(0, PorterDuff.Mode.CLEAR);
        Paint p = new Paint(Paint.ANTI_ALIAS_FLAG);
        // le scritte si spostano di qualche punto ogni tanto: lo schermo è OLED e quelle ferme lasciano il segno
        float vx = (float) (6 * Math.sin(ora / 47000.0)), vy = (float) (6 * Math.cos(ora / 61000.0));
        for (int r = 0; r < 3; r++) {
            Casella k = c[quale * 3 + r];
            if (k.pezzi.length == 0) continue;
            float su = 85 + r * 335 + vy, bordo = 100, spazio = LARGO - bordo - 75;
            float e = Math.min(1, Math.max(0, (ora - k.cambiata) / 260f)), colpo = (1 - e) * (1 - e);
            float n = lungo(k.nome) * 54;
            float x = quale == 0 ? bordo + vx : LARGO - bordo - n + vx;
            p.setColor(0xFFFFFFFF);
            p.setAlpha(205);
            p.setShadowLayer(10, 0, 0, 0xFF000000);
            g.drawPath(scritta(k.nome, x, su + 40, 54), p);
            float tot = 0;
            for (String q : k.pezzi) tot += lungo(q.substring(6));
            float alto = Math.min(190, spazio / Math.max(tot, 0.1f)), base = su + 72 + alto * 0.726f;
            float dx = quale == 0 ? bordo + vx : LARGO - bordo - tot * alto + vx;
            g.save();
            g.scale(1 + 0.12f * colpo, 1 + 0.12f * colpo, quale == 0 ? bordo : LARGO - bordo, base - 60);
            for (String q : k.pezzi) {
                int col = 0xFF000000 | Integer.parseInt(q.substring(0, 6), 16);
                String t = q.substring(6);
                Path f = scritta(t, dx, base, alto);
                p.setAlpha(255);
                p.setColor(0xFF000000);                  // ombra scura: si legge anche sopra al fumo
                p.setShadowLayer(16, 0, 4, 0xFF000000);
                g.drawPath(f, p);
                p.setColor(misto(col, colpo * 0.7f));
                p.setShadowLayer(22, 0, 0, (col & 0xFFFFFF) | 0xB0000000);
                g.drawPath(f, p);
                dx += lungo(t) * alto;
            }
            g.restore();
            if (k.barra >= 0) {                          // la fila di LED di DOKU
                int col = 0xFF000000 | Integer.parseInt(k.pezzi[0].substring(0, 6), 16), accesi = (k.barra + 9) / 10;
                for (int i = 0; i < 10; i++) {
                    p.clearShadowLayer();
                    p.setColor(i < accesi ? col : 0x40FFFFFF);
                    g.drawCircle(bordo + 9 + i * 34 + vx, base + 36, 8, p);
                }
            }
        }
        if (segno && quale == 0) {
            p.clearShadowLayer();
            p.setColor(0xFF1EE3A7);
            g.drawRect(0, 0, SEGNO, SEGNO, p);
        }
    }

    static int misto(int c, float q) {
        int r = (c >> 16) & 255, v = (c >> 8) & 255, b = c & 255;
        return 0xFF000000 | (int) (r + (255 - r) * q) << 16 | (int) (v + (255 - v) * q) << 8 | (int) (b + (255 - b) * q);
    }

    static synchronized void riga(String s) {
        sentito = System.nanoTime() / 1000000;
        if (s.startsWith("V")) { segno = false; nuovo = true; }
        if (s.startsWith("C")) {
            String[] v = s.substring(1).split("\t", -1);
            for (int i = 0; i < 6 && i < v.length; i++) {
                if (v[i].equals(c[i].tutto)) continue;
                Casella k = new Casella();
                String[] q = v[i].split("\u001f", -1);
                k.tutto = v[i];
                if (q.length > 2) {
                    k.nome = q[0];
                    k.barra = Integer.parseInt(q[1]);
                    k.pezzi = Arrays.copyOfRange(q, 2, q.length);
                    if (!Arrays.equals(k.pezzi, c[i].pezzi)) k.cambiata = sentito;
                }
                c[i] = k;
                nuovo = true;
            }
        }
        Info.class.notifyAll();
    }

    public static void main(String[] a) throws Exception {
        final float scala = Integer.parseInt(a[0]) / 2240f;
        final int w = Math.round(LARGO * scala), h = Math.round(ALTO * scala), destra = Integer.parseInt(a[0]) - w;
        for (int i = 0; i < 6; i++) c[i] = new Casella();
        lettere();
        sentito = System.nanoTime() / 1000000;
        Thread t = new Thread(() -> {
            try {
                BufferedReader r = new BufferedReader(new InputStreamReader(System.in, "UTF-8"));
                String s;
                while ((s = r.readLine()) != null) riga(s);
            } catch (Throwable e) { System.out.println("errore " + e); }
            Runtime.getRuntime().halt(0);                // DOKU se n'è andato: le scritte spariscono con noi
        });
        t.setDaemon(true);
        t.start();
        SurfaceControl.Transaction tr = new SurfaceControl.Transaction();
        for (int i = 0; i < 2; i++) {
            sc[i] = new SurfaceControl.Builder().setName("doku_info" + i).setBufferSize(w, h).setFormat(PixelFormat.TRANSLUCENT).build();
            su[i] = new Surface(sc[i]);
            try { tr.getClass().getMethod("setLayerStack", SurfaceControl.class, int.class).invoke(tr, sc[i], 0); } catch (Throwable e) { }
            tr.setLayer(sc[i], 0x7ffffff0).setPosition(sc[i], i == 0 ? 0 : destra, 0).setVisibility(sc[i], true);
        }
        tr.apply();
        boolean detto = false;
        long mosso = 0;
        while (true) {
            long ora;
            synchronized (Info.class) {
                ora = System.nanoTime() / 1000000;
                boolean vivo = false;
                for (Casella k : c) vivo |= ora - k.cambiata < 330;
                if (!nuovo && !vivo && ora - mosso < 4000) {
                    Info.class.wait(500);
                    if (System.nanoTime() / 1000000 - sentito > 8000) break;
                    continue;
                }
                nuovo = false;
                mosso = ora;
                for (int i = 0; i < 2; i++) {
                    Canvas g = su[i].lockCanvas(null);
                    try {
                        g.save();
                        g.scale(scala, scala);
                        lato(g, i, ora);
                        g.restore();
                    } finally { su[i].unlockCanvasAndPost(g); }
                }
            }
            if (!detto) { System.out.println("pronto"); System.out.flush(); detto = true; }
            Thread.sleep(25);
        }
        Runtime.getRuntime().halt(0);
    }
}
