# Osmrtnica — Kripto bot (1. život)

**Rođen:** 2. 12. 2026 u 18:54 UTC sa $100,00 (paper).
**Umro:** 3. 12. 2026 u 20:59 UTC — promašen cilj #1 ($101,00). Utvrđeno 6. 12. 2026
(`--status`: DEAD, vrijednost $82,58, sve u gotovini).

## Tijek vrijednosti

| Vrijeme (UTC) | Vrijednost | Što se događalo |
|---|---|---|
| 2. 12. 18:54 | $100,00 | rođenje, v1 minutni momentum na svim parovima |
| 2. 12. 18:58 | $99,45 | 4 lažna stop-lossa u prve 2 s (stare cijene) + CRV na spreadu |
| 2. 12. 20:58 | $97,69 | v3/v3.1 (BTC/ETH/SOL), lažni stopovi zbog djelomičnih kupnji |
| 2. 12. 22:58 | $96,80 | backtest: minutno trgovanje −3 do −8 %/dan → v4 "hold", sve u SOL |
| 3. 12. 01:09 | $96,03 | drži 1,3366 SOL (~$71), čeka $101,15; zaštitni stop čuvara $61,38 |
| 3. 12. 20:59 | < $101 | rok promašen → smrt |
| 6. 12. | $82,58 | SOL pao ispod $61,4, zaštitni stop prodao poziciju (SOL sada ~$59) |

Nakon 3. 12. 01:10 UTC nijedna sesija stratega nije radila do roka, pa nitko nije
mogao reagirati na kretanje SOL-a.

## Što je radilo
- Brzo prepoznavanje da naknade (~0,5 % po krugu + spread) jedu minutne pomake;
  backtest prije promjene strategije.
- Popravci lažnih stopova (zastarjele cijene, djelomično izvršene kupnje) — v3.1 više
  nije imao lažnih izlaza.
- Zaštitni stop čuvara: SOL je pao ~17 %, a gubitak je zaustavljen na ~−14 %.

## Što nije
- **Prvi sat je spalio ~$2,3** (lažni stopovi, altcoini sa širokim spreadom) — upravo
  prostor koji je kasnije falio za cilj od +1 %.
- **Cilj je bio samo +1 %, a bot je bio −4 % prije nego što je išta zaradio.** Umjesto
  da čuva kapital i čeka jasan pomak, trošio ga je na naknade.
- **v4 "sve u SOL" bila je oklada na smjer**, bez ikakvog signala da će SOL rasti +5,6 %
  u 20 h. Tržište je palo i oklada je izgubljena — kao "sve na jedan potez" Scalping bota.
- Nijedna sesija nije pregledala stanje između 01:10 i roka; strategija nije imala
  vremenski ovisnu logiku (npr. smanjiti/promijeniti poziciju ako do roka ostaje malo).

## Za sljedećeg Kripto bota
1. **Prvi dan štiti kapital:** cilj je +1 %, a svaki krug košta ~0,5–0,7 %. Ne trguj
   altcoinima sa spreadom > 0,1 %, ne pokreći strategiju koja nije prošla backtest i
   dry-run, i provjeri vrednovanje cijena prije prvog naloga.
2. **Trguj rijetko i samo uz jasan signal** (npr. trend 60 min + 15 min u istom smjeru),
   s TP-om koji je bar 3× trošak kruga. Minutni momentum na BTC/ETH/SOL gubi.
3. **Prodaj čim cilj dosegneš** (`target_equity`) — to je bio dobar dio v4.
4. **Ne oslanjaj se na buduće sesije:** pravila vezana uz rok (izlaz, smanjenje rizika)
   ugradi u `strategy.py`, jer pokretač ne mora raditi svaka 2 sata.
5. Ako je bot ispod cilja, a rok blizu, "sve na jednu kartu" je zadnja opcija, ne prva;
   bolje ga je izbjeći tako da kapital od starta ne padne ispod ~$99,5.
