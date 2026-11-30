//M1_2 PVF aktualizuj błędy i wagi
function toNumber(value) {
    return Number(String(value).replace(",", "."));
}

function round1(value) {
    return Math.round(value * 10) / 10;
}

function round3(value) {
    return Math.round(value * 1000) / 1000;
}

function clamp(value, min, max) {
    if (value < min) {
        return min;
    }

    if (value > max) {
        return max;
    }

    return value;
}

function historyValue(item) {
    if (item === null || item === undefined) {
        return NaN;
    }

    if (typeof item === "number" || typeof item === "string") {
        return toNumber(item);
    }

    if (item.state !== undefined) {
        return toNumber(item.state);
    }

    if (item.value !== undefined) {
        return toNumber(item.value);
    }

    return NaN;
}

function historyTime(item) {
    if (!item || typeof item !== "object") {
        return null;
    }

    return item.last_changed || item.last_updated || item.time || item.changed || null;
}

function ageWeight(time, now) {
    if (!time) {
        return 0.5;
    }

    const date = new Date(time);
    const ageDays = (now.getTime() - date.getTime()) / 86400000;

    if (!Number.isFinite(ageDays) || ageDays < 0) {
        return 1;
    }

    return Math.pow(0.93, ageDays);
}

function weightedAverage(history, now, min, max, extraValue, extraWeight) {
    let sum = 0;
    let weightSum = 0;

    if (Array.isArray(history)) {
        for (const item of history) {
            const value = historyValue(item);

            if (!Number.isFinite(value)) {
                continue;
            }

            if (value < min || value > max) {
                continue;
            }

            const weight = ageWeight(historyTime(item), now);

            sum = sum + value * weight;
            weightSum = weightSum + weight;
        }
    }

    if (Number.isFinite(extraValue)) {
        sum = sum + extraValue * extraWeight;
        weightSum = weightSum + extraWeight;
    }

    if (weightSum <= 0) {
        return null;
    }

    return sum / weightSum;
}

function weightedDeviation(history, now, min, max, avg, extraValue, extraWeight) {
    let sum = 0;
    let weightSum = 0;

    if (Array.isArray(history)) {
        for (const item of history) {
            const value = historyValue(item);

            if (!Number.isFinite(value)) {
                continue;
            }

            if (value < min || value > max) {
                continue;
            }

            const weight = ageWeight(historyTime(item), now);

            sum = sum + Math.abs(value - avg) * weight;
            weightSum = weightSum + weight;
        }
    }

    if (Number.isFinite(extraValue)) {
        sum = sum + Math.abs(extraValue - avg) * extraWeight;
        weightSum = weightSum + extraWeight;
    }

    if (weightSum <= 0) {
        return null;
    }

    return sum / weightSum;
}

function countValid(history, min, max) {
    let count = 0;

    if (!Array.isArray(history)) {
        return 0;
    }

    for (const item of history) {
        const value = historyValue(item);

        if (Number.isFinite(value) && value >= min && value <= max) {
            count = count + 1;
        }
    }

    return count;
}

function mqtt(topic, value) {
    return {
        topic: topic,
        payload: String(value),
        retain: true,
        qos: 0
    };
}

const modelDefs = [
    {
        key: "forecastToday",
        name: "FPV",
        errorTopic: "pv/error/fpv",
        weightTopic: "pv/weight/fpv",
        startWeight: 15,
        baseTrust: 0.8
    },
    {
        key: "pvEstimate",
        name: "SPV",
        errorTopic: "pv/error/spv",
        weightTopic: "pv/weight/spv",
        startWeight: 15,
        baseTrust: 1
    },
    {
        key: "pvEstimate10",
        name: "SPV L",
        errorTopic: "pv/error/spv_l",
        weightTopic: "pv/weight/spv_l",
        startWeight: 25,
        baseTrust: 1.5
    },
    {
        key: "pvEstimate90",
        name: "SPV H",
        errorTopic: "pv/error/spv_h",
        weightTopic: "pv/weight/spv_h",
        startWeight: 2,
        baseTrust: 0.2
    },
    {
        key: "pvEstimateTo10",
        name: "SPV/L",
        errorTopic: "pv/error/spv_div_l",
        weightTopic: "pv/weight/spv_div_l",
        startWeight: 25,
        baseTrust: 1.5
    },
    {
        key: "pvEstimate10To90",
        name: "SPV L/H",
        errorTopic: "pv/error/spv_l_div_h",
        weightTopic: "pv/weight/spv_l_div_h",
        startWeight: 10,
        baseTrust: 0.8
    },
    {
        key: "pvEstimateTo90",
        name: "SPV/H",
        errorTopic: "pv/error/spv_div_h",
        weightTopic: "pv/weight/spv_div_h",
        startWeight: 8,
        baseTrust: 0.5
    }
];

const now = new Date();
const daily = msg.m12_daily_errors || {};
const errorHistory = msg.m12_error_history || {};
const weightHistory = msg.m12_weight_history || {};

const factorResults = {};
const scoreResults = {};
const rawWeightResults = {};
const finalWeightResults = {};
const details = {};

let scoreSum = 0;
let finalWeightSum = 0;

for (const def of modelDefs) {
    const todayRatio = toNumber(daily[def.key]);

    if (!Number.isFinite(todayRatio)) {
        msg.payload =
        {
            error: true,
            source: "M1_2 PVF",
            text: "brak dziennego błędu dla modelu",
            model: def.key,
            daily: daily
        };

        node.status({ fill: "red", shape: "ring", text: "brak " + def.name });
        return null;
    }

    const hist = errorHistory[def.key] || [];
    const histCount = countValid(hist, 0.2, 3);

    let factor = weightedAverage(hist, now, 0.2, 3, todayRatio, 1.5);

    if (factor === null) {
        factor = todayRatio;
    }

    factor = clamp(factor, 0.2, 3);

    let deviation = weightedDeviation(hist, now, 0.2, 3, factor, todayRatio, 1.5);

    if (deviation === null) {
        deviation = 0.35;
    }

    const factorPenalty = 1 / (1 + Math.max(0, Math.abs(factor - 1) - 0.25) * 0.35);
    const score = def.baseTrust / (deviation + 0.08) * factorPenalty;

    factorResults[def.key] = round3(factor);
    scoreResults[def.key] = score;
    scoreSum = scoreSum + score;

    details[def.key] =
    {
        name: def.name,
        todayRatio: round3(todayRatio),
        factor: round3(factor),
        deviation: round3(deviation),
        factorPenalty: round3(factorPenalty),
        score: round3(score),
        errorHistoryCount: histCount
    };
}

if (scoreSum <= 0) {
    msg.payload =
    {
        error: true,
        source: "M1_2 PVF",
        text: "suma score wynosi 0"
    };

    node.status({ fill: "red", shape: "ring", text: "score 0" });
    return null;
}

for (const def of modelDefs) {
    rawWeightResults[def.key] = scoreResults[def.key] / scoreSum * 100;
}

for (const def of modelDefs) {
    const hist = weightHistory[def.key] || [];
    const oldWeight = weightedAverage(hist, now, 0, 100, null, 0);
    const historyTrust = clamp(details[def.key].errorHistoryCount / 7, 0, 1);
    const calculatedWeight = rawWeightResults[def.key];

    let mixedWeight = def.startWeight * (1 - historyTrust) + calculatedWeight * historyTrust;

    if (oldWeight !== null) {
        mixedWeight = oldWeight * 0.35 + mixedWeight * 0.65;
    }

    mixedWeight = clamp(mixedWeight, 0, 100);

    finalWeightResults[def.key] = mixedWeight;
    finalWeightSum = finalWeightSum + mixedWeight;

    details[def.key].oldWeight = oldWeight === null ? null : round1(oldWeight);
    details[def.key].calculatedWeight = round1(calculatedWeight);
    details[def.key].mixedWeight = round1(mixedWeight);
}

if (finalWeightSum <= 0) {
    msg.payload =
    {
        error: true,
        source: "M1_2 PVF",
        text: "suma wag wynosi 0"
    };

    node.status({ fill: "red", shape: "ring", text: "waga 0" });
    return null;
}

const messages = [];

for (const def of modelDefs) {
    const normalizedWeight = finalWeightResults[def.key] / finalWeightSum * 100;

    const errorValue = round3(factorResults[def.key]);
    const weightValue = round1(normalizedWeight);

    messages.push(mqtt(def.errorTopic, errorValue));
    messages.push(mqtt(def.weightTopic, weightValue));

    details[def.key].finalWeight = weightValue;
}

const summary =
{
    ok: true,
    source: "M1_2 PVF",
    text: "zaktualizowano współczynniki błędu i wagi prognoz",
    date: msg.m12_date,
    production: Math.round(Number(msg.m12_production) * 100) / 100,
    forecastValues: msg.m12_forecast_values,
    dailyErrors: msg.m12_daily_errors,
    factors: factorResults,
    weights: Object.fromEntries(modelDefs.map(def => [def.key, details[def.key].finalWeight])),
    details: details
};

msg.m12_debug = summary;

node.status({ fill: "green", shape: "dot", text: "PVF update " + messages.length + " MQTT" });
return [messages, summary];