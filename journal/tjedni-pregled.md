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
