# Prelazak na pravi račun (vlasnik, 11. 12.)

Vlasnik: "Kad budeš siguran da bot radi, javi pa ćemo najbolju taktiku prebaciti na
pravi račun s 100 € i neka trejda. Toliko mogu izgubiti, ali cilj je zaraditi."

Dok vlasnik izričito ne potvrdi prelazak, sve ostaje na papirnatim računima.
Kod trguje samo na `paper-api.alpaca.markets` (`bot/alpaca.py`). Pravi ključ vlasnik
upisuje sam u postavke okruženja, nikad u chat.

## Kad javljam da je spremno (sve mora vrijediti)

1. Ista taktika, bez promjene postavki, radi na papiru **najmanje 20 trgovačkih dana**.
   Svaka promjena postavki brojanje vraća na nulu.
2. U tih 20 dana je **iznad $100** i **bolja od držanja QQQ-a** od istog dana
   (`python3 -m bot.weekly --since <datum>`).
3. **Bez tehničkih grešaka** zadnjih 10 dana: izvršitelj nije pao, nije bilo
   propuštenih dana ni pogrešnih naloga.
4. Trejdovi na papiru **odgovaraju simulatoru** za iste dane (isti smjer i ulaz, razlika
   u rezultatu samo od cijene izvršenja).
5. **Test cijele godine**, dopunjen 12. 12.:
   - Jedan račun s oživljavanjem sutradan, kako bi radio pravi račun
     (`python3 -m bot.lives --days 365 --chain`): jasno bolji od držanja QQQ-a i u plusu u
     obje polovice godine.
   - Životi od po $100 (`--days 365 --start-every 10`): tipičan život ne završi ispod $100.

   Trend 12. 12.:
   - jedan račun $100 → $168 (QQQ +3 %); prva polovica +9 %, druga +54 %; najveći pad ~30 %;
   - životi tipično $101, bolji od QQQ-a samo u 13 od 26.

   Prolazi, ali tijesno: zarada dolazi uglavnom iz razdoblja jakih padova.
6. Taktika radi i uz ograničenja pravog malog računa:
   - **Gotovinski račun:** novac od prodaje je slobodan tek sutradan, pa je moguć
     najviše 1 trejd dnevno. Za račun s polugom ispod $25.000 vrijedi pravilo dnevnog
     trgovanja (PDT), pa ga ne koristimo.
   - **Veći spread i proklizavanje:** test s `--stock-spread-pct 0.05`.

## Što treba provjeriti prije prelaska

- Otvara li Alpaca pravi račun rezidentu Hrvatske i uz koje uvjete:
  minimalni polog, konverzija EUR u USD, naknade.
- Smije li mali ulagač iz EU kupovati američke ETF-ove s polugom (TQQQ/SQQQ).
  Pravila EU (PRIIPs/KID) to kod europskih brokera obično ne dopuštaju. Ako ne
  smije, treba zamjena (npr. obična dionica/ETF bez poluge ili europski ETP s polugom),
  a za nju novi test.
- Porez na kapitalnu dobit u Hrvatskoj. Prijava je obveza vlasnika.
- Čuvar na pravom računu: smrt na 10 % ispod vrha (na $100 najviše −$10 po životu,
  osim kod skoka cijene preko noći ili na otvaranju).

## Stanje

- 27. 12.: Nitko nije blizu. Trend: postavke iste od 14. 12. (9 dana burze), ali je trgovao samo
  3 dana (14., 15. i 23. 12.). Od 14. 12.: $96.20 → $101.17 (+5,2 %), a QQQ +5,7 %, pa uvjet 2 nije
  ispunjen. Uvjet 3 nije ispunjen: 16.–18., 21., 22. i 24. 12. izvršitelj nije radio (limiti i kašnjenje
  zadataka). Profi $100.11, lošiji od QQQ-a ($103.63). Kripto $97.62, bez trejda od 10. 12.
  Ispravak: zapis od 20. 12. ("Profi bolji od QQQ-a, $97.14") bio je kriv zbog greške u `bot.weekly`
  (popravljeno 27. 12.). Točno je QQQ $103.68, pa je Profi tada bio lošiji od QQQ-a.
- 20. 12.: Trend ima tek 2 dana trgovanja s istim postavkama (14. i 15. 12.). Od 16. do 18. 12. nije trgovao zbog
  limita korištenja. Uvjet 3 (10 dana bez tehničkih grešaka) nije ispunjen: 15. i 16. 12. sesije su stale.
  Profi $102.45, bolji od QQQ-a ($97.14), ali ima tek 6 dana trgovanja. Kripto još nije trgovao.
  Nitko još nije blizu.
- 12. 12.: Trend tijesno prolazi uvjet 5 (vidi gore). Brojanje 20 dana kreće 14. 12. ako se
  postavke ne mijenjaju.
- 11. 12.: počelo brojanje. Trend (4. život, od 11. 12.) $96.20. Profi $100.90.
  Kripto $97.62. Još nitko nije blizu.
