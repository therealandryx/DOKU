package doku.telefono;

import java.io.*;
import java.net.*;
import java.nio.ByteBuffer;
import java.nio.charset.StandardCharsets;
import java.security.SecureRandom;
import java.util.*;
import java.util.concurrent.*;
import java.util.regex.*;
import java.util.zip.*;
import javax.crypto.*;
import javax.crypto.spec.*;

/** Il filo tra il telefono e DOKU: in casa DOKU si collega qui, da fuori si passa da ntfy.sh. La busta è quella di telefono.py: vanno cambiate insieme. */
public class Filo {
    public interface Ascolta {
        void arriva(String via, String json);
        void stato(String via, boolean si, String errore);
    }

    static final Pattern TESTO = Pattern.compile("\"message\":\\s*\"([A-Za-z0-9+/=]{20,})\"");
    final String sito, segreto;
    final Ascolta chi;
    final ExecutorService posta = Executors.newSingleThreadExecutor(), casa = Executors.newSingleThreadExecutor();
    volatile boolean vivo = true;
    volatile HttpURLConnection linea;
    volatile Socket pc;
    volatile ServerSocket porta;

    public Filo(String sito, String segreto, Ascolta chi) {
        this.sito = sito; this.segreto = segreto; this.chi = chi;
    }

    // ---------- la busta ----------
    static byte[] hmac(byte[] k, String t) throws Exception {
        Mac m = Mac.getInstance("HmacSHA256"); m.init(new SecretKeySpec(k, "HmacSHA256")); return m.doFinal(t.getBytes(StandardCharsets.UTF_8));
    }
    static byte[] byteDi(String h) {
        byte[] b = new byte[h.length() / 2]; for (int i = 0; i < b.length; i++) b[i] = (byte) Integer.parseInt(h.substring(2 * i, 2 * i + 2), 16); return b;
    }
    static String esa(byte[] b) {
        StringBuilder s = new StringBuilder(); for (byte x : b) s.append(String.format("%02x", x)); return s.toString();
    }
    static byte[] chiave(String segreto, String uso) throws Exception { return hmac(byteDi(segreto), "doku-telefono-1 " + uso); }
    static String canale(String segreto, String verso) throws Exception { return "doku" + esa(chiave(segreto, "canale " + verso)).substring(0, 40); }

    public static String daCodice(String codice) throws Exception {
        String c = codice.toUpperCase(Locale.ROOT).replaceAll("[^A-Z0-9]", "");
        return esa(SecretKeyFactory.getInstance("PBKDF2WithHmacSHA256").generateSecret(new PBEKeySpec(c.toCharArray(), "doku-abbina-1".getBytes(StandardCharsets.UTF_8), 200000, 160)).getEncoded());
    }
    static byte[] chiudi(String segreto, String verso, String json) throws Exception {
        ByteArrayOutputStream z = new ByteArrayOutputStream();
        try (DeflaterOutputStream d = new DeflaterOutputStream(z)) { d.write(json.getBytes(StandardCharsets.UTF_8)); }
        byte[] n = new byte[12]; new SecureRandom().nextBytes(n);
        Cipher c = Cipher.getInstance("AES/GCM/NoPadding"); c.init(Cipher.ENCRYPT_MODE, new SecretKeySpec(chiave(segreto, "cifra " + verso), "AES"), new GCMParameterSpec(128, n));
        byte[] x = c.doFinal(z.toByteArray());
        return ByteBuffer.allocate(12 + x.length).put(n).put(x).array();
    }
    /** Il contenuto, o null se non viene da chi ha il segreto. */
    static String apri(String segreto, String verso, byte[] b) {
        try {
            Cipher c = Cipher.getInstance("AES/GCM/NoPadding"); c.init(Cipher.DECRYPT_MODE, new SecretKeySpec(chiave(segreto, "cifra " + verso), "AES"), new GCMParameterSpec(128, b, 0, 12));
            InputStream i = new InflaterInputStream(new ByteArrayInputStream(c.doFinal(b, 12, b.length - 12)));
            ByteArrayOutputStream o = new ByteArrayOutputStream(); byte[] t = new byte[8192];
            for (int n; (n = i.read(t)) > 0; ) { o.write(t, 0, n); if (o.size() > 262144) return null; }
            return new String(o.toByteArray(), StandardCharsets.UTF_8);
        } catch (Exception e) { return null; }
    }

    // ---------- da fuori ----------
    public void apriFuori() {
        nuovo(() -> {
            while (vivo) {
                String errore = "";
                try {
                    HttpURLConnection h = linea = (HttpURLConnection) new URL(sito + "/" + canale(segreto, "giu") + "/json").openConnection();
                    h.setConnectTimeout(10000); h.setReadTimeout(100000);
                    if (h.getResponseCode() == 429) errore = "limite";
                    else try (BufferedReader r = new BufferedReader(new InputStreamReader(h.getInputStream(), StandardCharsets.UTF_8))) {
                        for (String l; vivo && (l = r.readLine()) != null; ) {
                            if (l.contains("\"event\":\"open\"")) chi.stato("fuori", true, "");
                            Matcher m = TESTO.matcher(l);
                            String j = m.find() ? apri(segreto, "giu", Base64.getDecoder().decode(m.group(1))) : null;
                            if (j != null && vivo) chi.arriva("fuori", j);
                        }
                    }
                } catch (Exception e) { errore = "rete"; }
                if (vivo) { chi.stato("fuori", false, errore); dormi(4000); }
            }
        });
    }
    public void mandaFuori(String json) {
        esegui(posta, () -> {
            try {
                byte[] b = Base64.getEncoder().encode(chiudi(segreto, "su", json));
                HttpURLConnection h = (HttpURLConnection) new URL(sito + "/" + canale(segreto, "su")).openConnection();
                h.setConnectTimeout(8000); h.setReadTimeout(8000); h.setRequestMethod("POST"); h.setDoOutput(true);
                h.setRequestProperty("Cache", "no"); h.setRequestProperty("Firebase", "no"); h.setRequestProperty("Content-Type", "text/plain");
                h.getOutputStream().write(b); int c = h.getResponseCode(); h.disconnect();
                if (c != 200 && vivo) chi.stato("invio", false, c == 429 ? "limite" : "rete");
            } catch (Exception e) { if (vivo) chi.stato("invio", false, "rete"); }
        });
    }

    // ---------- in casa ----------
    public void apriCasa() {
        try { porta = new ServerSocket(0); } catch (IOException e) { return; }
        nuovo(() -> {
            while (vivo) {
                try {
                    Socket s = porta.accept();
                    nuovo(() -> ascoltaCasa(s));
                } catch (IOException e) { dormi(500); }
            }
        });
        nuovo(() -> { while (vivo) { dormi(15000); if (pc != null) mandaCasa("{}"); } });      // segno di vita
    }
    void ascoltaCasa(Socket s) {
        boolean buono = false;
        try {
            s.setSoTimeout(30000); s.setTcpNoDelay(true);
            DataInputStream i = new DataInputStream(new BufferedInputStream(s.getInputStream()));
            while (vivo) {
                int n = i.readInt(); if (n < 28 || n > 65536) break;
                byte[] b = new byte[n]; i.readFully(b);
                String j = apri(segreto, "giu", b); if (j == null) break;           // non è il nostro DOKU
                if (!buono) { buono = true; Socket v = pc; pc = s; if (v != null) v.close(); chi.stato("casa", true, ""); }
                if (vivo) chi.arriva("casa", j);
            }
        } catch (Exception e) { /* si è chiuso */ }
        try { s.close(); } catch (IOException e) { }
        if (pc == s) { pc = null; if (vivo) chi.stato("casa", false, ""); }
    }
    public void mandaCasa(String json) {
        esegui(casa, () -> {
            Socket s = pc; if (s == null) return;
            try {
                byte[] b = chiudi(segreto, "su", json); OutputStream o = s.getOutputStream();
                o.write(ByteBuffer.allocate(4 + b.length).putInt(b.length).put(b).array()); o.flush();
            } catch (Exception e) { try { s.close(); } catch (IOException x) { } }
        });
    }
    /** Dove DOKU può trovare questo telefono, se è sulla stessa rete: ["192.168.1.20:40123"]. */
    public String indirizzi() {
        StringBuilder s = new StringBuilder("[");
        try {
            if (porta != null) for (NetworkInterface r : Collections.list(NetworkInterface.getNetworkInterfaces())) if (r.isUp() && !r.isLoopback())
                for (InetAddress a : Collections.list(r.getInetAddresses())) if (a instanceof Inet4Address && a.isSiteLocalAddress())
                    s.append(s.length() > 1 ? "," : "").append('"').append(a.getHostAddress()).append(':').append(porta.getLocalPort()).append('"');
        } catch (Exception e) { }
        return s.append("]").toString();
    }

    public void ferma() {
        vivo = false; posta.shutdown(); casa.shutdown();
        nuovo(() -> {
            try { if (porta != null) porta.close(); } catch (IOException e) { }
            try { if (pc != null) pc.close(); } catch (IOException e) { }
            if (linea != null) linea.disconnect();
        });
    }
    static void esegui(ExecutorService e, Runnable r) { try { e.execute(r); } catch (RejectedExecutionException x) { } }
    static void nuovo(Runnable r) { Thread t = new Thread(r); t.setDaemon(true); t.start(); }
    static void dormi(long ms) { try { Thread.sleep(ms); } catch (InterruptedException e) { } }
}
