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
