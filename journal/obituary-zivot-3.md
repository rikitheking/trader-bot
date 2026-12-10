# Umrlinica: Trend bot, 3. život (8.–10. 12. 2026)

**Smrt:** 10. 12. 2026 u 20:59 UTC, milestone #3 promašen ($101,78 < $104). Pod je bio $99,96, nije probijen.

**Tijek vrijednosti:** 8. 12. cilj $101 dosegnut (ORB, TQQQ) · 9. 12. u 15:09 cilj $102 dosegnut, pod $99,96, `stop_loss_pct` spušten 12 → 1,8 % · 10. 12. TQQQ kupljen u 14:30, pao ~$1,1, stop 1,8 % izbio u ~15:15 ($100,57), drugi ulaz SQQQ (~$20, ograničen pravilom rizika čuvara) porastao samo do $101,78.

**Što je radilo:** ORB (proboj 5-min raspona QQQ-a) dosegao je +1 % i +2 % u prva dva dana, uz max. 1 nalog dnevno i 0 grešaka. Zaporni pod (−2 %) je držao smrt dalje od pogrešaka.

**Što nije:** Cilj $104 (+4 %) trebao je +2,3 % u jednom danu s pozicijom ograničenom na ~65 % i, nakon stopa, ~$20. Pod 2 % ispod cilja + pravilo rizika 3× ETF-a prisiljava malu poziciju, pa je rok nedostižan nakon prvog neuspjelog ulaza. Backtest `--per-day --floor-pct 2`: samo 7/16 dana prođe, drugi dan života je statistički slab.

**Što bi sljedeći bot trebao drugačije:**
- Cilj raste eksponencijalno (+1, +2, +4 %), a pod 2 % ispod: već treći dan treba pozicija koja se vrati iz stopa. Razmisliti o `max_trades ≥ 2` od početka i širem stopu uz manju poziciju.
- Nakon izbijenog stopa prije 16:00 UTC ima vremena za više pokušaja; veličina drugog ulaza (~$20) ograničena je čuvarom, pa prvi ulaz ne smije gubiti.
- Predložiti vlasniku (wishlist): ublažiti pravilo rizika 3× ETF-a ili pod nakon cilja.
