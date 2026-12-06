# trader-bot: Trend bot i Scalping bot

Igra preživljavanja za trading bota. Bot ima virtualnih **$100** na Alpaca
**paper** računu (lažni novac, prave cijene) i sam odlučuje kada i čime trguje:
dionicama dok je američka burza otvorena, kriptom 0–24. Ako izgubi previše ili
ne stigne do cilja na vrijeme, gasi se.

Nije financijski savjet. Paper trading: nijedan pravi dolar nije u igri.

## Pravila

| pravilo | vrijednost |
| --- | --- |
| start | $100 |
| smrt | vrijednost ispod $80 (−20 %), u bilo kojem trenutku |
| milestone | svakih 7 dana od rođenja: barem $100 + 10 × 2ⁿ⁻¹ centi, inače smrt |
| tempo | najviše 10 naloga u minuti, provjera svakih 6 sekundi, 24/7 |
| dionice / ETF | samo dok je burza otvorena, bez naknade, od $1 |
| kripto | 0–24, naknada 0,25 % po nalogu, od $10 |
| zabranjeno | opcije, shortanje, margina, više novca nego što ima |

Milestoni: tjedan 1 $100,10 · 2 $100,20 · 3 $100,40 · 4 $100,80 · 5 $101,60 ·
6 $103,20 · 7 $106,40 · 8 $112,80 · 9 $125,60 · 10 $151,20 · 11 $202,40.
Rastu eksponencijalno, pa je smrt ugrađena u igru. Pitanje je koliko dugo
preživi.

## Trend bot, Scalping bot i Kripto bot

| | **Trend bot** (korijen repozitorija) | **Scalping bot** (mapa `fast/`) | **Kripto bot** (mapa `crypto/`) |
| --- | --- | --- | --- |
| račun | Alpaca paper `PA3KCFCXB` | Alpaca paper `PA3YJ6HZV` | Alpaca paper `PA3KK5R1Z` |
| otkucaj | svakih 6 s | svake 1 s, povijest cijena po sekundama | svake 2 s, minutni grafovi |
| osnovna strategija | trend na minutnim grafovima | scalping SPY/QQQ | minutni momentum na svim kripto/USD parovima |
| radi | 0–24 (kripto noću, ako ga strateg uključi) | samo dok je burza dionica otvorena | 0–24, samo kripto |
| pokretač | „Trend bot pokretač”, svaka 2 sata | „Scalping bot pokretač”, 9:20, 11:20, 13:20, 15:20 po New Yorku | „Kripto bot pokretač”, svaka 2 sata |
| okruženje | Default | trader-bot-scalping (`BOT_HOME=fast`) | trader-bot-crypto (`BOT_HOME=crypto`) |

Svi kreću s $100 i umiru ispod $80. Od 3. 12. svi imaju dnevne ciljeve $101, $102, $104, $108 …
do 20:59 UTC, a svaki dosegnuti cilj (minus 0,5 %) postaje njihova nova smrt. Trend i Scalping bot
imaju rokove samo radnim danima, Kripto bot svaki dan. Scalping bot je u drugom životu (prvi je umro
na $75,51 nakon izazova $200 u danu). Natječu se tko dulje preživi. Upute stratega Scalping bota su u [fast/STRATEGIST.md](fast/STRATEGIST.md), a Kripto bota u
[crypto/STRATEGIST.md](crypto/STRATEGIST.md).

## Štedljivi način rada (od 6. 12.)

- **Jedan pokretač za sva tri bota** („Botovi pokretač”), na Haiku 5.5 s niskim
  razmišljanjem. Postupak je u [LAUNCHER.md](LAUNCHER.md); odluke donose skripte
  `bot/overview.py` (komu treba sesija) i `bot/budget.py` (dnevni budžet).
- **Stratezi na Sonnet 5.5 sa srednjim razmišljanjem.**
- **Dnevni budžet $15** za sve sesije stratega zajedno (`budget/<datum>.json`).
- **Rokovi se pomiču** kad bot nije mogao raditi dovoljno (`min_active_hours`:
  4 h za botove s dionicama, 12 h za Kripto bota).

## Kako radi

- **Pokretač** je Claude sesija koju zakazani zadatak budi svaka 2 sata. Ona
  pokrene novu sesiju stratega s ovim repozitorijem, pospremi prethodnu i
  ugasi raspored kad bot umre.
- **Strateg** (Claude) pročita dnevnik, rezultate, tržište i vijesti, odluči
  treba li strategiju zadržati ili promijeniti, zapiše odluku u dnevnik i pusti
  izvršitelja da trguje do kraja svoja 2 sata, a svakih 5 minuta pogleda
  rezultat i po potrebi prilagodi strategiju. Postupak je u
  [STRATEGIST.md](STRATEGIST.md).
- **Izvršitelj** (`bot/executor.py`) vrti strategiju svakih 6 sekundi i svaki
  nalog šalje kroz **čuvara** (`bot/guard.py`), koji provodi pravila iz
  `rules.json`. Strateg smije mijenjati strategiju, ali ne i čuvara ni pravila.
- **Lease** (`bot/lease.py`) pazi da dvije sesije nikad ne trguju istovremeno.

Bot je jedini koji smije trgovati na tom paper računu. Na rođenju čuvar zapiše
koliko je na računu bilo iznad $100 (`state/genesis.json`) i od toga računa
botov novac.

## Datoteke

| datoteka | što |
| --- | --- |
| `rules.json` | pravila igre (mijenja samo vlasnik) |
| `bot/` | čuvar, izvršitelj, Alpaca klijent, lease, pregled tržišta |
| `strategy/strategy.py`, `strategy/params.json` | strategija; mijenja je strateg |
| `state/` | rođenje, status (živ, milestoni), lease, memorija strategije |
| `logs/<datum>.jsonl` | svaki nalog i stanje svake minute (UTC) |
| `journal/<datum>.md` | strategove odluke i razlozi |
| `journal/wishlist.md` | što bi strateg htio, a smije samo predložiti |
| `journal/obituary.md` | nastaje kad bot umre |

## Naredbe

```bash
python3 -m bot.executor --status                 # živ? vrijednost, sljedeći milestone
python3 -m bot.market SPY QQQ BTC/USD ETH/USD    # brzi pregled tržišta
python3 -m bot.executor --dry-run                # odluka bez slanja naloga
```

Trebaju `APCA_API_KEY_ID` u okruženju i Alpaca secret kao mrežni secret
okruženja (za `paper-api.alpaca.markets` i `data.alpaca.markets`).

## Zaustavljanje

Reci Claudeu „stop” ili ugasi zakazane zadatke „Trend bot pokretač” i „Scalping bot pokretač”.
Analiza i nova verzija: dnevnik, logovi i `journal/obituary.md`, pa promjene
u strategiji ili pravilima.
