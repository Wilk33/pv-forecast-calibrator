from __future__ import annotations

from dataclasses import dataclass,field
from datetime import date,timedelta

from .models import DailyRecord,ForecastSet


MODEL_KEYS=('fpv','spv','spv_l','spv_h','spv_div_l','spv_l_div_h','spv_div_h')
START_WEIGHTS=dict(zip(MODEL_KEYS,(15,15,25,2,25,10,8)))
BASE_TRUST=dict(zip(MODEL_KEYS,(.8,1,1.5,.2,1.5,.8,.5)))


@dataclass(frozen=True)
class CalibrationConfig:
	over_penalty: float=2.0
	# Retained for reading older configuration; per-model factors replace these limits.
	max_downward_correction_kwh: float=1.0
	max_upward_correction_kwh: float=1.0
	decay: float=.93
	minimum_training_days: int=5
	minimum_validation_days: int=3
	validation_window_days: int=30


@dataclass(frozen=True)
class MetricSummary:
	samples: int
	mae: float
	asymmetric_loss: float


@dataclass(frozen=True)
class WalkForwardSample:
	date: str
	actual_kwh: float
	raw_forecast_kwh: float
	weighted_forecast_kwh: float
	corrected_forecast_kwh: float
	correction_kwh: float


@dataclass(frozen=True)
class CalibrationDecision:
	forecast_kwh: float
	correction_kwh: float
	weighted_forecast_kwh: float
	model_weights: dict[str,float]
	mode: str
	raw_metrics: MetricSummary | None
	corrected_metrics: MetricSummary | None
	completed_days: int
	validation_samples: int
	required_validation_samples: int
	candidate_correction_kwh: float
	reason: str
	model_factors: dict[str,float]=field(default_factory=dict)


def asymmetric_loss(actual: float,prediction: float,over_penalty: float) -> float:
	error=prediction-actual
	return abs(error)*(over_penalty if error > 0 else 1)


def _completed(history):
	return sorted((r for r in history if r.actual_kwh is not None and r.actual_verified and not r.snow_affected),key=lambda r:r.date)


def _average(samples,day,decay):
	if not samples:
		return None
	weights=[weight*decay**max(0,(day-date.fromisoformat(stamp)).days) for stamp,value,weight in samples]
	total=sum(weights)
	return None if total <= 0 else sum(sample[1]*weight for sample,weight in zip(samples,weights))/total


def _normalise(weights,forecasts=None):
	weights={key:weight if forecasts is None or getattr(forecasts,key) is not None else 0 for key,weight in weights.items()}
	total=sum(weights.values())
	if total <= 0:
		raise ValueError('Brak dostępnych modeli prognozy')
	return {key:value/total for key,value in weights.items()}


def _learn(history,config):
	factors={key:1.0 for key in MODEL_KEYS}
	weights=_normalise(START_WEIGHTS)
	ratios={key:[] for key in MODEL_KEYS}
	weight_history={key:[] for key in MODEL_KEYS}
	loss_history={key:[] for key in MODEL_KEYS}
	for item in _completed(history):
		day=date.fromisoformat(item.date)
		scores={}
		counts={key:len(ratios[key]) for key in MODEL_KEYS}
		for key in MODEL_KEYS:
			raw=getattr(item.forecasts,key)
			if raw is None or raw <= 0:
				continue
			# Score the previous factor, before learning today's production.
			loss_history[key].append((item.date,asymmetric_loss(item.actual_kwh,raw*factors[key],config.over_penalty),1))
			ratio=item.actual_kwh/raw
			hist=ratios[key]
			factor=_average(hist+[(item.date,ratio,1.5)],day,config.decay)
			factor=max(.2,min(3,factor))
			deviation=_average([(stamp,abs(value-factor),w) for stamp,value,w in hist]+[(item.date,abs(ratio-factor),1.5)],day,config.decay)
			factor_penalty=1/(1+max(0,abs(factor-1)-.25)*.35)
			# Original reliability score, additionally penalising corrected errors in kWh.
			loss=_average(loss_history[key],day,config.decay)
			scores[key]=BASE_TRUST[key]/(deviation+.08)*factor_penalty/(1+loss)
			factors[key]=round(factor,3)
			if .2 <= ratio <= 3:
				hist.append((item.date,ratio,1))
		if not scores:
			continue
		total=sum(scores.values())
		mixed={}
		for key in MODEL_KEYS:
			if key not in scores:
				mixed[key]=weights[key]*100
				continue
			trust=min(1,counts[key]/7)
			value=START_WEIGHTS[key]*(1-trust)+scores[key]/total*100*trust
			old=_average(weight_history[key],day,config.decay)
			if old is not None:
				value=old*.35+value*.65
			mixed[key]=value
		weights=_normalise(mixed)
		for key in MODEL_KEYS:
			weight_history[key].append((item.date,weights[key]*100,1))
	return factors,weights


def calculate_model_weights(history,config):
	return _learn(history,config)[1]


def weighted_forecast(forecasts,weights,factors=None):
	factors=factors or {key:1 for key in MODEL_KEYS}
	w=_normalise(weights,forecasts)
	return max(0,sum((getattr(forecasts,key) or 0)*factors[key]*w[key] for key in MODEL_KEYS))


def decide_forecast(history,forecasts,config):
	completed=_completed(history)
	factors,weights=_learn(completed,config)
	weights=_normalise(weights,forecasts)
	raw=weighted_forecast(forecasts,weights)
	result=weighted_forecast(forecasts,weights,factors)
	return CalibrationDecision(result,result-raw,raw,weights,'weighted' if completed else 'starting',None,None,len(completed),0,0,result-raw,'Korekcja każdego modelu, następnie średnia ważona; bez powrotu do surowego SPV',factors)


def walk_forward(history,config):
	completed=_completed(history)
	result=[]
	for index,item in enumerate(completed):
		d=decide_forecast(completed[:index],item.forecasts,config)
		result.append(WalkForwardSample(item.date,item.actual_kwh,item.forecasts.spv if item.forecasts.spv is not None else d.weighted_forecast_kwh,d.weighted_forecast_kwh,d.forecast_kwh,d.correction_kwh))
	return result


def completed_mae(history,days):
	completed=sorted((r for r in history if r.actual_kwh is not None and r.actual_verified),key=lambda r:r.date)
	if completed:
		cutoff=(date.fromisoformat(completed[-1].date)-timedelta(days=days-1)).isoformat()
		completed=[r for r in completed if r.date >= cutoff]
	return None if not completed else sum(abs(r.published_forecast_kwh-r.actual_kwh) for r in completed)/len(completed)
