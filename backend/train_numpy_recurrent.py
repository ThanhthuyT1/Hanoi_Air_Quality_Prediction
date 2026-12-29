from pathlib import Path
import json
import time
import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data/processed"
OUT = ROOT / "results/deep_learning"
MODELS = ROOT / "models"
OUT.mkdir(parents=True, exist_ok=True)
MODELS.mkdir(parents=True, exist_ok=True)

FEATURES = [
    "pm25_mean", "pm25_lag_1", "pm25_lag_2",
    "pm25_lag_3", "pm25_lag_24",
    "pm25_rolling_mean_3h", "pm25_rolling_mean_24h",
    "hour_sin", "hour_cos", "day_sin", "day_cos"
]
TARGET = "target_pm25_next_hour"
SEQ_LEN = 24
HIDDEN = 8
EPOCHS = 50
BATCH = 16
PATIENCE = 7
LR = 0.003
SEED = 42

np.random.seed(SEED)

def sigmoid(x):
    x = np.clip(x, -30, 30)
    return 1.0 / (1.0 + np.exp(-x))

def load_base():
    df = pd.read_csv(DATA / "hanoi_pm25_training.csv")
    df["datetime_utc"] = pd.to_datetime(df["datetime_utc"], utc=True)
    df["station_id"] = df["station_id"].astype(str)
    df = df.sort_values(["station_id", "datetime_utc"]).reset_index(drop=True)
    return df

def make_sequences(base, target_file):
    targets = pd.read_csv(target_file)
    targets["datetime_utc"] = pd.to_datetime(targets["datetime_utc"], utc=True)
    targets["station_id"] = targets["station_id"].astype(str)

    station_ids = sorted(base["station_id"].unique())
    station_map = {sid: i for i, sid in enumerate(station_ids)}
    X, y, info = [], [], []

    for sid in station_ids:
        full = base[base.station_id == sid].sort_values("datetime_utc").reset_index(drop=True)
        wanted = targets[targets.station_id == sid]

        times = {t: i for i, t in enumerate(full.datetime_utc)}
        for _, row in wanted.iterrows():
            idx = times.get(row.datetime_utc)
            if idx is None or idx < SEQ_LEN - 1:
                continue

            window = full.iloc[idx - SEQ_LEN + 1:idx + 1]
            diffs = window.datetime_utc.diff().dropna()
            if not (diffs == pd.Timedelta(hours=1)).all():
                continue

            values = window[FEATURES].to_numpy(dtype=np.float64)
            # One-hot station identity, repeated across all 24 time steps.
            station_onehot = np.zeros(len(station_ids), dtype=np.float64)
            station_onehot[station_map[sid]] = 1.0
            station_features = np.tile(station_onehot, (SEQ_LEN, 1))
            values = np.concatenate([values, station_features], axis=1)

            target = pd.to_numeric(row[TARGET], errors="coerce")
            if not np.isfinite(target):
                continue

            X.append(values)
            y.append(float(target))
            info.append({
                "station_id": sid,
                "datetime_utc": row.datetime_utc,
                "actual": float(target)
            })

    if not X:
        raise ValueError(f"Không tạo được chuỗi từ {target_file}")

    return np.asarray(X), np.asarray(y), pd.DataFrame(info)

def standardize(X_train, y_train, *others):
    # Fit scaler only on training sequences.
    flat = X_train.reshape(-1, X_train.shape[-1])
    xm = flat.mean(axis=0)
    xs = flat.std(axis=0)
    xs[xs < 1e-8] = 1.0

    ym = float(y_train.mean())
    ys = float(y_train.std())
    if ys < 1e-8:
        ys = 1.0

    def tx(x):
        return (x - xm) / xs

    transformed = [tx(X_train)]
    for x in others:
        transformed.append(tx(x))

    return transformed, (xm, xs, ym, ys)

class Recurrent:
    def __init__(self, kind, input_size, hidden=8, seed=42):
        self.kind = kind
        self.hidden = hidden
        rng = np.random.default_rng(seed)
        h = hidden
        d = input_size

        def weight(a, b):
            return rng.normal(0, np.sqrt(2 / (a + b)), (a, b))

        if kind == "LSTM":
            self.W = weight(d, 4*h)
            self.U = weight(h, 4*h)
            self.b = np.zeros(4*h)
        else:
            self.Wz, self.Uz, self.bz = weight(d,h), weight(h,h), np.zeros(h)
            self.Wr, self.Ur, self.br = weight(d,h), weight(h,h), np.zeros(h)
            self.Wn, self.Un, self.bn = weight(d,h), weight(h,h), np.zeros(h)

        self.Wy = weight(h, 1)
        self.by = np.zeros(1)
        self.params = [v for k,v in vars(self).items()
                       if isinstance(v, np.ndarray)]

    def forward(self, X, cache=False):
        batch, steps, _ = X.shape
        hsize = self.hidden
        h = np.zeros((batch, hsize))
        c = np.zeros_like(h)
        states = []

        for t in range(steps):
            xt = X[:, t, :]
            hp = h.copy()
            cp = c.copy()

            if self.kind == "LSTM":
                z = xt @ self.W + hp @ self.U + self.b
                zi, zf, zg, zo = np.split(z, 4, axis=1)
                i, f, g, o = sigmoid(zi), sigmoid(zf), np.tanh(zg), sigmoid(zo)
                c = f * cp + i * g
                h = o * np.tanh(c)
                if cache:
                    states.append((xt, hp, cp, i, f, g, o, c.copy()))
            else:
                z = sigmoid(xt @ self.Wz + hp @ self.Uz + self.bz)
                r = sigmoid(xt @ self.Wr + hp @ self.Ur + self.br)
                n = np.tanh(xt @ self.Wn + (r * hp) @ self.Un + self.bn)
                h = (1-z) * n + z * hp
                if cache:
                    states.append((xt, hp, z, r, n))

        pred = h @ self.Wy + self.by
        if cache:
            return pred.reshape(-1), (states, h)
        return pred.reshape(-1)

    def backward(self, cache, dy):
        states, hlast = cache
        batch = len(dy)
        grads = {k: np.zeros_like(v) for k,v in vars(self).items()
                 if isinstance(v, np.ndarray)}
        dy = dy.reshape(-1, 1)
        grads["Wy"] = hlast.T @ dy
        grads["by"] = dy.sum(axis=0)
        dh = dy @ self.Wy.T
        dc = np.zeros_like(dh)

        for state in reversed(states):
            if self.kind == "LSTM":
                xt, hp, cp, i, f, g, o, c = state
                tc = np.tanh(c)
                do = dh * tc
                dc_now = dc + dh * o * (1-tc**2)
                df = dc_now * cp
                di = dc_now * g
                dg = dc_now * i
                dc = dc_now * f

                dz = np.concatenate([
                    di*i*(1-i),
                    df*f*(1-f),
                    dg*(1-g**2),
                    do*o*(1-o)
                ], axis=1)
                grads["W"] += xt.T @ dz
                grads["U"] += hp.T @ dz
                grads["b"] += dz.sum(axis=0)
                dh = dz @ self.U.T
            else:
                xt, hp, z, r, n = state
                dn = dh * (1-z)
                dz = dh * (hp-n)
                dhp = dh * z

                dn_pre = dn * (1-n**2)
                rhp = r * hp
                grads["Wn"] += xt.T @ dn_pre
                grads["Un"] += rhp.T @ dn_pre
                grads["bn"] += dn_pre.sum(axis=0)

                drhp = dn_pre @ self.Un.T
                dr = drhp * hp
                dhp += drhp * r
                dr_pre = dr * r * (1-r)

                grads["Wr"] += xt.T @ dr_pre
                grads["Ur"] += hp.T @ dr_pre
                grads["br"] += dr_pre.sum(axis=0)
                dhp += dr_pre @ self.Ur.T

                dz_pre = dz * z * (1-z)
                grads["Wz"] += xt.T @ dz_pre
                grads["Uz"] += hp.T @ dz_pre
                grads["bz"] += dz_pre.sum(axis=0)
                dhp += dz_pre @ self.Uz.T
                dh = dhp

        result = [grads[k] for k in vars(self)
                  if isinstance(getattr(self,k), np.ndarray)]
        return result

    def predict(self, X):
        return self.forward(X)

    def fit(self, X, y, Xv, yv, epochs=50):
        params = [v for v in vars(self).values() if isinstance(v, np.ndarray)]
        m = [np.zeros_like(p) for p in params]
        v = [np.zeros_like(p) for p in params]
        best = float("inf")
        best_params = None
        best_epoch = 0
        stale = 0
        step = 0
        rng = np.random.default_rng(SEED)

        for epoch in range(1, epochs+1):
            order = rng.permutation(len(y))
            losses = []

            for start in range(0, len(order), BATCH):
                ids = order[start:start+BATCH]
                xb, yb = X[ids], y[ids]
                pred, cache = self.forward(xb, cache=True)
                error = pred - yb
                loss = float(np.mean(error**2))
                losses.append(loss)

                grads = self.backward(cache, 2*error/len(error))
                grads = [np.clip(g, -1.0, 1.0) for g in grads]
                step += 1

                for j, (p, g) in enumerate(zip(params, grads)):
                    m[j] = 0.9*m[j] + 0.1*g
                    v[j] = 0.999*v[j] + 0.001*(g*g)
                    mh = m[j] / (1-0.9**step)
                    vh = v[j] / (1-0.999**step)
                    p -= LR * mh / (np.sqrt(vh) + 1e-8)

            val_pred = self.predict(Xv)
            val_loss = float(np.mean((val_pred-yv)**2))
            print(f"{self.kind} epoch {epoch:02d}: "
                  f"train_loss={np.mean(losses):.5f}, "
                  f"val_loss={val_loss:.5f}", flush=True)

            if val_loss < best - 1e-6:
                best = val_loss
                best_epoch = epoch
                best_params = [p.copy() for p in params]
                stale = 0
            else:
                stale += 1
                if stale >= PATIENCE:
                    break

        if best_params is not None:
            for p, saved in zip(params, best_params):
                p[...] = saved

        return best_epoch, best

    def save(self, path, scaler, best_epoch):
        arrays = {
            k: v for k,v in vars(self).items()
            if isinstance(v, np.ndarray)
        }
        arrays.update({
            "x_mean": scaler[0], "x_std": scaler[1],
            "y_mean": np.array([scaler[2]]),
            "y_std": np.array([scaler[3]]),
            "best_epoch": np.array([best_epoch]),
            "kind": np.array([self.kind])
        })
        np.savez(path, **arrays)

def metrics(actual, predicted):
    err = predicted - actual
    mae = np.mean(np.abs(err))
    rmse = np.sqrt(np.mean(err**2))
    denom = np.sum((actual-actual.mean())**2)
    r2 = 1 - np.sum(err**2)/denom if denom > 0 else np.nan
    return {"MAE": float(mae), "RMSE": float(rmse), "R2": float(r2)}

def run_gradient_check(kind, input_size):
    model = Recurrent(kind, input_size, hidden=3, seed=7)
    x = np.random.default_rng(9).normal(size=(2, 3, input_size))
    y = np.array([0.2, -0.1])
    pred, cache = model.forward(x, cache=True)
    grads = model.backward(cache, 2*(pred-y)/len(y))

    params = [v for v in vars(model).values() if isinstance(v, np.ndarray)]
    max_error = 0.0
    for p, grad in zip(params, grads):
        if p.size == 0:
            continue
        index = tuple(0 for _ in p.shape)
        old = p[index]
        eps = 1e-5
        p[index] = old + eps
        lp = np.mean((model.forward(x)-y)**2)
        p[index] = old - eps
        lm = np.mean((model.forward(x)-y)**2)
        p[index] = old
        numerical = (lp-lm)/(2*eps)
        max_error = max(max_error, abs(numerical-grad[index]))
    print(f"Gradient check {kind}: max_abs_error={max_error:.8f}")
    if max_error > 2e-4:
        raise RuntimeError(f"Gradient check {kind} không đạt.")

def train_one(kind, Xtr, ytr, Xv, yv, Xt, yt, info_test):
    # Train and select epoch using Validation.
    (scaled, scaler) = standardize(Xtr, ytr, Xv, Xt)
    Xtr_s, Xv_s, Xt_s = scaled
    xm, xs, ym, ys = scaler
    ytr_s = (ytr-ym)/ys
    yv_s = (yv-ym)/ys

    validation_model = Recurrent(kind, Xtr.shape[-1], HIDDEN, SEED)
    best_epoch, best_loss = validation_model.fit(
        Xtr_s, ytr_s, Xv_s, yv_s, EPOCHS
    )

    val_scaled_pred = validation_model.predict(Xv_s)
    val_pred = val_scaled_pred*ys + ym
    val_metrics = metrics(yv, val_pred)

    # Refit on the original full training split for independent Test evaluation.
    # Fit scaler again on the full training set only.
    # Xtr_full is passed by caller through the global below.
    Xfull = FULL_TRAIN[kind]
    yfull = FULL_TARGET[kind]
    (full_scaled, full_scaler) = standardize(Xfull, yfull, Xt)
    Xfull_s, Xt_full_s = full_scaled
    fxm, fxs, fym, fys = full_scaler

    final_model = Recurrent(kind, Xfull.shape[-1], HIDDEN, SEED)
    final_model.fit_fixed_epochs(
        Xfull_s, (yfull-fym)/fys, best_epoch
    )
    test_pred = final_model.predict(Xt_full_s)*fys + fym
    test_metrics = metrics(yt, test_pred)

    model_path = MODELS / f"{kind}_numpy.npz"
    final_model.save(model_path, full_scaler, best_epoch)

    val_df = pd.DataFrame({
        "actual": yv,
        "predicted": val_pred
    })
    val_df.to_csv(OUT / f"{kind.lower()}_validation_predictions.csv", index=False)

    test_out = info_test.copy()
    test_out["predicted"] = test_pred
    test_out.to_csv(OUT / f"{kind.lower()}_test_predictions.csv", index=False)

    return {
        "Model": kind,
        "Best_Epoch": best_epoch,
        "Validation_MAE": val_metrics["MAE"],
        "Validation_RMSE": val_metrics["RMSE"],
        "Validation_R2": val_metrics["R2"],
        "Test_MAE": test_metrics["MAE"],
        "Test_RMSE": test_metrics["RMSE"],
        "Test_R2": test_metrics["R2"],
        "Model_File": str(model_path)
    }

def fit_fixed_epochs(self, X, y, epochs):
    params = [v for v in vars(self).values() if isinstance(v, np.ndarray)]
    m = [np.zeros_like(p) for p in params]
    v = [np.zeros_like(p) for p in params]
    step = 0
    rng = np.random.default_rng(SEED)

    for epoch in range(epochs):
        order = rng.permutation(len(y))
        for start in range(0, len(order), BATCH):
            ids = order[start:start+BATCH]
            pred, cache = self.forward(X[ids], cache=True)
            error = pred-y[ids]
            grads = self.backward(cache, 2*error/len(error))
            grads = [np.clip(g, -1.0, 1.0) for g in grads]
            step += 1
            for j, (p,g) in enumerate(zip(params,grads)):
                m[j] = 0.9*m[j] + 0.1*g
                v[j] = 0.999*v[j] + 0.001*(g*g)
                p -= LR*(m[j]/(1-0.9**step))/(np.sqrt(v[j]/(1-0.999**step))+1e-8)

Recurrent.fit_fixed_epochs = fit_fixed_epochs
FULL_TRAIN = {}
FULL_TARGET = {}

def main():
    base = load_base()
    print("Số mẫu nguồn:", len(base))
    print("Số trạm:", base.station_id.nunique())

    splits = {
        "validation_train": DATA / "validation/train.csv",
        "validation": DATA / "validation/validation.csv",
        "full_train": DATA / "split/train.csv",
        "test": DATA / "split/test.csv"
    }

    Xtr, ytr, _ = make_sequences(base, splits["validation_train"])
    Xv, yv, _ = make_sequences(base, splits["validation"])
    Xfull, yfull, _ = make_sequences(base, splits["full_train"])
    Xt, yt, info_test = make_sequences(base, splits["test"])

    print("Chuỗi Train:", len(ytr))
    print("Chuỗi Validation:", len(yv))
    print("Chuỗi Train đầy đủ:", len(yfull))
    print("Chuỗi Test:", len(yt))

    if min(len(ytr), len(yv), len(yfull), len(yt)) < 20:
        raise ValueError("Số chuỗi hợp lệ quá ít để huấn luyện.")

    input_size = Xtr.shape[-1]
    for kind in ("LSTM", "GRU"):
        run_gradient_check(kind, input_size)

    rows = []
    for kind in ("LSTM", "GRU"):
        print(f"\n========== HUẤN LUYỆN {kind} ==========")
        FULL_TRAIN[kind] = Xfull
        FULL_TARGET[kind] = yfull
        result = train_one(kind, Xtr, ytr, Xv, yv, Xt, yt, info_test)
        rows.append(result)

    report = pd.DataFrame(rows)
    report.to_csv(OUT / "lstm_gru_comparison.csv", index=False)
    print("\n========== KẾT QUẢ ==========")
    print(report.round(4).to_string(index=False))
    print("\nĐã lưu kết quả:", OUT)

if __name__ == "__main__":
    main()
