"""
Experiment analysis: one-way REPEATED-MEASURES ANOVA per measure (rubric item 10).

    python -m tools.export_experiments           # SQLite -> experiments/data/*.csv
    python -m analysis.analyze_experiments       # -> reports/experiment_results.md + reports/figures/anova_*.png

Design: within-subjects, factor = interaction technique (Touch, Hand gestures [, Gaze-assisted]),
n participants (5 in our study). Measures per participant x condition:
  time_s          mean task completion time (s)
  success_rate    share of tasks completed correctly
  errors          wrong selections + corrections, summed over the tasks
  recog_failures  recognition failures (unknown gesture, pinch on nothing), summed
  actions         number of interaction actions, summed
  sus             System Usability Scale score (0-100)
  ues             UES short form total (1-5, perceived-usability items reversed)
  satisfaction    overall satisfaction (1-7)
  negative_emotion share of emotion samples that were angry/sad/fear/disgust (our CNN)

For each measure:
  * descriptive statistics (mean, SD, median, min, max)
  * normality: Shapiro-Wilk on the residuals (paired differences when k = 2)
  * sphericity: Mauchly's test + Greenhouse-Geisser epsilon when k >= 3
  * statsmodels AnovaRM -> F, df, p ; partial eta squared computed from the sums of squares
  * post-hoc paired t-tests with Bonferroni correction (+ Wilcoxon / Friedman as non-parametric checks)
  * APA-style sentence, box plot, bar chart with 95% CI error bars

`--synthetic` runs the whole pipeline on a clearly labelled SYNTHETIC data set (to test the code only).
"""
import argparse
import itertools
import os
import shutil
import sqlite3
import sys
import tempfile

import numpy as np
import pandas as pd
from scipy import stats

from common.protocol import ROOT

LABEL = {"touch": "Touch", "gesture": "Hand gestures", "gaze": "Gaze-assisted"}
MEASURES = [  # key, nice name, unit, higher_is_better
    ("time_s", "Task completion time", "s", False),
    ("success_rate", "Task success rate", "%", True),
    ("errors", "Errors", "count", False),
    ("recog_failures", "Recognition failures", "count", False),
    ("actions", "Number of actions", "count", False),
    ("sus", "SUS usability score", "0–100", True),
    ("ues", "UES-SF engagement", "1–5", True),
    ("satisfaction", "Satisfaction", "1–7", True),
    ("negative_emotion", "Negative emotion share", "%", False),
]
NEG = {"angry", "sad", "fear", "disgust"}


# ---------------------------------------------------------------- loading
def load(source):
    """source: a SQLite file or a folder of exported CSVs. Returns the 5 tables as DataFrames."""
    if os.path.isdir(source):
        rd = lambda n: pd.read_csv(os.path.join(source, n + ".csv")) if os.path.exists(os.path.join(source, n + ".csv")) else pd.DataFrame()
        return {n: rd(n) for n in ("participants", "trials", "questionnaires", "emotions")}
    con = sqlite3.connect(source)
    q = lambda t: pd.read_sql_query(f"SELECT * FROM {t}", con)
    return {"participants": q("exp_participants"), "trials": q("exp_trials"),
            "questionnaires": q("exp_questionnaires"), "emotions": q("exp_emotions")}


def sus_score(items):
    """items: dict item_no(1..10) -> 1..5. Brooke (1996): odd (x-1), even (5-x), sum x 2.5."""
    s = 0
    for k, v in items.items():
        k = int(k)
        s += (v - 1) if k % 2 == 1 else (5 - v)
    return s * 2.5


def ues_score(items):
    """UES-SF (O'Brien et al., 2018): mean of 12 items, PU items reverse-coded (6 - x)."""
    vals = [(6 - v) if k.startswith("PU") else v for k, v in items.items()]
    return float(np.mean(vals))


def build_table(t):
    tr = t["trials"].dropna(subset=["ended"]) if len(t["trials"]) else t["trials"]
    rows = []
    for (pid, cond), g in tr.groupby(["pid", "condition"]):
        rows.append({"pid": pid, "condition": cond, "time_s": g["duration_s"].mean(),
                     "success_rate": 100 * g["success"].mean(), "errors": g["errors"].sum(),
                     "recog_failures": g["recog_failures"].sum(), "actions": g["actions"].sum()})
    df = pd.DataFrame(rows)
    qn = t["questionnaires"]
    extra = []
    for (pid, cond), g in qn.groupby(["pid", "condition"]) if len(qn) else []:
        r = {"pid": pid, "condition": cond}
        sus = g[g.instrument == "sus"]
        ues = g[g.instrument == "ues_sf"]
        sat = g[g.instrument == "satisfaction"]
        if len(sus):
            r["sus"] = sus_score(dict(zip(sus["item"], sus["value"])))
        if len(ues):
            r["ues"] = ues_score(dict(zip(ues["item"].astype(str), ues["value"])))
        if len(sat):
            r["satisfaction"] = sat["value"].mean()
        extra.append(r)
    if extra:
        df = df.merge(pd.DataFrame(extra), on=["pid", "condition"], how="outer")
    em = t["emotions"]
    if len(em):
        e = em.groupby(["pid", "condition"])["emotion"].apply(lambda s: 100 * s.isin(NEG).mean()).rename("negative_emotion")
        df = df.merge(e.reset_index(), on=["pid", "condition"], how="left")
    return df


# ---------------------------------------------------------------- statistics
def rm_anova(wide):
    """wide: rows = participants, columns = conditions (complete cases). Classic one-way RM ANOVA."""
    Y = wide.values.astype(float)
    n, k = Y.shape
    gm = Y.mean()
    ss_cond = n * ((Y.mean(axis=0) - gm) ** 2).sum()
    ss_subj = k * ((Y.mean(axis=1) - gm) ** 2).sum()
    ss_total = ((Y - gm) ** 2).sum()
    ss_err = ss_total - ss_cond - ss_subj
    df1, df2 = k - 1, (k - 1) * (n - 1)
    F = (ss_cond / df1) / (ss_err / df2) if ss_err > 1e-12 else np.inf
    p = stats.f.sf(F, df1, df2) if np.isfinite(F) else 0.0
    eta_p = ss_cond / (ss_cond + ss_err) if (ss_cond + ss_err) > 0 else 0.0
    resid = Y - Y.mean(axis=1, keepdims=True) - Y.mean(axis=0, keepdims=True) + gm
    return {"F": F, "df1": df1, "df2": df2, "p": p, "eta_p2": eta_p, "ss_cond": ss_cond, "ss_err": ss_err, "resid": resid}


def mauchly_gg(wide):
    """Mauchly's sphericity test and Greenhouse-Geisser epsilon (k >= 3)."""
    Y = wide.values.astype(float)
    n, k = Y.shape
    S = np.cov(Y, rowvar=False)
    # orthonormal contrasts
    C = np.linalg.qr(np.vstack([np.ones(k), np.eye(k)[:-1]]).T)[0][:, 1:]
    M = C.T @ S @ C
    p = k - 1
    eig = np.linalg.eigvalsh(M)
    eps = (eig.sum() ** 2) / (p * (eig ** 2).sum()) if (eig ** 2).sum() > 0 else 1.0
    W = np.linalg.det(M) / ((np.trace(M) / p) ** p) if np.trace(M) > 0 else 1.0
    d = 1 - (2 * p ** 2 + p + 2) / (6 * p * (n - 1))
    chi = -(n - 1) * d * np.log(max(W, 1e-300))
    dfm = p * (p + 1) / 2 - 1
    pm = stats.chi2.sf(chi, dfm)
    return {"W": W, "chi2": chi, "df": dfm, "p": pm, "gg_eps": max(1.0 / p, min(1.0, eps))}


def fmt_p(p):
    return "p < .001" if p < 0.001 else f"p = {p:.3f}".replace("0.", ".")


def analyse(df, conds, outdir, figdir, synthetic=False):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from statsmodels.stats.anova import AnovaRM

    os.makedirs(figdir, exist_ok=True)
    md = []
    title = "Experiment results — SYNTHETIC TEST DATA (not real participants)" if synthetic else "Experiment results"
    md += [f"# {title}", ""]
    n_all = df["pid"].nunique()
    md += [f"Within-subjects design, factor **interaction technique** with {len(conds)} levels "
           f"({', '.join(LABEL.get(c, c) for c in conds)}), **n = {n_all}** participants, "
           f"conditions counterbalanced. One-way repeated-measures ANOVA per measure (statsmodels `AnovaRM`), α = .05.", ""]
    desc_rows, summary = [], []
    colors = ["#173e32", "#a54c35", "#6b8f71"]

    for key, name, unit, hib in MEASURES:
        if key not in df.columns or df[key].isna().all():
            continue
        wide = df.pivot_table(index="pid", columns="condition", values=key)[conds].dropna()
        n = len(wide)
        if n < 2:
            continue
        for c in conds:
            v = wide[c]
            desc_rows.append({"measure": name, "condition": LABEL.get(c, c), "n": n, "mean": v.mean(), "sd": v.std(ddof=1),
                              "median": v.median(), "min": v.min(), "max": v.max()})
        a = rm_anova(wide)
        # cross-check with statsmodels AnovaRM
        long = wide.reset_index().melt(id_vars="pid", var_name="condition", value_name="y")
        try:
            sm = AnovaRM(long, "y", "pid", within=["condition"]).fit().anova_table.iloc[0]
            F_sm, p_sm = float(sm["F Value"]), float(sm["Pr > F"])
        except Exception:
            F_sm, p_sm = a["F"], a["p"]
        # normality of residuals / differences
        if len(conds) == 2:
            diffs = (wide[conds[1]] - wide[conds[0]]).values
            sh = stats.shapiro(diffs) if n >= 3 and np.ptp(diffs) > 0 else None
        else:
            r = a["resid"].ravel()
            sh = stats.shapiro(r) if np.ptp(r) > 0 else None
        normal = sh is None or sh.pvalue > 0.05
        sph = mauchly_gg(wide) if len(conds) >= 3 and n > len(conds) else None
        p_use, df1, df2 = p_sm, a["df1"], a["df2"]
        gg_txt = ""
        if sph:
            if sph["p"] < 0.05:
                e = sph["gg_eps"]
                df1, df2 = a["df1"] * e, a["df2"] * e
                p_use = stats.f.sf(F_sm, df1, df2)
                gg_txt = f" (Greenhouse–Geisser corrected, ε = {e:.2f})"
        # post-hoc
        posthoc = []
        pairs = list(itertools.combinations(conds, 2))
        for c1, c2 in pairs:
            t_res = stats.ttest_rel(wide[c1], wide[c2])
            try:
                w = stats.wilcoxon(wide[c1], wide[c2])
                wp = w.pvalue
            except ValueError:
                wp = np.nan
            d = (wide[c1] - wide[c2])
            dz = d.mean() / d.std(ddof=1) if d.std(ddof=1) > 0 else np.nan
            posthoc.append({"a": c1, "b": c2, "t": t_res.statistic, "p": t_res.pvalue,
                            "p_bonf": min(1.0, t_res.pvalue * len(pairs)), "dz": dz, "wilcoxon_p": wp})
        np_check = ""
        if len(conds) >= 3:
            fr = stats.friedmanchisquare(*[wide[c] for c in conds])
            np_check = f"Friedman χ²({len(conds) - 1}) = {fr.statistic:.2f}, {fmt_p(fr.pvalue)}"
        elif posthoc and not np.isnan(posthoc[0]["wilcoxon_p"]):
            np_check = f"Wilcoxon signed-rank {fmt_p(posthoc[0]['wilcoxon_p'])}"

        # ---- text ----
        means = ", ".join(f"{LABEL.get(c, c)}: M = {wide[c].mean():.2f}, SD = {wide[c].std(ddof=1):.2f}" for c in conds)
        sig = p_use < 0.05
        best = (wide.mean().idxmax() if hib else wide.mean().idxmin())
        dfs = f"{df1:.2f}, {df2:.2f}" if gg_txt else f"{int(df1)}, {int(df2)}"
        sent = (f"A one-way repeated-measures ANOVA showed {'a significant' if sig else 'no significant'} effect of "
                f"interaction technique on {name if name.split()[0].isupper() else name.lower()}, F({dfs}) = {F_sm:.2f}, {fmt_p(p_use)}, "
                f"η²p = {a['eta_p2']:.2f}{gg_txt} ({means}).")
        if sig:
            sent += f" {LABEL.get(best, best)} performed better on this measure."
        if len(conds) >= 3:
            ph = "; ".join(f"{LABEL[x['a']]} vs {LABEL[x['b']]}: t({n - 1}) = {x['t']:.2f}, Bonferroni {fmt_p(x['p_bonf'])}, d_z = {x['dz']:.2f}"
                           for x in posthoc)
            sent += f" Post-hoc paired t-tests (Bonferroni): {ph}."
        else:
            x = posthoc[0]
            sent += (f" Equivalent paired t-test: t({n - 1}) = {x['t']:.2f}, {fmt_p(x['p'])}, Cohen's d_z = {x['dz']:.2f}.")
        md += [f"## {name} ({unit})", "", sent, ""]
        md += [f"- Normality (Shapiro–Wilk on {'paired differences' if len(conds) == 2 else 'residuals'}): "
               + (f"W = {sh.statistic:.3f}, {fmt_p(sh.pvalue)} → {'no evidence against normality' if normal else 'normality violated; see non-parametric check'}"
                  if sh else "not testable (no variance)")]
        if sph:
            md += [f"- Sphericity (Mauchly): W = {sph['W']:.3f}, χ²({sph['df']:.0f}) = {sph['chi2']:.2f}, {fmt_p(sph['p'])}; GG ε = {sph['gg_eps']:.2f}"]
        elif len(conds) == 2:
            md += ["- Sphericity: automatically satisfied with two conditions."]
        if np_check:
            md += [f"- Non-parametric check: {np_check}"]
        md += [f"- statsmodels AnovaRM: F = {F_sm:.3f}, p = {p_sm:.4f}; manual sums of squares: SS_effect = {a['ss_cond']:.2f}, SS_error = {a['ss_err']:.2f}", ""]
        summary.append({"measure": name, "F": F_sm, "df": f"{df1:.2g}, {df2:.2g}", "p": p_use, "eta_p2": a["eta_p2"],
                        "significant": "yes" if sig else "no", "better": LABEL.get(best, best)})

        # ---- figures ----
        fig, ax = plt.subplots(1, 2, figsize=(9, 3.6))
        data = [wide[c].values for c in conds]
        bp = ax[0].boxplot(data, patch_artist=True, widths=0.55)
        for patch, col in zip(bp["boxes"], colors):
            patch.set_facecolor(col); patch.set_alpha(0.35)
        for i, c in enumerate(conds):  # individual participants, joined by lines (within-subjects)
            ax[0].scatter(np.full(n, i + 1) + np.random.uniform(-0.06, 0.06, n), wide[c], color=colors[i], s=18, zorder=3)
        for _, row in wide.iterrows():
            ax[0].plot(range(1, len(conds) + 1), row.values, color="#999", lw=0.6, alpha=0.6)
        ax[0].set_xticks(range(1, len(conds) + 1), [LABEL.get(c, c) for c in conds])
        ax[0].set_title(f"{name} — per participant")
        m = wide.mean().values
        ci = stats.t.ppf(0.975, n - 1) * wide.std(ddof=1).values / np.sqrt(n)
        ax[1].bar([LABEL.get(c, c) for c in conds], m, yerr=ci, capsize=6, color=colors[:len(conds)], alpha=0.85)
        ax[1].set_title(f"Mean ± 95% CI · {fmt_p(p_use)}")
        for a_ in ax:
            a_.set_ylabel(f"{name} ({unit})")
            a_.spines[["top", "right"]].set_visible(False)
        if synthetic:
            fig.suptitle("SYNTHETIC TEST DATA", color="red")
        fig.tight_layout()
        fig.savefig(os.path.join(figdir, f"anova_{key}.png"), dpi=130)
        plt.close(fig)
        md += [f"![{name}](figures/anova_{key}.png)", ""]

    desc = pd.DataFrame(desc_rows)
    summ = pd.DataFrame(summary)
    head = ["## Summary", "", summ.to_markdown(index=False, floatfmt=".3f") if len(summ) else "(no data)", "",
            "## Descriptive statistics", "", desc.to_markdown(index=False, floatfmt=".2f") if len(desc) else "(no data)", ""]
    md[4:4] = head
    md += ["## Limitations", "",
           f"With n = {n_all} participants the study has low statistical power: only large effects can reach significance, "
           "non-significant results do not show that the techniques are equal, and the normality checks themselves have little power. "
           "Effect sizes (η²p, d_z) and the per-participant plots are therefore reported alongside p-values. "
           "Gesture recognition and the emotion/gaze models were trained by us and their own error rates (see phase4_technical.md) "
           "add noise to the gesture condition.", ""]
    path = os.path.join(outdir, "experiment_results.md")
    open(path, "w", encoding="utf-8").write("\n".join(md))
    df.to_csv(os.path.join(outdir, "experiment_measures.csv"), index=False)
    print(f"wrote {path}")
    print(summ.to_string(index=False) if len(summ) else "no measures")
    return summ


# ---------------------------------------------------------------- synthetic test data
def synthetic_db(path, n=5, conds=("touch", "gesture")):
    """Clearly labelled FAKE data, only to test that the pipeline runs end to end."""
    from hub.db import DB
    rng = np.random.default_rng(7)
    db = DB(path)
    for i in range(1, n + 1):
        pid = f"SYN{i:02d}"
        order = list(conds) if i % 2 else list(reversed(conds))
        db.exp_add_participant(pid, order, {"consent": True, "age": "SYNTHETIC"})
        for c in order:
            for k in range(4):
                t0 = 1000.0 * i + k * 100
                tid = db.exp_start_trial(pid, c, f"T{k + 1}", "synthetic", t0)
                base = 18 if c == "touch" else 31
                db.exp_end_trial(tid, t0 + max(5, rng.normal(base, 5)), rng.random() > (0.05 if c == "touch" else 0.2),
                                 int(rng.poisson(0.4 if c == "touch" else 1.6)), int(rng.poisson(0 if c == "touch" else 1.2)),
                                 int(rng.poisson(9 if c == "touch" else 13)), None)
                for _ in range(6):
                    db.exp_emotion(pid, c, tid, t0, rng.choice(["neutral", "happy", "sad", "angry"], p=[.6, .25, .1, .05]), .8)
            sus = {j: int(np.clip(round(rng.normal(4.2 if j % 2 else 1.8, .6) if c == "touch" else rng.normal(3.6 if j % 2 else 2.4, .7)), 1, 5)) for j in range(1, 11)}
            db.exp_questionnaire(pid, c, "sus", sus)
            ues = {f"{s}-S.{j}": int(np.clip(round(rng.normal(3.4 if c == "touch" else 3.9, .6)), 1, 5)) for s in ("FA", "PU", "AE", "RW") for j in (1, 2, 3)}
            db.exp_questionnaire(pid, c, "ues_sf", ues)
            db.exp_questionnaire(pid, c, "satisfaction", {"overall": int(np.clip(round(rng.normal(5.8 if c == "touch" else 5.2, .8)), 1, 7))})
    return path


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--source", default=os.path.join(ROOT, "experiments", "data"),
                    help="folder with exported CSVs, or a SQLite .db file (default: experiments/data)")
    ap.add_argument("--synthetic", action="store_true", help="test the pipeline on SYNTHETIC data (output in reports/_synthetic_test)")
    ap.add_argument("--conditions", default=None, help="e.g. touch,gesture (default: those in the data)")
    a = ap.parse_args()
    if a.synthetic:
        tmp = tempfile.mkdtemp()
        src = synthetic_db(os.path.join(tmp, "synthetic.db"), conds=tuple((a.conditions or "touch,gesture").split(",")))
        outdir = os.path.join(ROOT, "reports", "_synthetic_test")
    else:
        src = a.source
        if os.path.isdir(src) and not os.path.exists(os.path.join(src, "trials.csv")):
            src = os.path.join(ROOT, "data", "restaurant.db")
        outdir = os.path.join(ROOT, "reports")
    t = load(src)
    if not len(t["trials"]):
        sys.exit("No experiment trials found yet. Run the sessions in Experiment mode, then export.")
    df = build_table(t)
    conds = a.conditions.split(",") if a.conditions else [c for c in ("touch", "gesture", "gaze") if c in set(df["condition"])]
    os.makedirs(outdir, exist_ok=True)
    analyse(df, conds, outdir, os.path.join(outdir, "figures"), synthetic=a.synthetic)


if __name__ == "__main__":
    main()
