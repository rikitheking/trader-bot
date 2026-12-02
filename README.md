# trader-bot

Igra preživljavanja za trading bota. Bot ima virtualnih **$10** na Alpaca
**paper** računu (lažni novac, prave cijene) i sam odlučuje kada i čime trguje.
Ako izgubi previše ili ne stigne do cilja na vrijeme, gasi se.

Nije financijski savjet. Paper trading: nijedan pravi dolar nije u igri.

## Pravila

| pravilo | vrijednost |
| --- | --- |
| start | $10 |
| smrt | vrijednost ispod $8 (−20 %), u bilo kojem trenutku |
| milestone | svakih 7 dana od rođenja: barem $10 + 2ⁿ⁻¹ centi, inače smrt |
| tempo | najviše 10 naloga u minuti, provjera svakih 6 sekundi |
| što smije | US dionice i ETF-ovi, u frakcijama |
| što ne smije | opcije, kripto, shortanje, margina, više novca nego što ima |

Milestoni: tjedan 1 $10,01 · 2 $10,02 · 3 $10,04 · 4 $10,08 · 5 $10,16 ·
6 $10,32 · 7 $10,64 · 8 $11,28 · 9 $12,56 · 10 $15,12 · 11 $20,24. Rastu
eksponencijalno, pa je smrt ugrađena u igru. Pitanje je koliko dugo preživi.

## Kako radi

- **Strateg** (Claude) se pokreće svaki sat dok je burza otvorena, 9:35–15:35
  po New Yorku (15:35–21:35 po našem vremenu), radnim danima. Pročita dnevnik,
  rezultate, tržište i vijesti, odluči treba li strategiju zadržati ili
  promijeniti, zapiše odluku u dnevnik i pusti izvršitelja da trguje do kraja
  sata. Postupak je u [STRATEGIST.md](STRATEGIST.md).
- **Izvršitelj** (`bot/executor.py`) vrti strategiju svakih 6 sekundi i svaki
  nalog šalje kroz **čuvara** (`bot/guard.py`), koji provodi pravila iz
  `rules.json`. Strateg smije mijenjati strategiju, ali ne i čuvara ni pravila.
- **Lease** (`bot/lease.py`) pazi da dvije sesije nikad ne trguju istovremeno.

Bot je jedini koji smije trgovati na tom paper računu. Na rođenju čuvar zapiše
koliko je na računu bilo iznad $10 (`state/genesis.json`) i od toga računa
botov novac.

## Datoteke

| datoteka | što |
| --- | --- |
| `rules.json` | pravila igre (mijenja samo vlasnik) |
| `bot/` | čuvar, izvršitelj, Alpaca klijent, lease, pregled tržišta |
| `strategy/strategy.py`, `strategy/params.json` | strategija; mijenja je strateg |
| `state/` | rođenje, status (živ, milestoni), lease, memorija strategije |
| `logs/<datum>.jsonl` | svaki nalog i stanje svake minute |
| `journal/<datum>.md` | strategove odluke i razlozi, po satu |
| `journal/wishlist.md` | što bi strateg htio, a smije samo predložiti |
| `journal/obituary.md` | nastaje kad bot umre |

## Naredbe

```bash
python3 -m bot.executor --status                  # živ? vrijednost, sljedeći milestone
python3 -m bot.market SPY QQQ                     # brzi pregled tržišta
python3 -m bot.executor --dry-run --minutes 0.2   # odluka bez slanja naloga
```

Trebaju `APCA_API_KEY_ID` u okruženju i Alpaca secret kao mrežni secret
okruženja (za `paper-api.alpaca.markets` i `data.alpaca.markets`).

## Zaustavljanje

Reci Claudeu „stop” ili ugasi zakazani zadatak. Analiza i nova verzija:
dnevnik, logovi i `journal/obituary.md`, pa promjene u strategiji ili pravilima.
