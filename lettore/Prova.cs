// Solo per sviluppo (lettore/prova.py): un chip Nuvoton finto, severo come PawnIO.
using System;
using System.Collections.Generic;

class Finto : IPorte
{
    public int Id = 0xD802, Posto = 0, Opzioni = 0x10, Scelto = -1, Indice, Pagina = 3, Ldn, Fuori;
    public bool Aperto, Bar; int chiave;
    public Dictionary<int, int> R = new Dictionary<int, int>();
    public List<string> Scritti = new List<string>();
    static void Vero(bool b, string t) { if (!b) throw new Exception("VIETATO: " + t); }
    int Config(int r)
    {
        if (!Aperto || Scelto != Posto) return 0xFF;
        switch (r) { case 0x20: return Id >> 8; case 0x21: return Id & 0xFF; case 0x28: return Opzioni; case 0x60: return Ldn == 0xB ? 2 : 0; case 0x61: return Ldn == 0xB ? 0x90 : 0; }
        return 0;
    }
    public ulong Chiama(string f, bool risponde, params ulong[] d)
    {
        int a = d.Length > 0 ? (int)d[0] : 0, v = d.Length > 1 ? (int)d[1] : 0;
        switch (f)
        {
            case "ioctl_select_slot": Scelto = a; Bar = false; return 0;
            case "ioctl_find_bars": Vero(Aperto, "bar a configurazione chiusa"); Bar = true; return 0;
            case "ioctl_superio_inb": return (ulong)Config(a);
            case "ioctl_superio_inw": return (ulong)(Config(a) << 8 | Config(a + 1));
            case "ioctl_superio_outb":
                Vero(Aperto && (a == 7 || a == 0x28 && v == (Opzioni & ~0x10)), "config " + a.ToString("X"));
                if (a == 7) Ldn = v; else Opzioni = v;
                return 0;
            case "ioctl_pio_outb":
                if (a == 0x2E || a == 0x4E)
                {
                    Vero(a == (Scelto == 0 ? 0x2E : 0x4E), "porta dell'altro posto");
                    if (v == 0x87) { if (++chiave == 2) { Aperto = true; chiave = 0; Fuori++; } } else { Vero(v == 0xAA, "chiave"); Aperto = false; Fuori--; }
                    return 0;
                }
                Vero(Bar && (a == 0x295 || a == 0x296), "porta " + a.ToString("X"));
                if (a == 0x295) Indice = v; else { Vero(Indice == 0x4E, "scrittura nel registro " + Indice.ToString("X")); Pagina = v; }
                return 0;
            case "ioctl_pio_inb":
                Vero(Bar && a == 0x296, "lettura " + a.ToString("X"));
                if (Indice == 0x4E) return (ulong)Pagina;
                if ((Opzioni & 0x10) != 0) return 0xFF;
                if (Indice == 0x4F) return (ulong)((Pagina & 0x80) != 0 ? 0x5C : 0xA3);
                int x; return (ulong)(R.TryGetValue(Pagina << 8 | Indice, out x) ? x : 0xFF);
        }
        throw new Exception("VIETATO: " + f);
    }
    public void Metti(int r, int rpm) { int n = rpm == 0 ? 0x1FFF : (int)Math.Round(1350000.0 / rpm); R[r] = n >> 5; R[r + 1] = n & 0x1F; }
}

static class Prova
{
    static void Vero(bool b, string t) { if (!b) { Console.WriteLine("KO " + t); Environment.Exit(1); } }
    static void Main()
    {
        foreach (int posto in new[] { 0, 1 })
        {
            Finto f = new Finto { Posto = posto };
            int[] reg = { 0x4B0, 0x4B2, 0x4B4, 0x4B6, 0x4B8, 0x4BA, 0x4CC }, veri = { 640, 1210, 0, 815, 0, 0, 2840 };
            for (int i = 0; i < 7; i++) f.Metti(reg[i], veri[i]);
            Chip c = new Chip(f);
            int[] v = c.Giri();
            for (int i = 0; i < 7; i++) Vero(Math.Abs(v[i] - veri[i]) <= veri[i] * 0.004 + 1, "giri " + i + " " + v[i]);
            Vero(f.Pagina == 3 && !f.Aperto && f.Fuori == 0 && f.Opzioni == 0, "lasciato com'era");
            Console.WriteLine(string.Join(",", v));
            f.Opzioni = 0x10;                                                // dopo la sospensione il blocco torna
            try { c.Giri(); Vero(false, "doveva accorgersene"); } catch (Guaio) { }
            Vero(c.Giri()[6] > 2800, "si riprende da solo");
        }
        foreach (int id in new[] { 0x8696, 0xFFFF })
            try { new Chip(new Finto { Id = id }).Giri(); Vero(false, "chip sbagliato"); } catch (Guaio e) { Console.WriteLine(e.Message); }
        Console.WriteLine("CHIP OK");
    }
}
