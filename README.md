# inbox-triage

Automatyczna obsługa skrzynki kontaktowej fikcyjnego sklepu górskiego „Halny” w n8n: wiadomości przychodzą mailem (IMAP) albo z formularza na stronie (webhook z kluczem API), lokalny model Bielik nadaje im kategorię, a system odpisuje klientowi, przekazuje sprawę do działu i zapisuje wpis w Postgresie. Wszystko działa lokalnie w Dockerze, więc maile klientów nie wychodzą poza komputer.

## Jak to działa

```mermaid
flowchart TB
    mail["Mail na kontakt@halny.test"] --> A["imap-intake"]
    form["Formularz na stronie"] --> B["contact-webhook"]
    A --> C
    B --> C

    subgraph C["process-message"]
        direction LR
        llm["Bielik<br/>(Ollama)"] --> cls["Classify<br/>reguły jako zapas"] --> lim["Limit 24h"] --> dec["Decide"]
    end

    C --> reply["Autoodpowiedź<br/>do klienta"]
    C --> fwd["Przekazanie<br/>do działu"]
    C --> log[("email_log<br/>Postgres")]

    C -. błąd .-> E["error-handler"]
    E --> admin["Mail do admina"]
```

Projekt składa się z czterech przepływów (pliki w `workflows/`):

- `imap-intake` odbiera maile ze skrzynki kontakt@halny.test i zamienia je na wspólny format JSON.
- `contact-webhook` przyjmuje `POST /webhook/contact`, sprawdza klucz w nagłówku `X-API-Key` i waliduje dane.
- `process-message` to część wspólna dla obu wejść. Klasyfikuje wiadomość, decyduje, co z nią zrobić, a potem odpisuje, przekazuje ją do działu i zapisuje w logu.
- `error-handler` wysyła maila do admina, gdy któryś przepływ się wysypie. W mailu są nazwa przepływu, węzeł, treść błędu i link do wykonania.

Oba wejścia przekazują do `process-message` wiadomość w tym samym kształcie: `source`, `from`, `subject`, `body`, `has_attachments`, `auto_submitted`, `received_at`.

| Kategoria | Dział |
|---|---|
| `complaint` | reklamacje@halny.test |
| `invoice` | ksiegowosc@halny.test |
| `quote_request` | sprzedaz@halny.test |
| `order_status` | tylko autoodpowiedź |
| `other` | tylko autoodpowiedź |

Autoodpowiedź dostaje klient z każdej kategorii, chyba że zadziała ochrona przed pętlą opisana w sekcji o decyzjach projektowych.

## Wymagania

- Docker Desktop albo, na Linuksie, Docker z Compose
- Python 3.12, potrzebny tylko do testów
- Ollama z modelem `SpeakLeash/bielik-11b-v3.1-instruct:Q6_K`. To opcja: bez modelu wiadomości klasyfikują reguły słów kluczowych.

Wersje obrazów są przypięte: n8n 3.5.8, Postgres 16, GreenMail 2.1.18.

## Uruchomienie

1. Skopiuj plik ze zmiennymi i uzupełnij wartości:

   ```powershell
   Copy-Item .env.example .env
   ```

   Hasła i klucze możesz wygenerować tak:

   ```powershell
   python -c "import secrets; print(secrets.token_urlsafe(32))"
   ```

   `N8N_ENCRYPTION_KEY` ustaw raz i potem go nie zmieniaj, bo n8n przestanie odczytywać zapisane credentials. W `MAIL_PASSWORD` nie używaj znaków `:`, `@` ani `,`. GreenMail traktuje je jako separatory na liście użytkowników.

2. Uruchom kontenery:

   ```powershell
   docker compose up -d
   ```

   Przy pierwszym starcie Postgres wykonuje `db/init.sql` i sam tworzy bazę `halny` z tabelą `email_log`. Dzieje się to tylko na pustym wolumenie. Jeśli wolumen już istniał, wgraj skrypt ręcznie:

   ```powershell
   docker compose exec postgres psql -U n8n -d n8n -v ON_ERROR_STOP=1 -f /docker-entrypoint-initdb.d/init.sql
   ```

   (`-U n8n` i `-d n8n` zamień na swoją wartość `POSTGRES_USER` i `POSTGRES_DB`, jeśli są inne.)

3. Otwórz http://localhost:5678 i załóż konto właściciela. Konto zapisuje się tylko w lokalnej bazie.

4. Utwórz credentials:

   - IMAP: użytkownik kontakt@halny.test, hasło `MAIL_PASSWORD`, host `greenmail`, port 3143, SSL/TLS wyłączone
   - SMTP: użytkownik kontakt@halny.test, hasło `MAIL_PASSWORD`, host `greenmail`, port 3025, SSL/TLS wyłączone, STARTTLS wyłączony
   - Postgres: host `postgres`, port 5432, baza `halny`, użytkownik i hasło z `.env`, SSL: Disable
   - Header Auth: nazwa `X-API-Key`, wartość `WEBHOOK_API_KEY` z `.env`

   `greenmail` i `postgres` to nazwy serwisów z `docker-compose.yml`, czyli adresy, pod którymi n8n widzi te usługi wewnątrz Dockera. Z twojego komputera są one dostępne pod `localhost:3025` (SMTP), `localhost:3143` (IMAP) i `localhost:5433` (Postgres).

5. Zaimportuj cztery pliki z `workflows/` (Import from File).

6. Po imporcie:

   - przypisz credentials w węzłach, które ich używają,
   - w węzłach Execute Workflow wybierz ponownie `process-message`, bo ID przepływów u ciebie będą inne niż w plikach,
   - w ustawieniach `imap-intake`, `contact-webhook` i `process-message` ustaw Error Workflow na `error-handler`.

7. Opublikuj przepływy w tej kolejności: `process-message`, `contact-webhook`, `imap-intake`. Opublikowany przepływ może wywołać tylko opublikowany podprzepływ.

8. Opcjonalnie pobierz model:

   ```powershell
   ollama pull SpeakLeash/bielik-11b-v3.1-instruct:Q6_K
   ```

   n8n łączy się z Ollamą na hoście pod adresem `host.docker.internal:11434`.

## API webhooka

`POST http://localhost:5678/webhook/contact`

Nagłówki: `X-API-Key: <klucz>` i `Content-Type: application/json`. Body ma trzy pola i wszystkie są wymagane:

```json
{"from": "jan.kowalski@klient.test", "subject": "Cena hurtowa kijków", "body": "Ile kosztuje 40 par kijków przy zakupie hurtowym?"}
```

| Kod | Kiedy | Odpowiedź |
|---|---|---|
| 200 | poprawne zgłoszenie | `{"status":"ok","ticket_id":"T-0021","category":"quote_request"}` |
| 400 | brak pola albo zły adres | `{"status":"error","errors":["from: pole wymagane"]}` |
| 403 | brak klucza albo zły klucz | `Authorization data is wrong!` |
| 422 | niepoprawny JSON | format n8n: `code`, `message`, `hint` |
| 500 | błąd wewnętrzny | `{"message":"Error in workflow"}`, bez szczegółów (te idą do admina) |

Przykład z curl (bash, Git Bash, Linux, macOS):

```bash
curl -X POST http://localhost:5678/webhook/contact \
  -H "X-API-Key: <klucz z .env>" \
  -H "Content-Type: application/json" \
  -d '{"from": "jan.kowalski@klient.test", "subject": "Cena hurtowa kijków", "body": "Dzień dobry, ile kosztuje 40 par kijków trekkingowych przy zakupie hurtowym?"}'
```

W Windows PowerShell `curl` jest aliasem innego polecenia, a cudzysłowy w JSON-ie łatwo się tam psują, więc prościej użyć `Invoke-RestMethod`. Klucz jest czytany prosto z `.env`, a body idzie jako bajty UTF-8, żeby polskie znaki doszły bez zmian:

```powershell
$key = (Select-String -Path .env -Pattern '^WEBHOOK_API_KEY=(.*)$').Matches[0].Groups[1].Value.Trim()
$body = @{ from = 'jan.kowalski@klient.test'; subject = 'Pytanie o śpiwór'; body = 'Czy śpiwór Halny Polar -10 wystarczy na zimowy biwak?' } | ConvertTo-Json
Invoke-RestMethod -Method Post -Uri http://localhost:5678/webhook/contact -Headers @{ 'X-API-Key' = $key } -ContentType 'application/json; charset=utf-8' -Body ([Text.Encoding]::UTF8.GetBytes($body))
```

## Testy

W `tests/cases/` jest 19 scenariuszy end-to-end: 13 idzie mailem przez GreenMail, 6 przez webhook.

```powershell
python -m venv .venv
.venv\Scripts\python -m pip install -r tests\requirements.txt
.venv\Scripts\python tests\run_tests.py
```

Na Linuksie i macOS zamiast `.venv\Scripts\python` jest `.venv/bin/python`. Cały przebieg trwa kilka minut. Gdy któryś przypadek nie przejdzie, skrypt kończy się kodem różnym od zera.

Z opcją `--classifier llm` albo `--classifier rules` każda sprawdzana wiadomość musi mieć w kolumnie `classified_by` wskazany mechanizm. Bez opcji ta kolumna nie jest sprawdzana.

Jak działa runner:

- do tematu każdej wiadomości dopisuje unikalny znacznik, np. `[t7f3a-01]`, i po nim szuka jej wpisu w logu,
- czeka na wpis w `email_log` (najdłużej 60 s),
- porównuje kolumny z polem `expected` w pliku przypadku,
- przez IMAP sprawdza, czy odpowiedź i przekazanie naprawdę doszły do skrzynek.

Z Bielikiem wynik to 19/19. Bez Ollamy, na samych regułach, też 19/19. Raport z ostatniego przebiegu jest w `tests/results.md`.

Testy złapały już prawdziwe błędy. Pierwszy przebieg dał 17/19: mail z pustym tematem kończył się błędem bazy (NULL w kolumnie `subject`), a nagłówek `Auto-Submitted: no` był traktowany jak wiadomość automatyczna, więc klient nie dostawał odpowiedzi. Później, przy wyniku 19/19, okazało się, że model po cichu nie działał. Ollama odrzucała każde zapytanie z polem `format`, a zielony wynik dawały reguły zapasowe. Dlatego powstała opcja `--classifier`: z `--classifier llm` taka sytuacja kończy się czerwonym testem.

Uwaga: przed każdym przypadkiem runner usuwa z `email_log` wpisy nadawców testowych, żeby limit 24h z poprzednich przypadków nie psuł wyników. Uruchamiaj go więc tylko na lokalnej instancji.

## Decyzje projektowe

- Zamiast prawdziwej skrzynki jest GreenMail. Testy są przez to powtarzalne, nie ma w nich prawdziwych danych i wszystko zostaje na komputerze. Szyfrowanie jest wyłączone, bo serwer działa lokalnie. Przy prawdziwej skrzynce byłby IMAP na porcie 993 i SMTP na 465 albo 587, z TLS.
- Oba wejścia wywołują ten sam podprzepływ `process-message`. Logika jest w jednym miejscu, więc webhook dostał całą obsługę bez dodatkowej pracy.
- Decyzję podejmuje jeden węzeł (`Decide`), a działania są w osobnych węzłach. Log musi znać jednocześnie `replied` i `forwarded_to`, a poza tym taki podział łatwiej przetestować.
- Ochrona przed pętlą autoresponderów ma kilka warstw. System nie odpisuje, gdy:
  - wiadomość ma nagłówek `Auto-Submitted` z wartością inną niż `no` (RFC 3834),
  - nadawca to adres w rodzaju noreply@, mailer-daemon@ albo postmaster@,
  - nadawca jest z domeny sklepu,
  - ten adres dostał już autoodpowiedź w ciągu ostatnich 24 godzin.
- Log:
  - jest w osobnej bazie `halny`, żeby dane sklepu nie mieszały się z wewnętrznymi tabelami n8n,
  - kolumna z adresem nazywa się `sender`, bo `from` to słowo kluczowe SQL,
  - indeks `(sender, received_at)` jest pod zapytanie o limit 24h,
  - nie ma w nim treści maila. Do statystyk i limitu nie jest potrzebna, a jej przechowywanie to dodatkowy kłopot z RODO.
- Zapytanie o limit dostaje adres nadawcy jako parametr `$1`, więc treść pola `from` nie zmieni samego SQL-a. To ochrona przed SQL injection.
- Bielik:
  - to polski model do polskiego sklepu i działa lokalnie, więc maile nie trafiają do chmury,
  - wersja Q6_K, bo jakość jest prawie taka jak w Q8, a model mieści się w 16 GB,
  - `temperature: 0` daje powtarzalne wyniki, a `think: false` wyłącza rozpisywanie rozumowania,
  - gdy model nie odpowie albo odpowie bez sensu, klasyfikują reguły, więc poczta działa także bez niego,
  - kolumna `classified_by` pokazuje, kto klasyfikował: `llm` albo `rules`.
- Kategorię od modelu sprawdza kod. Cokolwiek model napisze, także po próbie prompt injection w treści maila, dalej trafi tylko jedna z pięciu kategorii.
- Szczegóły błędów dostaje admin mailem, a klient API widzi tylko ogólne 500. Wewnętrzne komunikaty mogłyby pomóc atakującemu.
- Wersje obrazów są przypięte, żeby uruchomienie dało się powtórzyć.

## Ograniczenia

- Węzeł Send Email nie dodaje do autoodpowiedzi nagłówka `Auto-Submitted: auto-replied`. Rekompensuje to limit 24h.
- Brak klucza API daje kod 403, choć pasowałby tu 401. Tak odpowiada sam n8n.
- Odpowiedź 422 przy złym JSON-ie ma format n8n (`code`, `message`, `hint`), inny niż reszta odpowiedzi API.
- Log zapisuje decyzję, a nie potwierdzenie wysyłki. Gałąź logu wykonuje się ostatnia, więc jeśli zapis do logu się nie uda, odpowiedź mogła już wyjść. Admin dostaje wtedy powiadomienie.
- Gałąź logu musi leżeć najniżej na płótnie. n8n wykonuje gałęzie od góry do dołu, a podprzepływ zwraca wynik ostatniego węzła. Jest o tym notatka w samym przepływie.
- Awaria w `process-message` daje dwa maile do admina: jeden z podprzepływu i jeden z przepływu, który go wywołał.
- Załączniki nie są przekazywane do działów. Dział dostaje tylko informację, że były.
- Po każdej zmianie `process-message` trzeba go ponownie opublikować.
- Przepływ błędów reaguje tylko na opublikowane przepływy, nie na ręczne uruchomienia w edytorze.
- Wymuszony format JSON (`format`) w Ollamie 0.40.22 nie działa z Bielikiem (błąd inicjalizacji samplerów), dlatego kategorię weryfikuje kod.
- GreenMail trzyma pocztę w pamięci, więc restart kontenera czyści skrzynki.
- Reguły zapasowe są proste: szukają słów kluczowych, a przy konflikcie wygrywa kategoria sprawdzana wcześniej.

## Licencja modelu

Bielik jest udostępniony na licencji Apache 2.0 z dodatkowymi warunkami użytkowania opisanymi na [bielik.ai/terms](https://bielik.ai/terms).
