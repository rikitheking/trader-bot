# Tjedni pregled

Svaki petak nakon zatvaranja: `python3 -m bot.weekly`. Uspoređuje se s držanjem QQQ-a od istog trenutka (za Kripta i s BTC-om).

## Tjedan 7.–11. 12. 2026

| Bot | Tjedan | Držanje QQQ | Razlika |
|---|---|---|---|
| Trend (4. život od 11. 12.) | $100 → $96.20 (−3,8 %) | $101.21 | −$5.01 |
| Profi (od 9. 12.) | $100 → $100.90 (+0,9 %) | $98.05 | +$2.85 |
| Kripto (od 7. 12.) | $100 → $97.62 (−2,4 %) | $98.20 (BTC $97.18) | −$0.58 (BTC +$0.44) |

Nadogradnje ovaj tjedan:
- Trend: pravilo bez dnevnih ciljeva, smrt 10 % ispod vrha (vlasnik 10. 12.).
- Trend: stop 12 %, fraction 0.98, najviše 3 trejda.
- Kripto: jedna kratka sesija dnevno.
- Raniji kraj sesije računa se kao greška.
- Filtar smjera testiran, nije bolji pa je isključen.

## Tjedan 14.–18. 12. 2026

Pregled je napisan 20. 12., jer je petkov pregled propao zbog tjednog limita korištenja.

| Bot | Tjedan | Držanje QQQ | Cijeli život | Držanje QQQ (život) |
|---|---|---|---|---|
| Trend (4. život od 11. 12.) | $96.20 → $98.44 (+2,3 %) | $94.10 | $100 → $98.44 (−1,6 %) | $99.17 |
| Profi (od 9. 12.) | $100.90 → $102.45 (+1,5 %, ALKS još otvoren) | $98.87 | $100 → $102.45 (+2,5 %) | $97.14 |
| Kripto (3. život od 7. 12.) | $97.62 → $97.62 (0 %) | $96.26 (BTC $88.04) | $100 → $97.62 (−2,4 %) | $97.76 (BTC $85.06) |

Problemi tjedna:
- 15. 12.: sesije Trenda i Profija stale su zbog greške pretplate. Trendov izvršitelj vodio je pokretač do zatvaranja.
- 16. 12.: 5-satni limit, pa Trend taj dan nije trgovao.
- 16. 12. u 19:14 UTC: tjedni limit (do 20. 12. u 2:00 UTC). Trend i Profi 17. i 18. 12. nisu trgovali. Profijev ALKS ostao je otvoren preko noći, iako plan to ne dopušta.

Nadogradnje od zadnjeg pregleda:
- 12. 12.: automatsko oživljavanje mrtvog bota sutradan (`bot.revive`). Godišnji test s oživljavanjem na jednom računu (`bot.lives --chain`). Uvjet 5 u PRAVI-RACUN.md.
- 13. 12.: vikend test 16 varijanti Trenda. Nijedna nije bolja od sadašnje, pa postavke ostaju.
- 14. 12.: pravilo hitne zaštite. Privremena promjena vrijedi samo do zatvaranja, a onda se vraćaju dokazane postavke.
- Postavke Trenda ovaj tjedan nisu mijenjane.

## Tjedan 21.–25. 12. 2026

Pregled je napisan 27. 12. Petkov zakazani zadatak i krugovi pokretača od 24. do 27. 12.
stigli su s ~3 dana kašnjenja, pa 24. 12. (skraćeni dan burze) nijedan bot nije trgovao.
25. 12. burza je bila zatvorena.

| Bot | Tjedan | Držanje QQQ | Cijeli život | Držanje QQQ (život) |
|---|---|---|---|---|
| Trend (4. život od 11. 12.) | $98.46 → $101.17 (+2,8 %) | $98.52 | $100 → $101.17 (+1,2 %) | $107.17 |
| Profi (od 9. 12.) | $101.30 → $100.11 (−1,2 %) | $101.32 | $100 → $100.11 (+0,1 %) | $103.63 |
| Kripto (3. život od 7. 12.) | $97.62 → $97.62 (0 %) | $96.20 (BTC $98.23) | $100 → $97.62 (−2,4 %) | $103.65 (BTC $97.57) |

Problemi tjedna:
- Trend je trgovao samo 23. 12. (TQQQ +2,8 %, novi vrh). 21. i 22. 12. krugovi pokretača kasnili
  su (22. 12. tek u 17:08 UTC, prekasno za ORB), a 24. 12. je propušten zbog kašnjenja zadataka.
- Profi: 22. 12. zatvoren ALKS (−0,52R, držan od 16. 12. bez plana za noćenje); 23. 12. USAR −1,03R,
  TQQQ +0,99R.
- Kripto: 0 naloga, swing čeka proboj 30-dnevnog vrha.

Ispravak alata (27. 12.): `bot.weekly` je cijene za cijeli život uzimao iz istog spremnika kao
za tjedan. Za život koji je počeo više od 4 dana prije tjedna usporedba je bila kriva. Popravljeno
(provjera: isti rezultat sa svježim i dijeljenim spremnikom za Trend, Profi i Kripto).
Ispravljeni brojevi za pregled 14.–18. 12. (život do 18./20. 12.):
- Profi: držanje QQQ **$103.68**, ne $97.14. Profi ($102.45) je bio **lošiji** od QQQ-a za $1.23, a ne bolji.
- Kripto: držanje QQQ **$105.18**, ne $97.76; BTC **$97.00**, ne $85.06.
- Trend ($99.17) i pregled 7.–11. 12. nisu bili pogođeni.

Nadogradnje ovaj tjedan:
- 24. 12.: `bot/export_diag.py` (samo čitanje) i neovisna dijagnostika sva tri bota za vlasnika
  (ZIP s CSV-ovima, logovima i PDF sažetkom). Strategije nisu mijenjane.
- 27. 12.: popravak usporedbe u `bot.weekly` (gore).
- Postavke Trenda, Profija i Kripta nisu mijenjane.
