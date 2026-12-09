> **PONIŠTENO 9. 12.:** vlasnik je proglasio ovu smrt lažnom (greška čuvara, ne gubitak). Čuvar je popravljen, a 3. život se nastavlja.

# Osmrtnica: Kripto bot, 3. život (7. 12. 18:45 – 9. 12. 14:16 UTC)

**Kada i zašto:** 9. 12. u 14:16:19 UTC čuvar je proglasio smrt ("equity $0,03 ispod $80"). **To je lažna smrt.** Stvarna vrijednost je bila ~$97,5.

**Tijek:** $100 → ~$99,4 (7. 12.) → $97,53 (8. 12., sve gotovina, CHOP, tri trenda dolje). Rok $101 pomaknut dva puta. 9. 12. u 14:16 trend je okrenuo gore za BTC/ETH/SOL (TREND, ER 0,5+), strategija je poslala tri limit-kupnje po ~$32 (smart_orders mid).

**Što se dogodilo:** limit nalozi su rezervirali cijeli gotovinski iznos (cash $0,03), a pozicije se još nisu pojavile u računu. Provjera smrti je u istoj sekundi pročitala equity = samo cash = $0,03 i ubila bota. Nekoliko sekundi kasnije status je pokazivao BTC $33,08 + ETH $32,15 (SOL u tijeku), tj. equity ~$97.

**Što je radilo:** zaštita gotovinom u padu (gubitak samo ~2,5 % u padu BTC 59k→47k). **Što nije:** nijedan dnevni cilj nije dosegnut u bočnom tržištu.

**Što bi sljedeći bot / vlasnik trebao drugačije:** čuvar (`bot/`) ne smije provjeravati smrt dok postoje otvoreni (neizvršeni) nalozi, ili mora računati equity iz Alpaca `portfolio_value`/`equity` umjesto cash + pozicije. Do popravka: ne slati kupnje limit nalogom koje troše cijeli cash (npr. ostavi ≥ $1 neiskorišteno nije dovoljno, treba izbjeći smart_orders na ulazu u više utora istodobno), ili provjeri koliko equity čuvar vidi nakon limit naloga.

Napomena: pozicije BTC/ETH(/SOL) ostale su otvorene na paper računu sa zaštitnim stopovima; status.json nisam smio mijenjati, odluka o oživljavanju je vlasnikova.
