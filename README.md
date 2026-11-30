# PV Forecast Calibrator 2.0

Prognoza dziennej produkcji PV z siedmiu modeli, z osobną korekcją każdego modelu, wagami początkowymi odzyskanymi z Node-RED i trwałą pamięcią śniegu. Aplikacja publikuje wynik przez MQTT Discovery. Nie steruje falownikiem ani baterią.

Przy pierwszym uruchomieniu wersji 2.0 poprzednie uczenie jest automatycznie usuwane. Późniejsze restarty zachowują nowe uczenie i pamięć śniegu.

## Liczenie prognozy

1. Przed wschodem słońca zapisywane są Forecast.Solar oraz Solcast estimate, estimate10 i estimate90. Z nich powstają trzy dodatkowe średnie.
2. Każdy model jest mnożony przez własny współczynnik korekcji. Początkowo wszystkie współczynniki wynoszą 1.
3. Wyniki są łączone w średnią ważoną. Wagi początkowe to 15%, 15%, 25%, 2%, 25%, 10%, 8%.
4. Po zakończeniu dnia potwierdzona produkcja aktualizuje współczynniki i wagi. Przeszacowanie jest domyślnie karane dwa razy mocniej niż niedoszacowanie.
5. Gdy pamięć wskazuje zalegający śnieg, publikowany wynik wynosi dokładnie 1 kWh. Zwykła prognoza pozostaje zapisana wewnętrznie do obliczania warunku kasowania.

Usunięto powrót do surowego SPV i ograniczenie korekty do 1 kWh. Korekcja mnożnikowa działa w dół i w górę. Nie jest to identyczna kopia całego przepływu Node-RED: zachowuje jego początkowe wagi, współczynniki i wygładzanie, a ocenę wag uzupełnia o asymetryczny błąd w kWh.

## Śnieg

Stany weather.* snowy oraz snowy-rainy zapamiętują opady. Zmiana pogody na cloudy i restart nie kasują tego stanu. Deszczomierz nie jest wykorzystywany.

Przełącznik MQTT „Śnieg zalega na panelach” pozwala ręcznie zapisać lub skasować pamięć. Automatyczne kasowanie wymaga jednocześnie:

- produkcji co najmniej 50% zwykłej porannej prognozy, przed ograniczeniem za śnieg;
- braku zarejestrowanych nowych opadów śniegu tego dnia;
- dostępnej bieżącej pogody bez opadów śniegu.

Próg procentowy można zmienić. Dni z zalegającym śniegiem nie uczą współczynników dla dni bez śniegu. Stałe 1 kWh jest wartością zastępczą zadaną przez użytkownika. Nie jest pomiarem pokrycia paneli ani fizycznym modelem topnienia.

## Instalacja i aktualizacja

Dodaj repozytorium https://github.com/Wilk33/pv-forecast-calibrator do sklepu aplikacji Home Assistant. Wymagane są MQTT, encje prognozy, dzienna produkcja PV i sun.sun. Dla śniegu ustaw weather.forecast_dom lub inną encję weather.*.

Jeśli aktualizacja nastąpi po porannym oknie, pierwsza prognoza nowego algorytmu pojawi się następnego ranka. Aplikacja nie zastępuje brakującej porannej prognozy danymi z południa.

Pełne ustawienia, znaczenie encji i ograniczenia opisuje [dokumentacja dodatku](pv-forecast-calibrator/DOCS.md). Oryginalny odzyskany fragment pozostaje w [reference/node-red](reference/node-red/update-errors-and-weights.js).

## Sprawdzenie kodu

python -m unittest discover -s tests -v

python tools/sync_runtime.py

python -m compileall -q pv_forecast_calibrator pv-forecast-calibrator/rootfs/usr/src/app/pv_forecast_calibrator

Test wykonywalnego kodu Node-RED wymaga Node.js. Testy sprawdzają logikę i symulowane odpowiedzi HA. Nie zastępują sprawdzenia rzeczywistej prognozy na kolejnych dniach ani instalacji na HAOS.

Próba chronologiczna na zapisanym zbiorze tests/fixtures/local_history.json, po pierwszych 5 dniach historii, obejmuje 15 dni. Daje MAE 5,203 kWh dla algorytmu ważonego i 2,228 kWh dla surowego SPV; koszt asymetryczny wynosi odpowiednio 7,029 i 3,493. Ten krótki zbiór nie potwierdza przewagi dokładności nowej wersji nad SPV. Nie był użyty do dobierania parametrów w tej aktualizacji. Obliczenie można odtworzyć poleceniem python tools/backtest.py. Nie obejmuje ono obsługi śniegu, bo zbiór nie ma oznaczeń opadów ani pokrycia paneli.

## Źródła

- [Home Assistant Weather - stany pogody](https://www.home-assistant.io/integrations/weather/)
- [Home Assistant Sun](https://www.home-assistant.io/integrations/sun/)
- [pvlib - wymagania fizycznego modelu zalegania śniegu](https://pvlib-python.readthedocs.io/en/stable/reference/generated/pvlib.snow.coverage_nrel.html)
