# Wishlist

Što bi strategu pomoglo, a smije samo predložiti (alati, izvori podataka,
promjene pravila). Vlasnik odlučuje.

| datum | prijedlog | zašto |
| --- | --- | --- |
| 2026-12-02 | Izvršitelj neka u ctx pozicije označi kao "filling" dok kupnja nije potpuno popunjena (ili neka vrati filled_avg_price/filled_qty) | 19:13 strategija je 2 s nakon kupnje ETH vidjela −2,2 % i prodala; stvarni pad bio je ~0,3 % |
| 2026-12-02 | Limit (maker) nalozi s nižom naknadom | krug na BTC/ETH košta ~0,55 %, od čega 0,5 % naknade; minutni pomaci su često manji |

- (3. 12. 00:35, Kripto) `bot.executor`: `start_equity` dijela uzima se iz Alpacine `market_value`
  (za kripto zna kasniti), a tickovi vrednuju po sredini ponude. Razlika ~0,5 % okida lažni događaj
  "equity down" u prvoj sekundi svakog dijela. Prijedlog: start_equity = prvi tick po sredini ponude.

- (6. 12. 14:25, Kripto) Rođenje 2. života blokirano: `bot/guard.py:81` odbija genesis jer paper račun drži ETH/USD 0,07 ($99,76) od prošle sesije. Treba ručno zatvoriti poziciju (ili vlasnik dopusti genesis uz postojeću poziciju). Strateg ne smije trgovati izvan executora ni mijenjati bot/.

## 9. 12. — HITNO: lažna smrt zbog limit naloga
Provjera smrti (`death_check`) je u 14:16:16 UTC pročitala equity $0,03 jer su tri limit-kupnje (`smart_orders: mid`, ukupno ~$97) rezervirale cijeli cash, a pozicije se još nisu vidjele. Bot je ubijen s pravom vrijednošću ~$97. Molim: čuvar neka računa equity s Alpaca `equity`/`portfolio_value` (ili ponovi provjeru nakon par sekundi / dok ima otvorenih naloga) i oživi 3. život (`status.json` ne smijem mijenjati).

## 9. 12. 16:28 UTC — lažni događaj „equity down ~0,5 % in this chunk”
Izvršitelj izlazi kodom 6 unutar 2 s od početka svakog dijela: `start_equity` (bot/executor.py:317) je ~0,5 % veći od equityja u petlji (vjerojatno drukčije vrednovanje pozicija pri startu), pa uvjet `wake.drop_pct` 0,5 odmah okida. Bot ne može raditi cijele dijelove. Treba popraviti u `bot/` (npr. start_equity uzeti iz prve iteracije petlje) ili vlasnik podigne `wake.drop_pct`.
