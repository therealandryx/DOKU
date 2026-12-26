import android.graphics.*;
import android.view.Surface;
import android.view.SurfaceControl;
import java.io.*;

/** Mostra immagini dal vivo sopra a tutto, sullo schermo del dissipatore. Lo lancia DOKU via adb (vista.py) e vive solo finché DOKU resta collegato:
 *  non installa niente e non tocca lo sfondo. Riceve pacchetti: un byte per il tipo, quattro per la lunghezza, i dati.
 *  'F' = una foto JPEG, 'P' = sono ancora qui, 'V' = togli il quadratino di prova. Dopo ogni foto disegnata risponde con una riga: DOKU manda la prossima solo allora. */
public class Vista {
    static byte[] foto;
    static boolean segno = true, nuovo;
    static long sentito = System.nanoTime();

    static void leggi() {
        try {
            DataInputStream d = new DataInputStream(new BufferedInputStream(System.in, 65536));
            while (true) {
                int tipo = d.readUnsignedByte(), n = d.readInt();
                if (n < 0 || n > 1000000) break;
                byte[] b = new byte[n];
                d.readFully(b);
                synchronized (Vista.class) {
                    sentito = System.nanoTime();
                    if (tipo == 'F') { foto = b; nuovo = true; }
                    if (tipo == 'V') segno = false;
                    Vista.class.notifyAll();
                }
            }
        } catch (Throwable e) { }
        Runtime.getRuntime().halt(0);                    // DOKU se n'è andato: sotto c'è ancora lo sfondo di prima
    }

    public static void main(String[] a) throws Exception {
        final int w = Integer.parseInt(a[0]) / 2, h = Integer.parseInt(a[1]) / 2;       // metà misura: la ingrandisce il chip grafico
        Thread t = new Thread(Vista::leggi);
        t.setDaemon(true);
        t.start();
        SurfaceControl sc = new SurfaceControl.Builder().setName("doku_vista").setBufferSize(w, h).setFormat(PixelFormat.OPAQUE).build();
        Surface su = new Surface(sc);
        SurfaceControl.Transaction tr = new SurfaceControl.Transaction();
        try { tr.getClass().getMethod("setLayerStack", SurfaceControl.class, int.class).invoke(tr, sc, 0); } catch (Throwable e) { }
        tr.setLayer(sc, 0x7ffffff8).setPosition(sc, 0, 0).setScale(sc, 2, 2);
        System.out.println("pronto");
        System.out.flush();
        BitmapFactory.Options o = new BitmapFactory.Options();
        Paint p = new Paint(Paint.FILTER_BITMAP_FLAG), verde = new Paint();
        verde.setColor(0xFF1EE3A7);
        boolean visibile = false;
        while (true) {
            byte[] b;
            synchronized (Vista.class) {
                while (!nuovo) {
                    Vista.class.wait(500);
                    if (System.nanoTime() - sentito > 8000000000L) Runtime.getRuntime().halt(0);
                }
                nuovo = false;
                b = foto;
            }
            o.inJustDecodeBounds = true;
            BitmapFactory.decodeByteArray(b, 0, b.length, o);
            if (o.outWidth > 0 && o.outWidth <= 1920 && o.outHeight <= 1920) {
                o.inJustDecodeBounds = false;
                Bitmap m = BitmapFactory.decodeByteArray(b, 0, b.length, o);
                if (m != null) {
                    float k = Math.min((float) w / m.getWidth(), (float) h / m.getHeight()), x = (w - m.getWidth() * k) / 2, y = (h - m.getHeight() * k) / 2;
                    Canvas g = su.lockCanvas(null);
                    try {
                        g.drawColor(0xFF000000);
                        g.drawBitmap(m, null, new RectF(x, y, w - x, h - y), p);
                        if (segno) g.drawRect(0, 0, 12, 12, verde);
                    } finally { su.unlockCanvasAndPost(g); }
                    m.recycle();
                    if (!visibile) { tr.setVisibility(sc, true); tr.apply(); visibile = true; }
                }
            }
            System.out.println("ok");
            System.out.flush();
        }
    }
}
