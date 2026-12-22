# Příručka správce Klády

Příručka popisuje správu kládičů, jejich zařazení do jednotlivých ročníků a
načítání závodů a výsledků z ORISu.

## Přihlášení do administrace

Otevřete `/admin/` na adrese, kde běží aplikace, a přihlaste se správcovským
účtem. Lokálně je to obvykle <http://localhost:8000/admin/>.

## Přidání kládiče

1. V administraci otevřete **Kládiči** a zvolte **Přidat Kládiče**.
2. Zadejte registrační číslo a klikněte na **Načíst z ORISu**.
3. Zkontrolujte doplněné ORIS ID, jméno a příjmení. Přezdívku můžete zadat nebo
   upravit ručně.
4. Klikněte na **Uložit**.

Načtení z ORISu doplní identifikační údaje, samo ale kládiče neuloží. Údaje
zkontrolujte a uložte formulář. Pokud ORIS člověka nenajde nebo není dostupný,
ověřte registrační číslo a zkuste načtení později.

Po uložení kládiče můžete v jeho detailu zvolit **Načíst výsledky z ORISu**.
Vyberte období a zařaďte úlohu do fronty. ORIS nejprve vrátí závody, na které
byl kládič přihlášen; aplikace pak pro každý nalezený závod stáhne úplné
výsledky, ale uloží pouze výsledek vybraného kládiče. Po načtení přepočítá klády
v dotčených závodech podle výsledků uložených v aplikaci. Závody už musí být
v aplikaci naimportované; pokud některý chybí, úloha to uvede mezi chybami a
skončí s chybami.

## Úprava kládiče a ročního členství

V seznamu **Kládiči** otevřete záznam, který chcete upravit. Jméno, příjmení,
přezdívku nebo registrační údaje změňte v horní části formuláře. Změny potvrďte
uložením.

V části **Zařazení do soutěže podle roku** je samostatný řádek pro každý
soutěžní rok:

- **Soutěžní rok** určuje, kterého ročníku se záznam týká.
- **Zařazen do soutěže** určuje, zda se kládič do výpočtů daného roku zahrnuje.
- Bez řádku pro daný rok kládič v tomto ročníku nesoutěží.

Pro přidání další sezóny přidejte v tabulce nový řádek. Při vyřazení z ročníku
zrušte zaškrtnutí **Zařazen do soutěže** nebo odstraňte příslušný řádek. Po
uložení se přepočítají klády v závodech daného roku, ve kterých má
kládič uložený výsledek. Přepočet používá uložená data a nevolá ORIS.

Výsledky z ORISu se ukládají všem kládičům evidovaným v aplikaci, i když pro
některý rok nejsou zařazeni do soutěže. Změna členství jejich uložené výsledky
nesmaže.

## Ruční načtení závodů a výsledků

1. V administraci otevřete **Synchronizace ORIS**.
2. Klikněte na **Spustit synchronizaci ORIS**.
3. Vyplňte **Od data** a **Do data** ve formátu `RRRR-MM-DD`.
4. Klikněte na **Zařadit synchronizaci**.

Úloha se zpracovává na pozadí. V seznamu synchronizací sledujte stav a zprávu o
průběhu; po dokončení jsou k dispozici souhrn změn a případné chyby. Naráz může
být aktivní jen jedna synchronizace. Ručně zadané období není omezené
automatickým rozsahem, takže lze načíst i celý minulý rok.

Stav úlohy může být **Ve frontě**, **Probíhá**, **Dokončeno**,
**Dokončeno s chybami** nebo **Selhalo**. Při chybě otevřete záznam úlohy a
zkontrolujte pole **Chyby**.

Ruční synchronizace načte závody a kategorie z ORISu, výsledky evidovaných
kládičů a přepočítá klády. Zpracovávají se individuální závody OB. Štafety,
družstva, etapové závody, dlouhodobé žebříčky, kempy, školení a podobné
disciplíny jsou vynechány. Výsledky budoucích závodů se nestahují.

Pokud úloha skončí s chybami nebo selže, otevřete její záznam a přečtěte si
pole **Chyby**. Rozsah lze bezpečně spustit znovu; uložené výsledky se
synchronizují podle aktuálního stavu v ORISu.

## Automatická synchronizace

Plánovač zařazuje synchronizaci každé pondělí ve 2:00 v časovém pásmu
`Europe/Prague`. Výchozí období sahá 10 dní zpět a 7 dní dopředu. Závody v
budoucnosti se do výsledků nestahují.

## Pravidla soutěže

### Zařazení do ročníku

Zařazení kládiče do soutěže se nastavuje zvlášť pro každý rok v jeho detailu.
Počáteční rok soutěže a minimum závodů pro pořadí lze upravit v **Nastavení
soutěže**. Počáteční rok je nastaven na 2025 a minimum na 5 závodů. Výsledky
před počátečním rokem zůstávají uložené, ale nezapočítávají se do veřejných
ročních statistik.

### Kláda za závod

- Kláda se může udělit pouze v kategorii, ve které nastoupili alespoň tři
  kládiči zařazení do soutěže v daném roce.
- Diskvalifikovaný závodník získá kládu, pokud nastoupil a kategorie splňuje
  podmínku alespoň tří nastoupených členů soutěže.
- Kláda za nejpomalejší platný čas se udělí jen tehdy, když po odečtení
  diskvalifikovaných zůstávají alespoň tři závodníci s platným časem.
- DNS se nepovažuje za nastoupení, nezapočítá se do účasti ani nepomáhá splnit
  limit tří závodníků.

Minimum pěti závodů slouží pouze ke kvalifikaci do ročního pořadí. Započítávají
se různé závody, ve kterých kládič nastoupil v kategorii splňující podmínku tří
členů soutěže. DNS se nepočítá; diskvalifikace po nastoupení ano. Členové pod
limitem se zobrazují v části **Zatím bez kvalifikace**, bez pořadí a Indexu.
Stále se počítají mezi tři závodníky potřebné pro kládu za konkrétní závod.

### Roční pořadí

Index Kládiče se počítá jako počet klád dělený počtem započítaných závodů.
Nižší Index znamená lepší umístění. Při shodném Indexu rozhoduje vyšší počet
závodů; při další shodě nižší počet klád za diskvalifikaci.

## Kde najít výsledky

Veřejné pořadí je dostupné na úvodní stránce aplikace. Rozbalovací seznam
umožňuje přepnout soutěžní rok. Aktuální rok je označen jako probíhající.
Kliknutím na počet klád nebo závodů u kládiče otevřete odpovídající přehled pro
vybraný rok.
