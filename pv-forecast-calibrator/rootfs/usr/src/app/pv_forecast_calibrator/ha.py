from __future__ import annotations

from datetime import datetime
import math
from typing import Any
from urllib.parse import quote


def parse_numeric_state(payload: dict[str,Any]) -> float | None:
	try:
		value=float(str(payload.get("state","")).replace(",","."))
	except (TypeError,ValueError):
		return None
	if not math.isfinite(value) or value < 0:
		return None
	return value


def history_maximum(payload: list[list[dict[str,Any]]]) -> float | None:
	values=[]
	for series in payload:
		for item in series:
			value=parse_numeric_state(item)
			if value is not None:
				values.append(value)
	return max(values) if values else None


class HomeAssistantClient:
	def __init__(self,session,token: str,base_url: str="http://supervisor/core/api"):
		self.session=session
		self.base_url=base_url.rstrip("/")
		self.headers={"Authorization":f"Bearer {token}","Content-Type":"application/json"}

	async def get_state(self,entity_id: str) -> dict[str,Any]:
		url=f"{self.base_url}/states/{quote(entity_id,safe='')}"
		async with self.session.get(url,headers=self.headers) as response:
			response.raise_for_status()
			return await response.json()

	async def history_max(self,entity_id: str,start: datetime,end: datetime) -> float | None:
		return history_maximum(await self.history_states(entity_id,start,end))

	async def history_states(self,entity_id: str,start: datetime,end: datetime):
		url=f"{self.base_url}/history/period/{quote(start.isoformat(),safe='')}"
		params={
			"end_time":end.isoformat(),
			"filter_entity_id":entity_id,
			"minimal_response":"",
			"no_attributes":"",
			"significant_changes_only":""
		}
		async with self.session.get(url,headers=self.headers,params=params) as response:
			response.raise_for_status()
			return await response.json()

	async def history_complete_production(self,entity_id,start,end):
		payload=await self.history_states(entity_id,start,end)
		items=[]
		for series in payload:
			for item in series:
				stamp=item.get('last_updated') or item.get('last_changed')
				if not stamp:
					continue
				when=datetime.fromisoformat(stamp.replace('Z','+00:00'))
				# Do not import an inherited reading from yesterday or tomorrow's reset.
				if when.astimezone(start.tzinfo).date() == start.date() and when < end:
					items.append((when,item))
		if not items:
			return None
		items.sort(key=lambda pair:pair[0])
		if parse_numeric_state(items[-1][1]) is None:
			return None
		return history_maximum([[item for _,item in items]])
