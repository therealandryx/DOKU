// Legge i giri di pompa e ventole dalla scheda madre e li scrive in giri.txt, accanto a questo programma. Lo avvia un'attività di Windows
// (vedi permesso.py), perché serve l'amministratore; si chiude da solo quando DOKU si chiude.
// Con i profili (classe Ventole) cambia anche le velocità della curva che la scheda madre segue da sola: il punto più caldo resta sempre al 100%.
// Chip Nuvoton delle ASUS AM5 e simili. Registri verificati su LibreHardwareMonitor e sul driver nct6775 di Linux (qui non c'è il loro codice).
using System;
using System.Collections.Generic;
using System.IO;
using System.IO.MemoryMappedFiles;
using System.Reflection;
using System.Runtime.InteropServices;
using System.Security.AccessControl;
using System.Security.Principal;
using System.Text;
using System.Threading;

[assembly: AssemblyInformationalVersion("DOKU-LETTORE-2")]                   // si alza insieme a LETTORE in permesso.py, se no DOKU non chiede di aggiornarlo

public class Guaio : Exception { public Guaio(string t) : base(t) { } }

public interface IPorte { ulong Chiama(string cosa, bool risponde, params ulong[] dati); }

public class PawnIO : IPorte, IDisposable
{
    [DllImport("kernel32", CharSet = CharSet.Unicode, SetLastError = true)] static extern IntPtr LoadLibraryW(string f);
    [DllImport("PawnIOLib")] static extern int pawnio_open(out IntPtr h);
    [DllImport("PawnIOLib")] static extern int pawnio_load(IntPtr h, byte[] b, UIntPtr n);
    [DllImport("PawnIOLib", CharSet = CharSet.Ansi)] static extern int pawnio_execute(IntPtr h, string f, ulong[] i, UIntPtr ni, ulong[] o, UIntPtr no, out UIntPtr r);
    [DllImport("PawnIOLib")] static extern int pawnio_close(IntPtr h);
    IntPtr h;

    public PawnIO(string modulo)
    {
        // il percorso intero: mai una libreria con lo stesso nome messa altrove
        string f = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.ProgramFiles), "PawnIO", "PawnIOLib.dll");
        if (LoadLibraryW(f) == IntPtr.Zero) throw new Guaio("manca PawnIO");
        int e = pawnio_open(out h);
        if (e != 0) throw new Guaio("PawnIO non si apre " + e.ToString("X"));
        byte[] b = File.ReadAllBytes(modulo);
        e = pawnio_load(h, b, (UIntPtr)b.Length);
        if (e != 0) { Dispose(); throw new Guaio("modulo rifiutato " + e.ToString("X")); }
    }

    public ulong Chiama(string cosa, bool risponde, params ulong[] dati)
    {
        ulong[] o = new ulong[risponde ? 1 : 0];
        UIntPtr r;
        int e = pawnio_execute(h, cosa, dati, (UIntPtr)dati.Length, o, (UIntPtr)o.Length, out r);
        if (e != 0) throw new Guaio(cosa + " " + e.ToString("X"));
        return risponde ? o[0] : 0;
    }

    public void Dispose() { if (h != IntPtr.Zero) pawnio_close(h); h = IntPtr.Zero; }
}

public class Chip
{
    static readonly int[] Conosciuti = { 0xD802, 0xD42B };                   // NCT6799D, NCT6798D
    static readonly int[] Registri = { 0x4B0, 0x4B2, 0x4B4, 0x4B6, 0x4B8, 0x4BA, 0x4CC };
    readonly IPorte p;
    int config, porta;                                                       // porta 0 = chip non ancora trovato
    public string Nome = "";
    public Chip(IPorte p) { this.p = p; }

    void Manda(int porta, int v) { p.Chiama("ioctl_pio_outb", false, (ulong)porta, (ulong)v); }
    int Prendi(int porta) { return (int)p.Chiama("ioctl_pio_inb", true, (ulong)porta) & 0xFF; }
    int Parola(int r) { return (int)p.Chiama("ioctl_superio_inw", true, (ulong)r) & 0xFFFF; }

    void Trova()
    {
        List<string> visti = new List<string>();
        for (int posto = 0; posto < 2; posto++)
        {
            config = posto == 0 ? 0x2E : 0x4E;
            p.Chiama("ioctl_select_slot", false, (ulong)posto);
            Manda(config, 0x87); Manda(config, 0x87);                        // apre la configurazione
            try
            {
                int id = Parola(0x20);
                if (id != 0 && id != 0xFFFF) visti.Add(id.ToString("X4"));
                if (Array.IndexOf(Conosciuti, id) < 0) continue;
                p.Chiama("ioctl_find_bars", false);                          // PawnIO lascia leggere solo gli indirizzi trovati qui
                p.Chiama("ioctl_superio_outb", false, 0x07, 0x0B);           // la parte che misura
                int b = Parola(0x60);
                if (b != Parola(0x60) || (b & 0xFFF8) < 0x100 || b == 0xFFFF) throw new Guaio("indirizzo " + b.ToString("X4"));
                int blocco = (int)p.Chiama("ioctl_superio_inb", true, 0x28) & 0xFF;
                if ((blocco & 0x10) != 0) p.Chiama("ioctl_superio_outb", false, 0x28, (ulong)(blocco & ~0x10));      // se no le letture tornano vuote
                porta = b & 0xFFF8;
                Nome = id.ToString("X4");
                return;
            }
            finally { Manda(config, 0xAA); }                                 // richiude sempre
        }
        throw new Guaio("chip non conosciuto " + (visti.Count > 0 ? string.Join(" ", visti.ToArray()) : "(nessuna risposta)"));
    }

    int Leggi(int r)
    {
        Manda(porta + 5, 0x4E); Manda(porta + 6, r >> 8);
        Manda(porta + 5, r & 0xFF);
        return Prendi(porta + 6);
    }

    bool Firma() { return Leggi(0x004F) == 0xA3 && Leggi(0x804F) == 0x5C; }                 // firma Nuvoton

    // Sulle ASUS un altro programma richiude le letture ogni pochi secondi (visto sulla ROG STRIX B650E-F, 27/12/2026): basta riaprirle
    void Sblocca()
    {
        Manda(config, 0x87); Manda(config, 0x87);
        try
        {
            if (Array.IndexOf(Conosciuti, Parola(0x20)) < 0) return;
            int blocco = (int)p.Chiama("ioctl_superio_inb", true, 0x28) & 0xFF;
            if ((blocco & 0x10) != 0) p.Chiama("ioctl_superio_outb", false, 0x28, (ulong)(blocco & ~0x10));
        }
        finally { Manda(config, 0xAA); }
    }

    bool Pronto()
    {
        for (int i = 0; i < 6; i++) { if (Firma()) return true; if (i % 2 == 1) Sblocca(); }
        return false;
    }

    // Fa qualcosa col chip aperto e rimette la pagina che stava usando la scheda madre
    public T Con<T>(Func<T> cosa)
    {
        if (porta == 0) Trova();
        Manda(porta + 5, 0x4E);
        int prima = Prendi(porta + 6);
        if (prima == 0xFF && Pronto()) prima = 0x80;                         // era chiuso: la pagina di prima non si sa
        try
        {
            if (!Pronto()) { porta = 0; throw new Guaio("il chip non risponde"); }
            return cosa();
        }
        finally { if (porta != 0) { Manda(porta + 5, 0x4E); Manda(porta + 6, prima); } }
    }

    // La temperatura del processore, come la dà AMD alla scheda madre (TSI). 0 = non si sa. Provata sul PC di Ale il 27/12/2026
    public double Cpu()
    {
        try
        {
            int[] t = Con(delegate { return Gruppo(new[] { 0x409, 0x40A }); });
            double g = (t[0] << 3 | t[1] >> 5) / 8.0;
            return g >= 5 && g <= 115 ? g : 0;
        }
        catch (Guaio) { return 0; }
    }

    // Legge un gruppo di registri: vale solo se due letture sono uguali e il chip era aperto prima e dopo
    public int[] Gruppo(int[] registri)
    {
        for (int prova = 0; prova < 8; prova++)
        {
            if (!Pronto()) break;
            int[] a = Array.ConvertAll(registri, Leggi), b = Array.ConvertAll(registri, Leggi);
            if (Firma() && Uguali(a, b)) return a;
        }
        throw new Guaio("letture diverse");
    }

    public static bool Uguali(int[] a, int[] b)
    {
        if (a == null || b == null || a.Length != b.Length) return false;
        for (int i = 0; i < a.Length; i++) if (a[i] != b[i]) return false;
        return true;
    }

    // Controlla la pagina subito prima di scrivere e il valore subito dopo
    public void Scrivi(int r, int v)
    {
        if (Array.IndexOf(Ventole.Banchi, r >> 8) < 0 || (r & 0xFF) < 0x27 || (r & 0xFF) > 0x29 || v < 0 || v > 255) throw new Guaio("scrittura vietata " + r.ToString("X"));
        for (int prova = 0; prova < 6; prova++)
        {
            if (!Pronto()) break;
            Manda(porta + 5, 0x4E); Manda(porta + 6, r >> 8);
            if (Prendi(porta + 6) != r >> 8) continue;
            Manda(porta + 5, r & 0xFF); Manda(porta + 6, v);
            if (Leggi(r) == v && Firma()) return;
        }
        throw new Guaio("scrittura non riuscita " + r.ToString("X"));
    }

    public int[] Giri() { return Con(delegate { return LeggiGiri(); }); }

    int[] LeggiGiri()
    {
        for (int prova = 0; prova < 4; prova++)
        {
            if (!Pronto()) break;
            int[] v = new int[Registri.Length];
            for (int i = 0; i < v.Length; i++)
            {
                int alto = Leggi(Registri[i]), basso = Leggi(Registri[i] + 1), ancora = Leggi(Registri[i]);
                if (alto != ancora) { alto = ancora; basso = Leggi(Registri[i] + 1); }         // è cambiato a metà lettura
                int n = alto << 5 | basso & 0x1F;
                v[i] = n >= 0x1FFF ? 0 : n < 0x15 ? -1 : (int)Math.Round(1350000.0 / n);
            }
            if (Firma()) return v;                                           // se si è chiuso a metà, gli zeri non sono veri
        }
        throw new Guaio("il chip non risponde");
    }
}

// I profili: cambiano la curva di ogni ventola dentro la scheda madre, che continua a seguirla da sola. Standard = la curva del BIOS.
public class Ventole
{
    public static readonly int[] Banchi = { 1, 2, 3, 8, 9, 0xA, 0xB };       // uno per presa, nello stesso ordine dei giri
    const int POMPE = 5;                                                     // da questa presa in su c'è la pompa (AIO_PUMP): Silenzioso non la tocca
    readonly Chip c; readonly string file;
    readonly int[][] bios = new int[7][], mia = new int[7][];                // le curve: 4 temperature e 4 velocità
    int altri; string ultimo = "0"; DateTime quando;
    public string Stato = "";
    public Ventole(Chip c, string file) { this.c = c; this.file = file; Apri(); }

    static bool Buona(int[] v)
    {
        if (v == null || v.Length != 8 || v[0] < 20 || v[3] > 95 || v[7] != 255) return false;
        for (int i = 1; i < 4; i++) if (v[i] <= v[i - 1] || v[i + 4] < v[i + 3]) return false;
        return true;
    }

    // scelta: "0" Standard, "1" Silenzioso, "2" Turbo, "3" Massima, "4;a,b,c;d,e,f" Personalizzata (in %, le ventole e poi la pompa)
    public static int[] Curva(int[] b, string scelta, bool pompa)
    {
        int[] v = (int[])b.Clone();
        int profilo = scelta[0] - '0';
        if (profilo == 3) v[4] = v[5] = v[6] = 255;
        if (profilo == 4)
        {
            int[] p = Array.ConvertAll(scelta.Split(';')[pompa ? 2 : 1].Split(','), int.Parse);
            for (int k = 0; k < 3; k++)
                v[4 + k] = Math.Max(k > 0 ? v[3 + k] : 0, Math.Max(pompa ? b[4 + k] : k == 2 ? 128 : 51, Math.Min(255, p[k] * 255 / 100)));     // la pompa mai sotto al BIOS; le ventole mai sotto al 20%, e al 50% col processore caldo
        }
        if (profilo == 1 && !pompa) v[5] = b[4] + (b[5] - b[4]) * 2 / 5;     // sale più tardi; al minimo, vicino al limite e al limite resta come nel BIOS
        if (profilo == 2) { v[4] += (255 - b[4]) * 2 / 5; v[5] += (255 - b[5]) / 2; v[6] += (255 - b[6]) * 3 / 4; }
        return v;
    }

    // le temperature sono quelle del BIOS e ogni velocità è del BIOS o nostra: è ancora la nostra, scritta a metà o rimessa a posto dal BIOS al risveglio
    static bool Mista(int[] v, int[] b, int[] m)
    {
        if (b == null || m == null) return false;
        for (int i = 0; i < 8; i++) if (v[i] != b[i] && v[i] != m[i]) return false;
        return true;
    }

    void Scrivi(int banco, int[] ora, int[] voglio)
    {
        for (int k = 6; k >= 4; k--) if (ora[k] != voglio[k]) { c.Scrivi(banco | (0x23 + k), voglio[k]); ora[k] = voglio[k]; }
    }

    void Apri()
    {
        try
        {
            foreach (string r in File.ReadAllLines(file))
            {
                string[] p = r.Split('|');
                int i = int.Parse(p[0]);
                int[] b = Array.ConvertAll(p[1].Split(','), int.Parse), m = Array.ConvertAll(p[2].Split(','), int.Parse);
                if (Buona(b) && Buona(m)) { bios[i] = b; mia[i] = m; }
            }
        }
        catch (Exception) { }
    }

    void Salva()
    {
        List<string> l = new List<string>();
        for (int i = 0; i < 7; i++) if (mia[i] != null) l.Add(i + "|" + string.Join(",", Array.ConvertAll(bios[i], x => x.ToString())) + "|" + string.Join(",", Array.ConvertAll(mia[i], x => x.ToString())));
        File.WriteAllLines(file, l.ToArray());
    }

    // giri: le prese vuote non si toccano
    public void Passo(string profilo, int[] giri)
    {
        if (profilo != ultimo) { ultimo = profilo; altri = 0; }
        c.Con(delegate
        {
            int buone = 0;
            for (int i = 0; i < 7; i++)
            {
                int b = Banchi[i] << 8;
                int[] l = c.Gruppo(new[] { b | 2, b | 0x21, b | 0x22, b | 0x23, b | 0x24, b | 0x27, b | 0x28, b | 0x29, b | 0x2A }), ora = new int[8];
                Array.Copy(l, 1, ora, 0, 8);
                if (l[0] >> 4 != 4 || !Buona(ora)) continue;                 // non segue una curva: la lascio stare
                if (mia[i] != null && !Chip.Uguali(ora, mia[i]))
                {
                    // dopo la nostra scrittura è cambiata: il BIOS al risveglio, o un altro programma. Con quello non ci litigo: dopo 5 volte smetto
                    if (altri <= 5 && DateTime.UtcNow - quando > TimeSpan.FromMinutes(10)) altri = 0;
                    altri++; quando = DateTime.UtcNow;
                }
                if (mia[i] == null || !Chip.Uguali(ora, mia[i]) && !Mista(ora, bios[i], mia[i])) { bios[i] = (int[])ora.Clone(); mia[i] = null; }
                if (mia[i] == null && (giri == null || giri[i] <= 0)) continue;
                buone++;
                int[] voglio = Curva(bios[i], altri > 5 ? "0" : profilo, i >= POMPE);
                if (mia[i] != null && !Chip.Uguali(voglio, mia[i])) { Scrivi(b, ora, bios[i]); mia[i] = null; Salva(); }       // si cambia passando da quella del BIOS
                if (Chip.Uguali(ora, voglio)) continue;
                mia[i] = voglio; Salva();                                    // prima l'appunto, poi la scheda: se si spegne a metà so com'era
                Scrivi(b, ora, voglio);
            }
            Stato = buone == 0 ? "no" : altri > 5 ? "altri" : profilo.Substring(0, 1);
            return 0;
        });
    }
}

public static class Programma
{
    static bool DokuAperto()
    {
        Mutex m;
        if (!Mutex.TryOpenExisting("DOKU-luci", MutexRights.Synchronize, out m)) return false;
        m.Dispose();
        return true;
    }

    // DOKU scrive la scelta in un pezzetto di memoria condivisa, due volte: chiuso DOKU sparisce da solo. null = la sta scrivendo o non ha senso
    public static string Scelta(string nome)
    {
        try
        {
            using (MemoryMappedFile f = MemoryMappedFile.OpenExisting(nome, MemoryMappedFileRights.Read))
            using (MemoryMappedViewStream s = f.CreateViewStream(0, 128, MemoryMappedFileAccess.Read))
            {
                byte[] b = new byte[128]; s.Read(b, 0, 128);
                string[] p = Encoding.ASCII.GetString(b).TrimEnd('\0').Split('|');
                return p.Length == 2 && p[0] == p[1] && System.Text.RegularExpressions.Regex.IsMatch(p[0], "^([0-3]|4;[0-9]{1,3},[0-9]{1,3},[0-9]{1,3};[0-9]{1,3},[0-9]{1,3},[0-9]{1,3})$") ? p[0] : null;
            }
        }
        catch (FileNotFoundException) { return "0"; }
    }

    static Mutex Turno()
    {
        // lo usano tutti i programmi che leggono la scheda madre, per non parlarle insieme
        MutexSecurity s = new MutexSecurity();
        s.AddAccessRule(new MutexAccessRule(new SecurityIdentifier(WellKnownSidType.WorldSid, null), MutexRights.FullControl, AccessControlType.Allow));
        bool nuovo;
        return new Mutex(false, "Global\\Access_ISABUS.HTP.Method", out nuovo, s);
    }

    public static void Main()
    {
        string qui = AppDomain.CurrentDomain.BaseDirectory, file = Path.Combine(qui, "giri.txt");
        PawnIO p = null; Chip c = null; Mutex turno = null; Ventole ven = null;
        int giro = 0; string fatto = "", letto = "0", guaio = "";
        try
        {
            while (DokuAperto())
            {
                string t;
                int pausa = 1000;
                try
                {
                    if (turno == null) turno = Turno();
                    if (p == null) { p = new PawnIO(Path.Combine(qui, "LpcIO.bin")); c = new Chip(p); ven = new Ventole(c, Path.Combine(qui, "curve.txt")); fatto = ""; }
                    bool mio;
                    try { mio = turno.WaitOne(500); } catch (AbandonedMutexException) { mio = true; }
                    if (!mio) throw new Guaio("scheda madre occupata da un altro programma");
                    int[] v; double cpu;
                    try
                    {
                        v = c.Giri();
                        cpu = c.Cpu();
                        letto = Scelta("DOKU-ventole") ?? letto;
                        if (letto != fatto || ++giro % 5 == 0)
                            try { ven.Passo(letto, v); fatto = letto; guaio = ""; } catch (Guaio e) { guaio = e.Message; }      // i giri si leggono lo stesso
                    }
                    finally { turno.ReleaseMutex(); }
                    t = "ok " + c.Nome + " " + string.Join(",", Array.ConvertAll(v, x => x.ToString())) + " " + (guaio != "" ? "guaio:" + guaio.Replace(' ', '_') : ven.Stato) + " " + cpu.ToString("0.0", System.Globalization.CultureInfo.InvariantCulture);
                }
                catch (Exception e)
                {
                    t = "no " + e.Message.Replace("\r", " ").Replace("\n", " ");
                    if (p != null) p.Dispose();
                    p = null;
                    pausa = 3000;                                            // non insiste
                }
                try { File.WriteAllText(file, t + "\n", new UTF8Encoding(false)); } catch (IOException) { }      // DOKU lo sta leggendo: al prossimo giro
                Thread.Sleep(pausa);
            }
        }
        finally
        {
            // DOKU si è chiuso: torna la curva del BIOS
            if (p != null && ven != null)
                try { if (turno.WaitOne(3000)) try { ven.Passo("0", null); } finally { turno.ReleaseMutex(); } } catch (Exception) { }
            if (p != null) p.Dispose();
            try { File.Delete(file); } catch (Exception) { }
        }
    }
}
