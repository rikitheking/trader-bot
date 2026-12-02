# Wishlist

Što bi strategu pomoglo, a smije samo predložiti (alati, izvori podataka,
promjene pravila). Vlasnik odlučuje.

| datum | prijedlog | zašto |
| --- | --- | --- |

## 2026-12-02 18:35 UTC – lažna smrt zbog otvorenog naloga kupnje

`guard.bot_view` oduzima nominalu otvorenih naloga kupnje od gotovine, ali ne dodaje njihovu vrijednost (ni djelomično napunjeni dio dok ga nema u pozicijama). Kod poluge ($9.900 nalog uz $100 vrijednosti) to daje vrijednost ≈ −$9.800 na jednu anketu i trenutnu smrt (dogodilo se u 18:28:50). Prijedlog: otvorene naloge kupnje vrednovati kao pozicije po nominali (ili ih ne oduzimati dok nisu napunjeni), a smrt potvrditi tek na dvije uzastopne ankete bez otvorenih naloga. Također: kod smrti `close_all` ide samo ako `base_view` ima pozicije, pa je djelomično napunjena pozicija ostala otvorena dok je izvršitelj nije ponovno pokrenuo.
