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

Databáze PostgreSQL běží pouze v Dockeru a její data zůstávají v pojmenovaném
svazku Compose.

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
