import os
import pickle
from datetime import date, timedelta
from uuid import uuid4

import numpy as np
import pandas as pd
import sqlalchemy as sa
from scipy.stats import ks_2samp
from sklearn.ensemble import RandomForestRegressor
from sklearn.impute import SimpleImputer
from sklearn.linear_model import Ridge
from sklearn.metrics import mean_absolute_error, mean_squared_error, r2_score
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler
from threadpoolctl import threadpool_limits
from xgboost import XGBRegressor

from . import db
from .config import DATA, POLLUTANTS, WEATHER, today
from .index import severity

DAY = timedelta(days=1)
MIN_ROWS = 55
VERSION = 1


def features(history, target_day=None):
    if not history:
        return pd.DataFrame(), pd.Series(dtype=float)
    data = pd.DataFrame.from_records([
        {"day": row["date"], "aqi": row["aqi"], **row["pollutants"], **row["weather"]}
        for row in history
    ]).set_index("day").sort_index()
    data.index = pd.to_datetime(data.index)
    end = max(data.index[-1], pd.Timestamp(target_day)) if target_day else data.index[-1]
    data = data.reindex(pd.date_range(data.index[0], end, freq="D"))
    data = data.reindex(columns=["aqi", *POLLUTANTS, *WEATHER]).astype(float)
    frame = pd.DataFrame(index=data.index)
    for lag in (2, 3, 7):
        frame[f"aqi_lag{lag}"] = data.aqi.shift(lag)
    for width in (3, 7, 14):
        frame[f"aqi_mean{width}"] = data.aqi.shift(2).rolling(width, min_periods=2).mean()
    for variable in (*POLLUTANTS, *WEATHER):
        frame[f"{variable}_lag2"] = data[variable].shift(2)
    angle = 2 * np.pi * data.index.dayofyear / 365.25
    frame["season_sin"], frame["season_cos"] = np.sin(angle), np.cos(angle)
    return frame, data.aqi


def scored(y, prediction):
    return {"mae": float(mean_absolute_error(y, prediction)),
            "rmse": float(np.sqrt(mean_squared_error(y, prediction))),
            "r2": float(r2_score(y, prediction))}


def valid_pairs(history):
    inputs, target = features(history)
    if inputs.empty:
        return inputs, target
    keep = target.notna() & inputs.aqi_lag2.notna()
    return inputs.loc[keep], target.loc[keep]


def candidates():
    return {
        "Ridge Regression": make_pipeline(SimpleImputer(strategy="median", keep_empty_features=True),
                                          StandardScaler(), Ridge(alpha=8)),
        "Random Forest": make_pipeline(SimpleImputer(strategy="median", keep_empty_features=True),
                                       RandomForestRegressor(n_estimators=96, min_samples_leaf=4,
                                                             max_depth=9, n_jobs=1, random_state=42)),
        "XGBoost": make_pipeline(SimpleImputer(strategy="median", keep_empty_features=True),
                                 XGBRegressor(n_estimators=96, max_depth=3, learning_rate=.06,
                                              subsample=.9, colsample_bytree=.85, tree_method="hist",
                                              n_jobs=1, random_state=42)),
    }


def track(city, source, fitted, report, example):
    import mlflow
    import mlflow.sklearn

    DATA.mkdir(parents=True, exist_ok=True)
    uri = os.getenv("MLFLOW_TRACKING_URI") or f"sqlite:///{(DATA / 'mlflow.sqlite3').as_posix()}"
    mlflow.set_tracking_uri(uri)
    experiment = f"aqi-{city.lower()}-{source}"
    if not os.getenv("MLFLOW_TRACKING_URI") and mlflow.get_experiment_by_name(experiment) is None:
        from mlflow.exceptions import MlflowException
        try:
            mlflow.create_experiment(experiment, artifact_location=(DATA / "mlflow_artifacts" / experiment).as_uri())
        except MlflowException:
            if mlflow.get_experiment_by_name(experiment) is None:
                raise
    mlflow.set_experiment(experiment)
    registry_name = f"aqi-{city.lower()}-{source}"
    for name, estimator in fitted.items():
        with mlflow.start_run(run_name=name):
            mlflow.log_params({"city": city, "source": source, "algorithm": name,
                               "feature_version": VERSION, "model_id": report["id"]})
            mlflow.log_metrics({f"{split}_{metric}": value
                                for split, values in report["scores"][name].items()
                                for metric, value in values.items()})
            mlflow.log_dict(report["splits"], "chronological-splits.json")
            if name == report["winner"]:
                signature = mlflow.models.infer_signature(example, estimator.predict(example))
                info = mlflow.sklearn.log_model(estimator, "model", signature=signature,
                                               registered_model_name=registry_name)
                report["registry"] = {"name": registry_name, "version": info.registered_model_version,
                                      "store": "configured MLflow" if os.getenv("MLFLOW_TRACKING_URI") else "local SQLite"}
    return report


def train(city, source, tracking=False):
    with db.writer(city, source), threadpool_limits(limits=1):
        return train_locked(city, source, tracking)


def train_locked(city, source, tracking):
    history = db.series(city, source, start=today() - timedelta(days=730))
    fitted, report, reference = fit_models(history, city, source)
    if tracking:
        track(city, source, fitted, report, reference.tail(5))
    bundle = {"model": fitted[report["winner"]], "reference": reference}
    with db.engine.begin() as cx:
        db.upsert(cx, db.models, [dict(city=city, source=source, report=report,
                                      artifact=pickle.dumps(bundle))])
    return report


def fit_models(history, city, source):
    x, y = valid_pairs(history)
    if len(x) < MIN_ROWS:
        raise ValueError(f"Need at least {MIN_ROWS} usable targets with a two-day-old AQI; found {len(x)}.")
    n_train, n_valid = int(len(x) * .65), int(len(x) * .82)
    # Leave the day immediately preceding each block out of the fit. The first
    # prediction in a block only has access to labels up to two days earlier.
    train_x = x.iloc[:n_train].loc[:x.index[n_train] - pd.Timedelta(days=2)]
    val_x = x.iloc[n_train:n_valid]
    test_x = x.iloc[n_valid:]
    refit_x = x.iloc[:n_valid].loc[:test_x.index[0] - pd.Timedelta(days=2)]
    fitted = candidates()
    validation = {}
    for name, estimator in fitted.items():
        estimator.fit(train_x, y.loc[train_x.index])
        validation[name] = scored(y.loc[val_x.index], predict_values(estimator, val_x))
    winner = min(validation, key=lambda name: validation[name]["mae"])
    scores = {}
    for name, estimator in fitted.items():
        estimator.fit(refit_x, y.loc[refit_x.index])
        scores[name] = {"validation": validation[name],
                        "test": scored(y.loc[test_x.index], predict_values(estimator, test_x))}
    scores["Persistence"] = {"validation": scored(y.loc[val_x.index], val_x.aqi_lag2),
                             "test": scored(y.loc[test_x.index], test_x.aqi_lag2)}

    def window(frame):
        return {"start": str(frame.index[0].date()), "end": str(frame.index[-1].date()), "n": len(frame)}

    report = {"id": uuid4().hex, "winner": winner, "trained_at": db.now(),
              "city": city, "source": source, "scores": scores, "feature_version": VERSION,
              "splits": {"train": window(train_x), "validation": window(val_x),
                         "refit": window(refit_x), "test": window(test_x)}, "registry": None}
    return fitted, report, refit_x


def predict_values(estimator, x):
    return np.maximum(0, estimator.predict(x))


def model_row(city, source, include_artifact=False):
    columns = (db.models.c.report, db.models.c.artifact) if include_artifact else (db.models.c.report,)
    with db.engine.connect() as cx:
        return cx.execute(sa.select(*columns).where(db.models.c.city == city,
                                                   db.models.c.source == source)).first()


def predict(city, source):
    row = model_row(city, source, True)
    if not row:
        raise ValueError("No trained model for this city and source.")
    report = row.report
    if report["feature_version"] != VERSION:
        raise ValueError("Retrain the model for the current feature version.")
    target = today() + DAY
    with db.engine.connect() as cx:
        published = cx.execute(sa.select(db.forecasts.c.value, db.forecasts.c.issued).where(
            db.forecasts.c.city == city, db.forecasts.c.source == source,
            db.forecasts.c.day == target, db.forecasts.c.model_id == report["id"])).first()
    if published:
        value, issued = published
    else:
        issued = None
        history = db.series(city, source, start=target - timedelta(days=30), end=target - 2 * DAY)
        x, _ = features(history, target)
        if x.empty or pd.isna(x.iloc[-1].aqi_lag2):
            raise ValueError("Yesterday's complete daily AQI is required to predict tomorrow.")
        with threadpool_limits(limits=1):
            value = int(round(float(predict_values(pickle.loads(row.artifact)["model"], x.tail(1))[0])))
    return {"city": city, "source": source, "date": str(target), "aqi": value,
            "model": report["winner"], "model_id": report["id"], "issued_at": issued,
            "input_through": str(target - 2 * DAY), **severity(value)}


def maintain(city, source, tracking=False):
    with db.writer(city, source), threadpool_limits(limits=1):
        return maintain_locked(city, source, tracking)


def maintain_locked(city, source, tracking):
    check = {"drift": {}, "live_mae": None, "matched_forecasts": 0, "action": "keep"}
    row = model_row(city, source, True)
    x, y = valid_pairs(db.series(city, source, start=today() - timedelta(days=730)))
    needs_training = row is None
    if row:
        report = row.report
        reference = pickle.loads(row.artifact)["reference"]
        new = x.loc[x.index > pd.Timestamp(report["splits"]["test"]["end"])]
        recent = new.tail(30)
        for col in ("aqi_lag2", "aqi_mean7", "pm25_lag2", "temperature_lag2", "wind_lag2"):
            left, right = reference[col].dropna(), recent[col].dropna()
            if len(left) >= 20 and len(right) >= 20:
                stat = ks_2samp(left, right, method="asymp")
                check["drift"][col] = {"ks": float(stat.statistic), "p": float(stat.pvalue)}
        drift = any(event["ks"] >= .3 and event["p"] < .01 for event in check["drift"].values())
        with db.engine.connect() as cx:
            actuals = db.daily.alias("actuals")
            q = sa.select(db.forecasts.c.value, actuals.c.aqi).join(
                actuals, sa.and_(db.forecasts.c.city == actuals.c.city,
                                 db.forecasts.c.source == actuals.c.source,
                                 db.forecasts.c.day == actuals.c.day))
            pairs = cx.execute(q.where(db.forecasts.c.city == city, db.forecasts.c.source == source,
                                       db.forecasts.c.model_id == report["id"], actuals.c.aqi.is_not(None))
                               .order_by(db.forecasts.c.day.desc()).limit(30)).all()
        check["matched_forecasts"] = len(pairs)
        degraded = False
        if pairs:
            check["live_mae"] = float(np.mean([abs(a - b) for a, b in pairs]))
            baseline = report["scores"][report["winner"]]["test"]["mae"]
            degraded = len(pairs) >= 7 and check["live_mae"] > max(10, 1.5 * baseline)
        age = (today() - date.fromisoformat(report["trained_at"][:10])).days
        check.update(drift_detected=drift, degraded=degraded, new_targets=len(new), model_age_days=age)
        needs_training = (len(new) >= 7 and age >= 7 and (drift or degraded or age >= 30)
                          or (tracking and report.get("registry") is None))
    if needs_training:
        if len(x) >= MIN_ROWS:
            check["action"] = "retrained" if row else "trained"
            check["model_id"] = train_locked(city, source, tracking)["id"]
        else:
            check["action"] = "insufficient_history"
    try:
        prediction = predict(city, source)
        check["forecast_date"] = prediction["date"]
    except ValueError as exc:
        prediction = None
        check["forecast_unavailable"] = str(exc)
    with db.engine.begin() as cx:
        if prediction:
            db.upsert(cx, db.forecasts, [dict(city=city, source=source,
                                            day=date.fromisoformat(prediction["date"]),
                                            model_id=prediction["model_id"], value=prediction["aqi"],
                                            issued=db.now())], ignore=True)
        db.upsert(cx, db.monitoring, [dict(city=city, source=source, checked=db.now(), payload=check)])
    return check

