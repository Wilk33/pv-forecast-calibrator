from __future__ import annotations

import asyncio
from datetime import datetime
import json
import logging
import os
from pathlib import Path

import aiohttp

from . import __version__
from .config import AppConfig
from .ha import HomeAssistantClient
from .mqtt import MqttPublisher
from .runtime import ForecastRuntime
from .startup import reset_history_if_requested
from .storage import JsonStateStore
from .supervisor import SupervisorClient


OPTIONS_PATH=Path("/data/options.json")
STATE_PATH=Path("/data/state.json")
LOGGER=logging.getLogger(__name__)


def load_options(path: Path=OPTIONS_PATH) -> dict:
	value=json.loads(path.read_text(encoding="utf-8"))
	if not isinstance(value,dict):
		raise ValueError("Options file root must be an object")
	return value


async def run():
	options=load_options()
	config=AppConfig.from_options(options)
	logging.basicConfig(
		level=getattr(logging,config.log_level,logging.INFO),
		format="%(asctime)s %(levelname)s %(name)s: %(message)s"
	)
	LOGGER.info("Uruchomienie PV Forecast Calibrator %s",__version__)
	LOGGER.info(
		"Konfiguracja: Forecast.Solar=%s, Solcast=%s, produkcja=%s, strefa=%s, próbka=%s-%s, zamknięcie=%s, kara_przeszacowania=%.3f, reset_historii=%s, algorytm=7 modeli z korekcją mnożnikową",
		config.forecast_solar_entity,
		config.solcast_entity,
		config.production_entity,
		config.timezone.key,
		config.snapshot_time.isoformat(timespec="minutes"),
		config.snapshot_deadline.isoformat(timespec="minutes"),
		config.settlement_time.isoformat(timespec="minutes"),
		config.calibration.over_penalty,
		config.reset_history_on_start
	)
	LOGGER.info('Śnieg: obsługa=%s, pogoda=%s, prognoza przy śniegu=1 kWh, automatyczne kasowanie=%s po osiągnięciu %.1f%% prognozy bez świeżych opadów',config.snow.enabled,config.snow.weather_entity,config.snow.auto_clear,config.snow.clear_production_percent)
	if any(key in options for key in ('max_downward_correction_kwh','max_upward_correction_kwh','minimum_training_days','minimum_validation_days','validation_window_days')):
		LOGGER.info('Stare limity korekty w kWh i bramki walidacji są nieaktywne w wersji 2.0; współczynniki modeli działają w obu kierunkach')
	token=os.environ.get("SUPERVISOR_TOKEN","")
	if not token:
		raise RuntimeError("SUPERVISOR_TOKEN is missing")
	timeout=aiohttp.ClientTimeout(total=30)
	async with aiohttp.ClientSession(timeout=timeout) as session:
		ha=HomeAssistantClient(session,token)
		supervisor=SupervisorClient(session,token)
		store=JsonStateStore(STATE_PATH)
		await reset_history_if_requested(options,store,supervisor)
		service=await supervisor.mqtt_service()
		LOGGER.info(
			"Konfiguracja MQTT odebrana: host=%s, port=%s, TLS=%s, temat=%s, Discovery=%s",
			service.get("host","core-mosquitto"),
			service.get("port",1883),
			bool(service.get("ssl")),
			config.mqtt_base_topic,
			config.mqtt_discovery_prefix
		)
		commands=asyncio.Queue()
		loop=asyncio.get_running_loop()
		publisher=MqttPublisher(service,config.mqtt_base_topic,config.mqtt_discovery_prefix,config.device_name,lambda covered:loop.call_soon_threadsafe(commands.put_nowait,covered))
		runtime=ForecastRuntime(config,store,ha)
		publisher.connect()
		try:
			publisher.publish_discovery()
			LOGGER.info("Opublikowano konfigurację MQTT Discovery")
			while True:
				now=datetime.now(config.timezone)
				await runtime.tick(now)
				payload=runtime.state_payload(now)
				LOGGER.debug("Pakiet MQTT: %s",payload)
				publisher.publish_state(payload)
				try:
					covered=await asyncio.wait_for(commands.get(),timeout=config.poll_interval_seconds)
					runtime.set_snow_cover(covered,datetime.now(config.timezone))
				except asyncio.TimeoutError:
					pass
		finally:
			LOGGER.info("Zamykanie aplikacji i połączenia MQTT")
			publisher.close()


def main():
	asyncio.run(run())


if __name__ == "__main__":
	main()
