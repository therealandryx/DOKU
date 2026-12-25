// Legge i giri di pompa e ventole dalla scheda madre e li scrive in giri.txt, accanto a questo programma. Lo avvia un'attività di Windows
// (vedi permesso.py), perché serve l'amministratore; si chiude da solo quando DOKU si chiude.
// Legge e basta: non cambia mai la velocità di niente. Le sole scritture sono quelle per scegliere quale registro leggere.
// Chip Nuvoton delle ASUS AM5 e simili. Registri verificati su LibreHardwareMonitor e sul driver nct6775 di Linux (qui non c'è il loro codice).
using System;
using System.Collections.Generic;
using System.IO;
using System.Runtime.InteropServices;
using System.Security.AccessControl;
using System.Security.Principal;
using System.Text;
using System.Threading;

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
    int porta;                                                               // 0 = chip non ancora trovato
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
            int config = posto == 0 ? 0x2E : 0x4E;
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

    public int[] Giri()
    {
        if (porta == 0) Trova();
        Manda(porta + 5, 0x4E);
        int prima = Prendi(porta + 6);                                       // la pagina che stava usando la scheda madre: poi la rimetto
        try
        {
            if (Leggi(0x004F) != 0xA3 || Leggi(0x804F) != 0x5C) { porta = 0; throw new Guaio("il chip non risponde"); }     // firma Nuvoton
            int[] v = new int[Registri.Length];
            for (int i = 0; i < v.Length; i++)
            {
                int alto = Leggi(Registri[i]), basso = Leggi(Registri[i] + 1), ancora = Leggi(Registri[i]);
                if (alto != ancora) { alto = ancora; basso = Leggi(Registri[i] + 1); }         // è cambiato a metà lettura
                int n = alto << 5 | basso & 0x1F;
                v[i] = n >= 0x1FFF ? 0 : n < 0x15 ? -1 : (int)Math.Round(1350000.0 / n);
            }
            return v;
        }
        finally { if (porta != 0) { Manda(porta + 5, 0x4E); Manda(porta + 6, prima); } }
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
        PawnIO p = null; Chip c = null; Mutex turno = null;
        try
        {
            while (DokuAperto())
            {
                string t;
                int pausa = 1000;
                try
                {
                    if (turno == null) turno = Turno();
                    if (p == null) { p = new PawnIO(Path.Combine(qui, "LpcIO.bin")); c = new Chip(p); }
                    bool mio;
                    try { mio = turno.WaitOne(500); } catch (AbandonedMutexException) { mio = true; }
                    if (!mio) throw new Guaio("scheda madre occupata da un altro programma");
                    int[] v;
                    try { v = c.Giri(); } finally { turno.ReleaseMutex(); }
                    t = "ok " + c.Nome + " " + string.Join(",", Array.ConvertAll(v, x => x.ToString()));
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
            if (p != null) p.Dispose();
            try { File.Delete(file); } catch (Exception) { }
        }
    }
}
