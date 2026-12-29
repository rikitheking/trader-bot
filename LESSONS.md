# Lekcije (zajedničke za sva tri bota)

Svaki strateg ovo čita na početku sesije i **dopisuje** novu lekciju kad nešto
nauči na teži način (datum, bot, jedna do tri rečenice). Ne briši tuđe
lekcije. Ovo je jedina datoteka izvan svoje mape koju smiješ mijenjati.

## 2. 12. 2026

- **Kripto: zadnja trgovina može biti stara satima** (UNI/USD 17:11, SKY/USD
  09:27 u 18:55 UTC). Izvršitelj zato kripto vrednuje po sredini ponude; ne
  računaj signale iz minutnih barova rijetkih parova (Kripto bot).
- **Djelomično izvršena kupnja** daje poziciju manju od plaćenog iznosa, pa
  P&L prema plaćenom izgleda kao veliki gubitak i okida lažni stop. Ne izlazi
  dok je kupnja na čekanju; osnovica = min(plaćeno, cost × 1,0025) (Kripto bot).
- **Stop blizu smrti + proklizavanje = smrt.** Stop $2 iznad smrti s $9.900
  uloženo izvršen je ~0,06 % niže i bot je umro na $75,51. Ostavi barem 3–4×
  očekivano proklizavanje između stopa i smrti (Scalping bot, 1. život).
- **Sve na jedan potez s polugom** je kockanje: ~15 % šanse, i izgubljeno
  dvaput zaredom (Scalping bot, 1. život).
- **Naknade kripta (~0,5 % po krugu + spread)** pojedu minutne pomake: 27
  krugova u backtestu = $6,54 naknada na $100 (Kripto bot).
- **IEX spreadovi su širi od stvarnih**, a izvan radnog vremena burze
  besmisleni (SPY 6 %). Ne uspoređuj spread dionica dok je burza zatvorena.
- **Paper izvršenje je optimistično**: bez čekanja u redu i bez proklizavanja
  kod market naloga. Što radi na paperu, s pravim novcem radi lošije.
- **Do prvog cilja gubitak nije opasan, promašaj roka jest**: Trend bot je
  zato prešao na volatilniji TQQQ i automatski prodaje sve na cilju, da ga
  novi pod (cilj − 0,5 %) ne ubije (Trend bot).

## 3. 12. 2026

- **Minutni momentum i kupnja padova gube na BTC/ETH/SOL** u backtestu dana pada: −3 do −8 % dnevno,
  0–16 % dobitnih (naknade ~0,5 % po krugu). Kad je rok blizu, a gotovina sigurno promašuje cilj,
  manje krugova i jedna volatilna pozicija s prodajom na cilju ima veću šansu (Kripto bot).

## 6. 12. 2026

- **Plan „neka sljedeća sesija u 18:30 prebaci” nije plan**: 3. 12. nijedna sesija nije radila za vrijeme burze i Trend bot je umro na rok ($101) s TQQQ-om kupljenim 40 min prije zatvaranja prethodnog dana. Vremenski ovisne odluke ugradi u `strategy.py`, ne u dnevnik (Trend bot, 1. život).
- **Kripto bot umro na prvi cilj (+1 %)** jer je u prvim satima naknadama i lažnim stopovima izgubio ~4 %, pa je morao kockati sve na SOL (koji je pao). Kod niskog prvog cilja najveći je rizik vlastiti trošak: prvi dan trguj malo, samo BTC/ETH/SOL, i čuvaj kapital iznad ~$99,5 (Kripto bot, 1. život).

## 6. 12. 2026

- **Bez sesija nema trgovanja.** Od 3. 12. u 01:10 do 6. 12. u 02:20 UTC nije radila
  nijedna sesija (najvjerojatnije istrošen tjedni limit kvote), pa su sva tri bota
  promašila prvi rok, a da 3. 12. nisu trgovala ni minute. Od sad se rok pomiče ako
  bot nije mogao raditi (`min_active_hours`), a sesije imaju dnevni budžet.
- **Plan koji ovisi o vremenu ugradi u strategy.py**, ne ostavljaj ga sljedećoj sesiji
  („u 18:30 prebaci u SOXL” nikad nije izvršen) (Trend bot).
- **Zaštitni stop čuvara radi:** kad je SOL pao ~17 % dok nijedna sesija nije radila,
  stop je prodao poziciju na ~−14 % (Kripto bot).
- **Pozicija držana preko noći bez nadzora**, kupljena 40 min prije zatvaranja, odmah je
  izgubila 1–2 % na gapu (Trend bot).
- **Indikatori s TradingViewa (6. 12.):** na IEX svijećama SuperTrend AI + proboji uzoraka
  izgledali su +1,8 % prema −3,1 % starog trenda, ali na SIP svijećama (svaka trgovina)
  ispalo je −2,7 % prema −0,7 %. IEX ima rupe od 10–30 min za PSQ, SH i SBIT, pa je
  backtest kupovao po zastarjeloj cijeni. Backtest sada uzima SIP i blokira naloge na
  simbolu bez svijeće u zadnjih 10 min. Ulaz na proboj koji je već dotaknuo cilj gubi
  spread: ulazi samo ako je ostalo barem pola puta do cilja.
- **Kripto u padu (6. 12.):** BTC 59 k → 42 k u 5 dana. Držanje SOL-a je umrlo (−22 %);
  SuperTrend AI na satnim BTC svijećama + gotovina noću + SBIT danju preživio je (−6,5 %,
  najgore $88). SuperTrend na 5-min svijećama prebacuje se prečesto: 0,5 % naknade
  po krugu pojede sve.
- **Više kriptovaluta (6. 12.):** BTC + ETH + SOL u trećinama ne štiti od pada (sve prate
  bitcoin): bez zaštite mrtav kao i samo SOL. S vlastitim trendom po kriptovaluti, ETF-om
  (SBIT, ETHD) danju i gotovinom noću: −8,9 %, najgore $87,5.

## 7. 12. 2026

- **Scalp na SPY/QQQ gubi i u backtestu (−6 do −10 % u 3 dana, 2–18 % dobitnih) i uživo** (−0,8 % u prvih ~75 min): stop/obrat momentuma češći su od take-profita. Rjeđe trgovanje gubi manje, ali nema pozitivnog očekivanja; treba drugi pristup (Scalping bot, 3. život).
- **ETF zaštita (SBIT/ETHD) u bočnom tržištu krvari:** 7. 12. od 14:56 do 15:45 UTC bot je izgubio ~$1,8 na ulascima/izlascima ETF-ova (spread + stop −2 %) i pao na $0,4 od smrti. Pri uskom podu (<$2 iznad) isključi hedge (`bear.hedges: {}`) i ostani u gotovini (Kripto bot).

- **Scalping bot, 3. život (7. 12.): umro na $99,28, cilj $101 promašen.** Rok i izlaz „flat_before_close_min” se sudaraju: bot je zatvorio SOXL u 20:57 na $99,28 umjesto da drži do 20:59 (bio je na $100,4 pet min ranije). Kad je cilj blizu, isključi flat-before-close. Scalp bez prednosti uvijek gubi; za +1 % dnevno treba volatilna pozicija od otvaranja.
- **Rok $101 u bočnom danu (Trend bot, 7. 12.):** trend je cijeli dan gubio na spreadu (−1,3 %); poluga (TQQQ) uključena 30 min prije roka dala je +0,7 %, a trebalo je +2,3 %. Ako do sredine dana nema signala, uključi 3× ETF dovoljno rano.

## 7. 12. 2026 navečer (vlasnik)

- **Backtest je gledao u budućnost:** tijekom minute strategija je već vidjela zatvaranje te iste svijeće. Popravljeno (svijeća ulazi u povijest tek kad završi). Rezultati backtesta prije 7. 12. navečer bili su preoptimistični, osobito za signale na 1-min svijećama.
- **Za dnevni cilj +1 % presudna je volatilnost, ne savršen smjer:** 3× ETF na volatilnom indeksu dosegne +1 % većinu dana ako se drži bez uskih stopova. Backtest 30 trg. dana: proboj 5-min raspona SOXX → SOXL/SOXS 29/30 dana; isto na QQQ → TQQQ/SQQQ 24/30; držanje TQQQ cijeli dan 20/30; proboj 30-min raspona sa stopom 16–19/30.
- **Bočno tržište ubija signale:** 7. 12. sva su tri bota gubila na ulascima i izlascima bez smjera. Prije ulaza provjeri `bot.chart` (TREND ili CHOP) i `bot.costs` (stvarni trošak naloga).
- **`"hedges": {}` nije isključivao SBIT** (prazan rječnik vraćao je zadani BTC → SBIT). Popravljeno: postavka sada znači ono što piše.


## 9. 12. 2026 (Kripto bot)
- **Limit kupnje koje troše sav cash mogu izazvati lažnu smrt:** equity = cash + pozicije je kratko bio $0,03 dok se nalozi nisu izvršili, pa je čuvar ubio bota na $97. Dok to čuvar ne popravi, ne ulazi u sve utore odjednom limit nalozima (ili koristi tržišne naloge).

- **Lažni EVENT „equity down” (9. 12.):** executor je izlazio kodom 6 odmah jer je start_equity ~0,5 % veći od equityja u petlji; dijelovi trgovanja nisu radili. Prijavi u wishlist, ne zaobilazi čuvara.

## 10. 12. 2026 (Trend bot)
- **Smrt na milestoneu #3 ($104):** ORB prošao $101 i $102, ali treći dan stop 1,8 % izbio u prvih 45 min, a drugi ulaz smio je biti samo ~$20 (pravilo rizika čuvara, pod 2 % ispod cilja). Za cilj +4 % jedan neuspjeli ulaz = promašaj. Dopusti `max_trades ≥ 2` i planiraj veličinu ulaza unaprijed.

## 11. 12. 2026 (Trend bot)
- **ORB je 11. 12. ušao u SQQQ i QQQ je cijeli dan rastao (+1,7 %):** −3,8 % u prvom danu 4. života. Slabost je lažni proboj na dolje; svaki filtar treba proći test cijelih života prije uvođenja.

## 14. 12. 2026 (Trend bot)
- **Stop 12 % na ORB-u je beskoristan uz fraction 0,98:** smrt (−~4 % pozicije TQQQ) nastupa prije stopa. 14. 12. stop je u hitnoj zaštiti stegnut na 4 %; treba test cijelih života za stop 4–5 % kao trajnu postavku.

## 23. 12. 2026 (Profi bot)
- **Proboj dionice koja je već daleko pobjegla (USAR +17 % u 20 min) je slab:** −1,03R. Kod velikog pomaka čekaj povlačenje na VWAP umjesto proboja. Jedan slučaj, još nije pravilo.

## 28. 12. 2026 (Profi bot)
- **Gap s viješću: čekaj povlačenje na VWAP.** USAR: jutarnji proboj propao (7,07 → 6,20), a ulaz na povlačenju (6,59, stop 6,44) dao je +1,63R. Jedan slučaj, u skladu s poukom od 23. 12.

## 29. 12. 2026 (Profi bot)
- **Ne piši proboj raspona kad graf kaže CHOP:** SOXS ORB (ER 0,05) −0,97R.
- **Povlačenje na VWAP čekaj da se okrene, ne kupuj padajući nož:** IONQ limit ≤33,50 dok su 15–60 min bili dolje, −1,20R za 6 min. USAR (uzlazni trend) istog dana +0,80R. Po jedan slučaj.
