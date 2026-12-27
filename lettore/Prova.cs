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
                Tic();
                if (a == 0x295) Indice = v;
                else if ((Opzioni & 0x10) != 0) { }                          // chiuso: non sente niente
                else if (Indice == 0x4E) Pagina = v;
                else
                {
                    Vero(Curve && (Pagina >= 1 && Pagina <= 3 || Pagina >= 8 && Pagina <= 11) && Indice >= 0x27 && Indice <= 0x29, "scrittura nel registro " + Pagina.ToString("X") + Indice.ToString("X2"));
                    if (Rompi > 0 && --Rompi == 0) throw new Guaio("spento a metà");
                    R[Pagina << 8 | Indice] = v; Scritture++;
                }
                return 0;
            case "ioctl_pio_inb":
                Vero(Bar && a == 0x296, "lettura " + a.ToString("X"));
                Tic();
                if ((Opzioni & 0x10) != 0) return 0xFF;
                if (Indice == 0x4E) return (ulong)Pagina;
                if (Indice == 0x4F) return (ulong)((Pagina & 0x80) != 0 ? 0x5C : 0xA3);
                int x; return (ulong)(R.TryGetValue(Pagina << 8 | Indice, out x) ? x : 0xFF);
        }
        throw new Exception("VIETATO: " + f);
    }
    public bool Curve; public int Rompi, Scritture, Ogni, tic;
    void Tic() { if (Ogni > 0 && ++tic % Ogni == 0) Opzioni |= 0x10; }       // l'altro programma che richiude
    public void Metti(int r, int rpm) { int n = rpm == 0 ? 0x1FFF : (int)Math.Round(1350000.0 / rpm); R[r] = n >> 5; R[r + 1] = n & 0x1F; }
}

static class Prova
{
    static void Memoria()
    {
        Vero(Programma.Scelta("DOKU-prova-niente") == "0", "senza DOKU");
        foreach (string[] x in new[] { new[] { "2|2", "2" }, new[] { "4;20,60,60;30,60,100|4;20,60,60;30,60,100", "4;20,60,60;30,60,100" }, new[] { "2|3", null }, new[] { "9|9", null }, new[] { "", null }, new[] { "4;1,2|4;1,2", null } })
            using (var m = System.IO.MemoryMappedFiles.MemoryMappedFile.CreateNew("DOKU-prova-mem", 128)) using (var w = m.CreateViewStream()) { byte[] b = System.Text.Encoding.ASCII.GetBytes(x[0]); w.Write(b, 0, b.Length); w.Flush(); Vero(Programma.Scelta("DOKU-prova-mem") == x[1], "memoria " + x[0]); }
    }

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
            Vero(c.Giri()[6] > 2800, "si riapre subito");
        }
        foreach (int id in new[] { 0x8696, 0xFFFF })
            try { new Chip(new Finto { Id = id }).Giri(); Vero(false, "chip sbagliato"); } catch (Guaio e) { Console.WriteLine(e.Message); }
        Memoria();
        Ale();
        Console.WriteLine("CHIP OK");
    }

    static readonly int[] B1 = { 50, 70, 80, 85, 0x33, 0x99, 0x99, 255 }, B2 = { 50, 70, 80, 85, 0x99, 0xCC, 0xCC, 255 };
    static void Metti(Finto f, int banco, int[] v) { for (int k = 0; k < 4; k++) { f.R[banco << 8 | 0x21 + k] = v[k]; f.R[banco << 8 | 0x27 + k] = v[k + 4]; } }
    static string Ora(Finto f, int banco) { string s = ""; for (int k = 0; k < 4; k++) s += f.R[banco << 8 | 0x27 + k] + " "; return s.Trim(); }

    // la scheda di Ale com'era nell'esame del 27/12/2026
    static Finto Scheda()
    {
        Finto f = new Finto { Curve = true, Pagina = 0x8F, Opzioni = 0xBD };
        foreach (int b in Ventole.Banchi) { Metti(f, b, b == 1 || b == 0xB ? B1 : B2); f.R[b << 8 | 2] = 0x40; }
        f.R[0x902] = 0;
        int[] reg = { 0x4B0, 0x4B2, 0x4B4, 0x4B6, 0x4B8, 0x4BA, 0x4CC };
        for (int i = 0; i < 7; i++) f.Metti(reg[i], i == 0 ? 898 : i == 6 ? 1901 : 0);
        return f;
    }

    static void Ale()
    {
        string file = System.IO.Path.GetTempFileName(), bios = "51 153 153 255", sil = "51 91 153 255", per = "132 204 229 255";
        Finto f = Scheda(); Chip c = new Chip(f); Ventole v = new Ventole(c, file);
        v.Passo("0", c.Giri()); Vero(f.Scritture == 0 && v.Stato == "0", "Standard non scrive niente");
        v.Passo("1", c.Giri()); Vero(Ora(f, 1) == sil && Ora(f, 0xB) == bios && f.Scritture == 1, "Silenzioso " + Ora(f, 1) + " / " + Ora(f, 0xB));
        v.Passo("1", c.Giri()); Vero(f.Scritture == 1, "non riscrive");
        v.Passo("2", c.Giri()); Vero(Ora(f, 1) == per && Ora(f, 0xB) == per && Ora(f, 2) == "153 204 204 255" && v.Stato == "2", "Performante " + Ora(f, 1));
        v.Passo("3", c.Giri()); Vero(Ora(f, 1) == "255 255 255 255" && Ora(f, 0xB) == "255 255 255 255", "Massima");
        v.Passo("4;0,40,90;10,70,65", c.Giri()); Vero(Ora(f, 1) == "51 102 229 255" && Ora(f, 0xB) == "51 178 178 255" && v.Stato == "4", "Personalizzata " + Ora(f, 1) + " / " + Ora(f, 0xB));
        v.Passo("4;30,20,10;999,0,0", c.Giri()); Vero(Ora(f, 1) == "76 76 128 255" && Ora(f, 0xB) == "255 255 255 255", "Personalizzata coi limiti " + Ora(f, 1));
        f.R[0x409] = 0x3B; f.R[0x40A] = 0xA0; Vero(c.Cpu() == 59.625, "temperatura"); f.R[0x409] = 0xFF; Vero(c.Cpu() == 0, "temperatura che non c'è");
        v = new Ventole(c, file); v.Passo("0", null); Vero(Ora(f, 1) == bios && Ora(f, 0xB) == bios, "il lettore riparte e rimette il BIOS");
        v.Passo("2", c.Giri()); Metti(f, 1, B1); Metti(f, 0xB, B1); v.Passo("2", c.Giri()); Vero(Ora(f, 1) == per && v.Stato == "2", "dopo il risveglio");
        v.Passo("0", null); Vero(Ora(f, 1) == bios, "chiuso DOKU");
        for (int k = 1; k <= 6; k++)                                         // si spegne a metà scrittura
        {
            f.Rompi = k; try { v.Passo("2", c.Giri()); Vero(false, "doveva rompersi"); } catch (Guaio) { }
            v = new Ventole(c, file); v.Passo("0", null); Vero(Ora(f, 1) == bios && Ora(f, 0xB) == bios, "a metà " + k + " " + Ora(f, 1) + " / " + Ora(f, 0xB));
        }
        int[] altra = { 40, 60, 70, 80, 100, 120, 200, 255 };                // un altro programma ci scrive sempre sopra
        for (int k = 0; k < 9; k++) { v.Passo("1", c.Giri()); Metti(f, 1, altra); }
        v.Passo("1", c.Giri()); Vero(v.Stato == "altri" && Ora(f, 1) == "100 120 200 255", "non litiga " + v.Stato);
        v.Passo("0", c.Giri()); v.Passo("2", c.Giri()); Vero(v.Stato == "2", "scelto di nuovo, riprova");
        v.Passo("0", null); Vero(Ora(f, 1) == "100 120 200 255", "torna quella dell'altro");
        foreach (int ogni in new[] { 97, 251, 1777 })                        // richiuso di continuo, anche a metà
        {
            Finto g = Scheda(); c = new Chip(g); System.IO.File.Delete(file); v = new Ventole(c, file);
            int guai = 0; g.Ogni = 0; c.Giri(); g.Ogni = ogni;
            for (int k = 0; k < 400; k++)
                try { int[] r = c.Giri(); Vero(r[0] > 890 && r[6] > 1890, "giri falsi " + r[0]); if (ogni > 200) v.Passo((k / 20 % 4).ToString(), r); } catch (Guaio) { guai++; }
            Console.WriteLine("richiuso ogni " + ogni + ": non riuscite " + guai + " di 400");
            Vero(ogni == 97 || guai == 0, "guai");
            g.Ogni = 0; v.Passo("0", null); Vero(Ora(g, 1) == bios && Ora(g, 0xB) == bios && g.Fuori == 0, "alla fine il BIOS");
        }
        Finto h = Scheda(); foreach (int b in Ventole.Banchi) h.R[b << 8 | 2] = 0;
        c = new Chip(h); System.IO.File.Delete(file); v = new Ventole(c, file); v.Passo("2", c.Giri()); Vero(v.Stato == "no" && h.Scritture == 0, "senza curva non tocca");
        System.IO.File.Delete(file);
    }
}
