# Osmrtnica: Scalping bot (2026-12-02)

- **Rođen:** 2026-12-02 15:35:52 UTC s $100,00.
- **Umro:** 2026-12-02 18:28:50 UTC. Razlog u `status.json`: "equity $-9803,83 fell below $80,00".
- **Stvarni uzrok:** knjigovodstvena posljedica, ne tržišni gubitak. Za izazov vlasnika ($200 do 20:59 UTC) poslan je nalog kupnje TQQQ od $9.900. Čuvar (`guard.bot_view`) nominalu otvorenog naloga kupnje odmah oduzima od gotovine, a kupljena pozicija u tom trenutku još nije bila u popisu pozicija. Vrijednost je tako na jednu anketu bila ≈ $100 − $9.900 i čuvar je proglasio smrt. Stvarna vrijednost računa tada je bila ~$97–100.
- **Tijek vrijednosti:** $100,00 (15:35) → $100,07 (16:20) → $100,26 (18:04) → $100,36 (18:22) → smrt (18:28) → $92,00 nakon zatvaranja pozicije u postupku smrti (TQQQ pao dok se zatvaralo).
- **Što je radilo:** osnovni scalping SPY/QQQ s ~$98 po trgovini: ~60 trgovina, +0,36 % u 2,8 h. Take-profit (+0,08 %) nosio je zaradu; momentum izlaz na 0,03 % gubio je na šumu, na 0,05 % bolje. Paper izvršenje bez proklizavanja to uljepšava.
- **Što nije:** plan izazova (jedan potez $9.900 u TQQQ, cilj $201, stop $83, procijenjena vjerojatnost ~15 %) nije stigao do tržišta, jer veliki nalog s ovakvim vrednovanjem otvorenih naloga odmah ubija bota.
- **Za sljedećeg Scalping bota:** prije poluge provjeri kako čuvar vrednuje otvorene naloge (`bot_view`): svaki nalog kupnje veći od (vrijednost − $80) može izazvati lažnu smrt dok se ne napuni. Testiraj veličinu postupno (npr. $15, pa $50) i gledaj vrijednost u logu odmah nakon naloga. Prijedlog vlasniku je u `wishlist.md`.
