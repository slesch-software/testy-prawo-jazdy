# Testy na prawo jazdy

Aplikacja webowa do nauki testów na prawo jazdy, zbudowana na oficjalnej bazie pytań Ministerstwa Infrastruktury.

## Co jest w środku
- `index.html` — aplikacja: nauka, egzamin próbny (32 pytania / 74 pkt / próg 68 pkt, limity czasu), powtórka błędów, wyszukiwarka, postępy zapisywane w przeglądarce.
- `data/pytania.json` — baza pytań przerobiona z Excela ministerstwa.
- `data/meta.json` — wersja bazy, data pobrania, suma kontrolna, lista nowych i usuniętych pytań.
- `scripts/convert.py` — zamiana Excela na JSON (`python scripts/convert.py KATALOG.xlsx`).
- `scripts/update.py` — sprawdza gov.pl i pobiera nową bazę, gdy plik się zmieni.
- `.github/workflows/aktualizacja.yml` — uruchamia `update.py` codziennie i zapisuje zmiany do repozytorium.

## Konta kursantów (Supabase)
Bez wpisanego Supabase aplikacja działa w trybie demonstracyjnym (bez logowania).

1. supabase.com → New project (osobny, np. `testy-prawo-jazdy`, region Frankfurt).
2. SQL Editor → New query → wklej `sql/krok1_start.sql` → Run (jeden raz). Potem tak samo `sql/krok2_tryb_darmowy.sql`.
3. Project Settings → API: skopiuj **Project URL** i klucz publiczny (**anon / publishable**) do `SUPABASE_URL` i `SUPABASE_KEY` na początku skryptu w `index.html`. Klucza **secret / service_role** nigdy nie wpisuj do aplikacji.
4. Authentication → URL Configuration: Site URL = adres aplikacji (np. adres GitHub Pages, później własna domena); ten sam adres dodaj w Redirect URLs.
5. Authentication → Emails: polskie treści wiadomości i własny serwer SMTP (wbudowana poczta Supabase wysyła tylko kilka maili na godzinę).
6. Zarejestruj się w aplikacji swoim e-mailem, potwierdź konto, a potem w SQL Editor uruchom:
   `update public.profiles set role = 'admin' where email = 'TWOJ@EMAIL.pl';`
   Po ponownym zalogowaniu w menu pojawi się „Panel administratora” do generowania kodów dla szkół.

Przełącznik „Płatny dostęp” (Panel administratora): domyślnie wyłączony — program jest bezpłatny dla wszystkich zalogowanych. Po włączeniu obowiązują zasady poniżej, a każdy kursant dostaje jeszcze 1 dzień.

Zasady dostępu (gdy płatny dostęp jest włączony): nowe konto ma 1 dzień (24 godziny) pełnego dostępu za darmo. Kod od szkoły dodaje 30/60/90/180 dni, liczonych od końca obecnego dostępu. Dat dostępu nie da się zmienić z przeglądarki — tylko kodem (a później płatnością).

## Uruchomienie na GitHub Pages
1. Utwórz nowe repozytorium i wrzuć do niego całą zawartość folderu (razem z ukrytym folderem `.github`).
2. Settings → Pages → Branch: `main`, folder `/ (root)`.
3. Settings → Actions → General → Workflow permissions: „Read and write permissions”.
4. Actions → „Aktualizacja bazy pytań” → „Run workflow”, żeby sprawdzić, czy działa.

## Multimedia (następny etap)
Filmy w bazie są w formacie `.wmv`, którego przeglądarki nie odtwarzają, więc trzeba je przekonwertować do `.mp4`.
Po wgraniu zdjęć i filmów na serwer wpisz adres folderu w `MEDIA_BASE` na początku skryptu w `index.html`.
