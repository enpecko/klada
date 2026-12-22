# klada
Aplikace pro sledování klád ve hře Kláda podle výsledků ORIS.

## Lokální spuštění

1. Zkopíruj `.env.example` do `.env`.
2. Spusť Docker Desktop.
3. V kořenové složce repozitáře spusť:

   ```powershell
   docker compose up --build
   ```

4. Otevři <http://localhost:8000>.

Django administrace bude na <http://localhost:8000/admin/>. Při prvním spuštění
si vytvoř administrátorský účet příkazem:

```powershell
docker compose exec web python manage.py createsuperuser
```

Databáze PostgreSQL a Redis běží v Dockeru a data obou služeb zůstávají v
pojmenovaných svazcích Compose. Služby `worker` a `beat` zajišťují úlohy na
pozadí a týdenní plán.

Veřejné pořadí zobrazuje vždy jeden soutěžní rok. Výběr obsahuje aktuální rok
(označený jako probíhající) a starší roky, pro které jsou v aplikaci uložené
započítané výsledky. Počty klád a závodů i jejich detailní přehledy odpovídají
vybranému roku.

## Automatická a ruční synchronizace ORIS

Každé pondělí ve 2:00 (čas Europe/Prague) se automaticky načtou závody od 10 dní
zpět do 7 dní dopředu. Výsledky budoucích závodů se nestahují. Rozsah lze změnit
proměnnými `ORIS_AUTO_SYNC_PAST_DAYS` a `ORIS_AUTO_SYNC_FUTURE_DAYS` v `.env`.

Ruční synchronizaci spustíš v Django administraci v části **Synchronizace ORIS**.
Zadej období a zařaď úlohu do fronty. Přehled ukazuje stav, průběh, souhrn změn
a případné chyby. Ruční rozsah není omezen automatickým 10denním / 7denním oknem.
Současně může běžet jen jedna ORIS synchronizace.

Po změně kódu nebo závislostí znovu sestav služby a aplikuj databázové migrace:

```powershell
docker compose up --build -d
docker compose exec web python manage.py migrate
```

Výpis běhu pracovníka a plánovače zobrazíš takto:

```powershell
docker compose logs -f worker beat
```

## Import závodů z ORISu

Import pro vybrané období spusť z kořenové složky repozitáře:

```powershell
docker compose exec web python manage.py import_oris_events --datefrom 2025-09-01 --dateto 2025-09-07
```

Obě data jsou povinná a používají formát `RRRR-MM-DD`. Import načítá pouze OB
(`sport=1` v ORIS API) a lze jej bezpečně opakovat; závody a kategorie se
aktualizují podle ORIS ID. Výsledky závodníků se tímto příkazem nestahují.

## Synchronizace výsledků a výpočet klád

```powershell
docker compose exec web python manage.py sync_oris_results --datefrom 2026-01-01 --dateto 2026-12-01
```

Příkaz načítá ORIS výsledky po týdnech, páruje je na evidované hráče a po každém
závodu přepočítá klády podle aktuálních výsledků. Využívá disciplínu z kalendáře
ORIS: nestahuje výsledky štafet (ID 5 a 15), družstev (ID 6), dlouhodobých
žebříčků (ID 10), školení a seminářů (ID 12), etapových závodů (ID 13) ani
tréninkových kempů a soustředění (ID 17 a 20). Import závodů přeskočí všechny
tyto disciplíny ještě před načtením detailu. Případné dříve udělené klády z
vyloučených akcí se při synchronizaci odstraní. Parametr `--disciplines-only`
aktualizuje disciplíny a přepočítá klády bez stahování výsledků.

```powershell
docker compose exec web python manage.py sync_oris_results --datefrom 2026-01-01 --dateto 2026-12-01 --disciplines-only
```
