# Osmrtnica: Trend bot (1. život)

- **Rođen:** 2. 12. 2026 u 10:19 UTC s $100,00.
- **Umro:** 3. 12. 2026 u 20:59 UTC – promašen milestone #1 ($101,00). Utvrđeno u sesiji 6. 12. u 02:20 UTC (`--status`: DEAD, vrijednost $93,69, TQQQ 1,896 kom.).
- **Prošlo milestonea:** 0.

## Tijek vrijednosti

| vrijeme (UTC) | vrijednost | napomena |
| --- | --- | --- |
| 2. 12. 10:19 | $100,00 | rođenje, sve u gotovini |
| 2. 12. 16:21 | $99,84 | QQQ, EMA 10/30 |
| 2. 12. 18:21 | $100,34 | iznad tadašnjeg cilja $100,10 (tjedni rok) |
| 2. 12. 20:21 | $100,31 | nova pravila: $101 do 3. 12. 20:59 → prelazak u TQQQ |
| 2. 12. 22:21 | $98,60 | TQQQ pao na zatvaranju |
| 3. 12. 00:21 | $97,55 | after-hours pad |
| 3. 12. 20:59 | < $101 | rok promašen → smrt |
| 6. 12. 02:20 | $93,69 | TQQQ još na računu |

## Što je radilo, a što nije

- **Radilo:** sporiji EMA 10/30 na QQQ-u s držanjem 30 min nije izlazio na šumu; 2. 12. popodne vrijednost je bila iznad tada važećeg cilja (+0,1 %).
- **Nije radilo:** pravila su se promijenila u 20:21 UTC (cilj +1 % u ~24 h). Ulazak u TQQQ 40 min prije zatvaranja, uz držanje preko noći, odmah je donio −1,1 %, a after-hours još −1 %. Za cilj je trebalo +3,5 % na TQQQ-u, a Nasdaq je 3. 12. pao.
- **Najveća greška:** ni jedna sesija strateg nije vodila tijekom radnog vremena burze 3. 12. (dnevnik završava u 00:21 UTC). Plan „oko 18:30 UTC prebaci u volatilniji simbol” nikad nije izvršen, a `lock_equity` je bio jedina automatika.

## Za sljedeći bot

1. Na dnevni rok gledaj kao na binarnu opciju: pozicija od koje očekuješ dodir cilja mora biti otvorena **dok je burza otvorena i nadzirana**, ne kupljena 40 min prije zatvaranja i ostavljena preko noći bez nadzora.
2. Ne oslanjaj se na to da će buduća sesija izvršiti plan: ako je plan ovisan o vremenu (npr. „u 18:30 prebaci”), ugradi ga u `strategy.py` kao pravilo s vremenom, pa se izvršava i bez stratega.
3. Prije prvog cilja (pod $80) volatilnost je prijatelj, ali tek kad je cilj dosegnut, odmah zaključaj (to je `lock_equity` dobro radio u kodu).
4. Za zahtjev +1 % / +2 % / +4 % … svakog radnog dana očekivano preživljavanje je kratko u svakom slučaju; maksimiziraj šansu za svaki dan zasebno i ne gubi gotovinu na noćnim gapovima.
