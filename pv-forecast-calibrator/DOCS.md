# PV Forecast Calibrator 2.0

## Prognoza krok po kroku

O 04:20 aplikacja zapisuje pełną prognozę na bieżący dzień. Pobieranie trwa najpóźniej do snapshot_deadline, domyślnie 04:45. Encja sun.sun musi potwierdzić, że dzisiejszy wschód dopiero nastąpi. Próbka nie jest pobierana ponownie w południe.

Modele i wagi początkowe:

| Model | Wartość | Waga |
|---|---|---:|
| FPV | Forecast.Solar | 15% |
| SPV | Solcast estimate | 15% |
| SPV L | Solcast estimate10 | 25% |
| SPV H | Solcast estimate90 | 2% |
| SPV/L | średnia SPV i SPV L | 25% |
| SPV L/H | średnia SPV L i SPV H | 10% |
| SPV/H | średnia SPV i SPV H | 8% |

Wynik bez śniegu to suma iloczynów prognoza * współczynnik * waga, podzielona przez sumę wag dostępnych modeli. Współczynniki startują od 1. Brak jednego modelu wyłącza tylko jego udział i zależne od niego średnie; brak wszystkich źródeł uniemożliwia zapis. Wartości ujemne, NaN, unknown i unavailable są odrzucane. Źródło musi mieć dzisiejszy znacznik aktualizacji i jednostkę kWh.

Po zamknięciu dnia każdy model otrzymuje iloraz rzeczywista produkcja / poranna prognoza. Bieżący iloraz ma wagę 1,5, historia zanika o decay na każdy dzień kalendarzowy. Współczynnik jest ograniczony do 0,2-3, zgodnie z odzyskanym kodem Node-RED. Nowszy algorytm uzupełnia oryginalną ocenę spójności ilorazów o błąd skorygowanej prognozy w kWh, liczony przed wykorzystaniem wyniku tego dnia do nauki. Przeszacowanie ma mnożnik overprediction_penalty, domyślnie 2. Stare wagi są wygładzane z nowymi w proporcji 35/65; zaufanie do historii rośnie przez siedem wcześniejszych prawidłowych ilorazów.

Przykład: model stale przewiduje 40 kWh, a produkcja wynosi 20 kWh. Uczy się współczynnika około 0,5. Przy prognozie 10 kWh i produkcji 20 kWh może nauczyć się około 2. Nie ma limitu zmiany wyniku o 1 kWh i nie ma przełączania wyniku na surowy SPV. Współczynniki nie gwarantują trafności przy nagłej zmianie warunków.

## Odczyt końcowej produkcji

settlement_time wynosi domyślnie 23:00. Zamknięcie następuje także nie wcześniej niż 30 minut po zapisanym zachodzie. Wymagany jest bieżący prawidłowy odczyt produkcji. Jeśli wieczorem encja jest unavailable, stare maksimum z południa nie jest zatwierdzane jako pełny dzień.

Niepotwierdzone dni są odzyskiwane z historii Home Assistant, z ponowieniami co 15 minut. Dziedziczony odczyt poprzedniej daty i reset następnej daty są pomijane. Ostatni stan w historii musi być liczbowy. Historia nie pozwala wykryć wszystkich awarii, np. sensora, który zatrzymał się na poprawnej liczbie bez zgłoszenia niedostępności.

## Pamięć śniegu

- snow_enabled - włączenie obsługi, domyślnie true.
- snow_weather_entity - encja weather.*, domyślnie weather.forecast_dom. Stany snowy i snowy-rainy zapisują opady.
- snow_auto_clear - automatyczne kasowanie pamięci, domyślnie true.
- snow_clear_production_percent - wymagana produkcja jako procent zwykłej porannej prognozy, domyślnie 50%.
- snow_history_days - zakres odzyskiwania opadów z historii po uruchomieniu, domyślnie 7 dni.

Przykład: zwykła prognoza 29 kWh, pamięć śniegu aktywna. Wynik publikowany wynosi dokładnie 1 kWh przez cały aktywny stan śniegu, nawet jeśli rzeczywista produkcja już przekroczyła 1 kWh. Wewnętrznie zachowywane jest 29 kWh. Po skasowaniu pamięci publikowany wynik wraca do zapisanej zwykłej prognozy.

Jeśli podczas zalegania śniegu nie ma jeszcze prawidłowej porannej próbki, nadal publikowane jest 1 kWh. Bez wewnętrznej zwykłej prognozy automatyczne kasowanie jest zablokowane do poprawnego pobrania w następnym oknie; nadal działa kasowanie ręczne.

Ręczna obsługa: przełącznik „Śnieg zalega na panelach”, sugerowany identyfikator switch.pv_forecast_calibrator_snow_cover. ON zapisuje zaleganie, OFF kasuje je. Nowe rzeczywiste zgłoszenie opadów może ponownie włączyć pamięć. Stary odtworzony komunikat MQTT nie wykonuje polecenia.

Automatyczne kasowanie wymaga produkcji >= ustawiony procent zwykłej porannej prognozy, przed ograniczeniem za śnieg. Dodatkowo od początku bieżącego lokalnego dnia nie mogą być zarejestrowane nowe opady śniegu. Bieżąca pogoda musi być dostępna, bez śniegu; jeśli zawiera znacznik czasu, nie może być starszy niż 6 godzin. Brak danych blokuje kasowanie. Dla 29 kWh i 50% próg kasowania wynosi 14,5 kWh. Próg jest liczony z zamrożonej porannej prognozy, nie z bieżącego Solcast.

Zmiana pogody na cloudy, mróz, odwilż oraz restart same w sobie nie kasują pamięci. Dane temperatury i deszczomierza nie są potrzebne do ustalonego kryterium. Pamięć śniegu jest trwała w /data/state.json. Po przerwie aplikacja sprawdza historię encji pogody; wymaga to dostępności jej historii w Recorder. Jeśli historia nie zawiera opadów, które wystąpiły przed instalacją lub poza okresem odczytu, należy ręcznie włączyć pamięć.

Informacja snowy opisuje pogodę, nie faktyczne pokrycie paneli. Stała prognoza 1 kWh i kryterium odzyskania produkcji są regułami użytkownika. Nie wyznaczają fizycznej grubości śniegu ani tempa topnienia. Dni dotknięte śniegiem pozostają w pomiarach błędu, ale nie są używane do uczenia współczynników dni bez śniegu.

Śnieg może zmienić aktualnie publikowany wynik w ciągu dnia, ale nie odświeża bazowych prognoz. W historii zachowywany jest pierwotny poranny wynik do uczciwego obliczania błędu. Wyłączenie pamięci w południe nie poprawia wstecznie porannej prognozy.

## Aktualizacja i reset

Wersja 2.0 jednorazowo odrzuca historię uczenia wersji 1.x i startuje od powyższych wag oraz współczynników 1. Nowe uczenie jest zachowywane po restartach. Aktualizacja po porannym oknie oznacza missing_snapshot do następnego poprawnego pobrania rano.

reset_history_on_start usuwa uczenie i maksimum produkcji, zachowuje pamięć śniegu, a następnie zapisuje w konfiguracji off. Śnieg należy kasować osobnym przełącznikiem. Dawne opcje max_downward_correction_kwh, max_upward_correction_kwh, minimum_training_days, minimum_validation_days i validation_window_days są akceptowane dla zgodności przy aktualizacji, ale nie wpływają na nowy algorytm. Można usunąć je z YAML.

## Encje i logi

Zachowano identyfikatory dotychczasowych sensorów wyniku, korekty, wag, produkcji poprzedniego dnia i błędu. Dodano siedem sensorów współczynników oraz przełącznik pamięci śniegu. weighted_forecast_today_kwh to średnia ważona przed współczynnikami; forecast_today_kwh to wynik po współczynnikach i ewentualnym ograniczeniu śnieżnym. correction_today_kwh jest różnicą między nimi.

Dodatni błąd oznacza przeszacowanie, ujemny niedoszacowanie. MAE 7/30 dni używa zweryfikowanych porannych wyników z ostatnich 7/30 dni kalendarzowych względem najnowszego potwierdzonego dnia. Liczba kompletnych dni obejmuje również dni śnieżne; atrybut clean_training_days podaje liczbę dni użytych do uczenia.

Stany: starting - wagi początkowe; weighted - współczynniki z lokalnej historii; snow - aktywne ograniczenie śnieżne; missing_snapshot - brak porannej próbki; source_error - brak poprawnego odczytu potrzebnego do pobrania. Żaden z tych stanów nie deklaruje osiągnięcia gwarantowanej dokładności.

INFO zapisuje ustawienia, startowe wagi, poranną próbkę z modelami, wagami i współczynnikami, zatwierdzenie produkcji i zmiany pamięci śniegu. DEBUG dodaje każdy cykl, odczyty produkcji i pakiet MQTT. Błędy braku danych są zgłaszane, ale powtarzające się identyczne komunikaty są ograniczane.
