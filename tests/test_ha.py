from datetime import datetime,timezone
import unittest

from pv_forecast_calibrator.ha import HomeAssistantClient,history_maximum,parse_numeric_state


class HomeAssistantParserTests(unittest.TestCase):
	def test_numeric_state_accepts_decimal_comma(self):
		self.assertEqual(parse_numeric_state({"state":"12,34"}),12.34)

	def test_numeric_state_rejects_unavailable_negative_and_nan(self):
		for value in ("unavailable","unknown","nan","inf","-1"):
			with self.subTest(value=value):
				self.assertIsNone(parse_numeric_state({"state":value}))

	def test_history_maximum_ignores_invalid_states(self):
		payload=[
			[
				{"state":"unknown"},
				{"state":"1.5"},
				{"state":"unavailable"},
				{"state":"12.7"},
				{"state":"3.0"}
			]
		]

		self.assertEqual(history_maximum(payload),12.7)

	def test_empty_history_has_no_maximum(self):
		self.assertIsNone(history_maximum([[]]))


class HistoryCompletenessTests(unittest.IsolatedAsyncioTestCase):
	async def read(self,items):
		client=HomeAssistantClient(None,'test')
		async def history(*args):
			return [items]
		client.history_states=history
		return await client.history_complete_production('sensor.pv',datetime(2026,11,30,4,20,tzinfo=timezone.utc),datetime(2026,12,1,0,0,tzinfo=timezone.utc))

	async def test_inherited_previous_day_and_midnight_reset_are_excluded(self):
		actual=await self.read([
			{'state':'49','last_updated':'2026-11-29T23:55:00+00:00'},
			{'state':'5','last_changed':'2026-11-30T12:00:00+00:00'},
			{'state':'25','last_changed':'2026-11-30T19:00:00+00:00'},
			{'state':'0','last_updated':'2026-12-01T00:00:00+00:00'}
		])
		self.assertEqual(actual,25)

	async def test_unavailable_terminal_read_does_not_confirm_noon_maximum(self):
		actual=await self.read([
			{'state':'5','last_changed':'2026-11-30T12:00:00+00:00'},
			{'state':'unavailable','last_changed':'2026-11-30T22:00:00+00:00'}
		])
		self.assertIsNone(actual)


if __name__ == "__main__":
	unittest.main()
