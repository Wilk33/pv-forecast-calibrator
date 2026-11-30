## 2.0.0

- Restore the recovered Node-RED starting weights, per-model multiplicative correction and weight smoothing.
- Always publish the corrected weighted combination. Remove raw-SPV fallback and fixed kWh correction caps.
- Score causal corrected errors in kWh with a stronger penalty for overprediction.
- Discard legacy learning once on upgrade; preserve subsequent learning across restarts.
- Require pre-sunrise capture, same-day forecast metadata and a valid evening production read before settlement.
- Retry incomplete production history and tolerate partial forecast sources.
- Add persistent snow memory from weather states and history, a manual MQTT switch and a mandatory 1 kWh published forecast while snow memory is active. Retain the normal forecast internally for automatic clearing.
- Automatically clear snow memory after at least 50% of the normal morning forecast is produced, with no fresh snowfall that local day and valid current weather.
- Keep snow-affected days out of normal model learning and preserve issued morning forecasts for error measurement.
- Expose all seven correction factors and retain existing forecast sensor identities.

# Historia zmian

## 1.2.0

- Zastąpiono pojedynczy kandydat SPV modelem zespołowym wykorzystującym wszystkie siedem prognoz.
- Dodano dynamiczne wagi oparte na błędzie w kWh, zaniku historii i większej karze za przeszacowanie.
- Dodano kroczącą walidację całego modelu ważonego względem najlepszego dopuszczonego wariantu SPV.
- Dodano korektę resztkową prognozy ważonej z osobnymi limitami w dół i w górę.
- Dodano encję prognozy ważonej i siedem encji wag modeli.
- Rozszerzono zapis stanu oraz logi o prognozę ważoną i wagi modeli.

## 1.1.0

- Dodano korektę prognozy w górę z osobnym konfigurowalnym limitem.
- Zachowano osobny limit korekty w dół oraz bramkę jakości MAE i kosztu asymetrycznego.
- Dodano jednorazową opcję wyczyszczenia całej historii i stanu algorytmu przy uruchomieniu.
- Po wykonaniu resetu aplikacja automatycznie zapisuje opcję resetu jako wyłączoną przez API Supervisora.
- Rozszerzono log uruchomienia o oba limity korekty i stan opcji resetu.

## 1.0.1

- Naprawiono przejmowanie końcowej produkcji poprzedniego dnia przed opóźnionym resetem licznika dziennego.
- Odzyskiwanie produkcji z historii zaczyna się od godziny porannej próbki zamiast od północy.
- Istniejące rekordy z wersji 1.0.0 są uzgadniane z historią Home Assistant i dopiero po potwierdzeniu trafiają do uczenia.
- Rozbudowano logi INFO o konfigurację, poranną próbkę, postęp uczenia, bramkę jakości, uzgodnienie historii i zamknięcie dnia.
- Rozbudowano logi DEBUG o każdy cykl, odczyty produkcji i publikowany pakiet MQTT.

## 1.0.0

- Bezpośredni odczyt Forecast.Solar, Solcast i dziennej produkcji PV.
- Zapis niezmiennej próbki prognozy przed rozpoczęciem produkcji.
- Siedem lokalnie porównywanych modeli prognozy.
- Konserwatywna korekta SPV z karą 2:1 za przeszacowanie.
- Ograniczenie korekty do maksymalnie 1 kWh w dół.
- Test kroczący i automatyczny powrót do surowego SPV.
- Trwała historia oraz odzyskiwanie produkcji po restarcie.
- Dziewięć encji MQTT Discovery bez duplikowania źródeł.
