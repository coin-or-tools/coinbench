"""Performance profiles of several runs in one figure (the style of SYMPHONY's
analysis/profiles.py and the Cbc harness's parity_profiles.py). Three panels:

  left    performance profile over the instances at least one run solves: the fraction solved
          within a factor tau of the fastest (log2 axis; times below 1 s count as 1 s)
  middle  number of instances solved within each wall time (log axis, 1 s to the time limit)
  right   final primal-dual gap over all instances: the fraction with a gap at most g (solved
          runs have gap 0; runs with no solution or no bound count as 100%)

Colours follow the categorical order of a validated palette (blue, orange, aqua, yellow) for
the first four runs; further runs are drawn in gray with different dashes. Every curve is also
labelled at its end, so colour is never the only way to tell them apart.
"""

import os

import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402

from . import analysis  # noqa: E402

COLORS = ['#2a78d6', '#eb6834', '#1baf7a', '#eda100']
GRAY = '#898781'
GRAY_STYLES = ['--', ':', '-.', (0, (5, 1, 1, 1))]
INK, INK2, MUTED, GRID, AXIS, SURF = '#0b0b0b', '#52514e', '#898781', '#e1e0d9', '#c3c2b7', '#fcfcfb'


def style(ax):
    ax.set_facecolor(SURF)
    for side in ('top', 'right'):
        ax.spines[side].set_visible(False)
    for side in ('left', 'bottom'):
        ax.spines[side].set_color(AXIS)
    ax.tick_params(colors=INK2, labelsize=9, length=3, color=AXIS)
    ax.grid(True, color=GRID, linewidth=0.7)
    ax.set_axisbelow(True)


def dodge(targets, gap, lo, hi):
    """Positions as close to targets as possible, at least gap apart, within [lo, hi]."""
    order = sorted(range(len(targets)), key=lambda i: targets[i])
    groups = [[i] for i in order]

    def place(g):
        mid = np.mean([targets[i] for i in g])
        start = min(max(mid - (len(g) - 1) * gap / 2, lo), hi - (len(g) - 1) * gap)
        return [start + k * gap for k in range(len(g))]

    merged = True
    while merged:
        merged = False
        for k in range(len(groups) - 1):
            if place(groups[k])[-1] + gap > place(groups[k + 1])[0] + 1e-12:
                groups[k:k + 2] = [groups[k] + groups[k + 1]]
                merged = True
                break
    pos = [0.0] * len(targets)
    for g in groups:
        for i, y in zip(g, place(g)):
            pos[i] = y
    return pos


def endLabels(ax, ends, gap):
    """Labels just right of the plot at the curves' end values, dodged, with short leaders."""
    lo, hi = ax.get_ylim()
    ys = dodge([e[1] for e in ends], gap, lo + gap / 2, hi - gap / 2)
    for (text, y, color), ly in zip(ends, ys):
        ax.annotate(text, xy=(1.0, y), xycoords=('axes fraction', 'data'),
                    xytext=(1.06, ly), textcoords=('axes fraction', 'data'),
                    va='center', ha='left', fontsize=8.5, color=INK,
                    arrowprops=dict(arrowstyle='-', color=color, lw=1.2, shrinkA=0, shrinkB=1.5))


def timeTicks(tlim):
    ticks = {1: '1 s', 10: '10 s', 60: '1 min', 600: '10 min', 3600: '1 h', 36000: '10 h'}
    return [(t, s) for t, s in ticks.items() if t <= tlim]


def profile(df, out, names=None, legend=None, shorts=None, note=None):
    """Write the three-panel figure for the labels names (default: all, in order) to out.
    legend and shorts map labels to legend and curve-end texts. Returns a summary string."""
    names, T = analysis.tables(df, names, quiet=True)
    legend, shorts = legend or {}, shorts or {}
    tlim = T['tlim']
    series = []
    for i, n in enumerate(names):
        if i < len(COLORS):
            series.append((n, COLORS[i], 1.6, '-', 3))
        else:
            series.append((n, GRAY, 1.3, GRAY_STYLES[(i - len(COLORS)) % len(GRAY_STYLES)], 2))

    solvedT = T['wall'].astype(float).where(T['solved'], np.inf)
    anySolved = T['solved'].any(axis=1)
    tf = solvedT[anySolved].clip(lower=1.0)
    ratio = tf.div(tf.min(axis=1), axis=0)
    nAny, nAll = int(anySolved.sum()), len(T['status'])

    fig, axes = plt.subplots(1, 3, figsize=(15.5, 4.7), facecolor=SURF,
                             gridspec_kw={'wspace': 0.62})
    ax1, ax2, ax3 = axes
    taus = np.logspace(0, 12, 800, base=2)
    # up to just below 100%, so runs with no solution (gap 100%) don't draw a jump at the edge
    gaps = np.linspace(0, 0.999, 1000)
    ends = {1: [], 2: [], 3: []}
    for n, color, lw, ls, z in series:
        kw = dict(color=color, lw=lw, ls=ls, zorder=z, solid_joinstyle='round',
                  solid_capstyle='round')
        r = np.sort(ratio[n].values)
        frac = np.searchsorted(r, taus, side='right') / max(nAny, 1)
        ax1.step(taus, frac, where='post', label=legend.get(n, n), **kw)
        times = np.sort(solvedT[n].values[np.isfinite(solvedT[n].values)])
        xs = np.concatenate([[1.0], np.maximum(times, 1.0), [tlim]])
        ys = np.concatenate([[0], np.arange(1, len(times) + 1), [len(times)]])
        ax2.step(xs, ys, where='post', **kw)
        g = np.sort(T['pdgap'][n].astype(float).fillna(1.0).values)
        gfrac = np.searchsorted(g, gaps, side='right') / max(nAll, 1)
        ax3.step(gaps * 100, gfrac, where='post', **kw)
        short = shorts.get(n, n)
        ends[1].append(('%s  %.2f' % (short, frac[-1]), frac[-1], color))
        ends[2].append(('%s  %d' % (short, len(times)), len(times), color))
        ends[3].append((short, gfrac[-1], color))

    style(ax1)
    ax1.set_xscale('log', base=2)
    ax1.set_xlim(1, 2 ** 12)
    ax1.set_xticks([2 ** k for k in range(0, 13, 2)])
    ax1.set_xticklabels([str(2 ** k) for k in range(0, 13, 2)])
    ax1.set_ylim(0, 1.0)
    ax1.set_xlabel('Within this factor of the fastest run (τ)', color=INK2, fontsize=9.5)
    ax1.set_ylabel('Fraction of the %d instances any run solves' % nAny, color=INK2,
                   fontsize=9.5)
    ax1.set_title('Performance profile', color=INK, fontsize=11, loc='left')
    endLabels(ax1, ends[1], 0.055)

    style(ax2)
    ax2.set_xscale('log')
    ax2.set_xlim(1, max(tlim, 2))
    ticks = timeTicks(tlim)
    ax2.set_xticks([t for t, _ in ticks])
    ax2.set_xticklabels([s for _, s in ticks])
    ax2.minorticks_off()
    ymax = max(10, int(np.ceil((max(e[1] for e in ends[2]) + 3) / 10.0)) * 10)
    ax2.set_ylim(0, ymax)
    ax2.set_xlabel('Wall time (log scale)', color=INK2, fontsize=9.5)
    ax2.set_ylabel('Instances solved (of %d)' % nAll, color=INK2, fontsize=9.5)
    ax2.set_title('Solved within each time', color=INK, fontsize=11, loc='left')
    endLabels(ax2, ends[2], 0.055 * ymax)

    style(ax3)
    ax3.set_xlim(0, 100)
    ax3.set_ylim(0, 1.0)
    ax3.set_xlabel('Final primal-dual gap at most (%)', color=INK2, fontsize=9.5)
    ax3.set_ylabel('Fraction of all %d instances' % nAll, color=INK2, fontsize=9.5)
    ax3.set_title('Final gap (runs with no solution are at 100%)', color=INK, fontsize=11,
                  loc='left')
    endLabels(ax3, ends[3], 0.055)

    handles, labels = ax1.get_legend_handles_labels()
    leg = fig.legend(handles, labels, loc='upper center', ncol=min(len(names), 5),
                     frameon=False, fontsize=9, bbox_to_anchor=(0.5, 1.0), handlelength=1.8,
                     columnspacing=1.4)
    for txt in leg.get_texts():
        txt.set_color(INK)
    note = note or ('Wall time, %g s limit; unsolved, failed and wrong results count as not '
                    'solved.' % tlim)
    fig.text(0.5, 0.005, note, ha='center', va='bottom', fontsize=8, color=MUTED)
    fig.subplots_adjust(left=0.05, right=0.9, top=0.84, bottom=0.17)
    if os.path.dirname(out):
        os.makedirs(os.path.dirname(out), exist_ok=True)
    fig.savefig(out, dpi=200, facecolor=SURF)
    plt.close(fig)
    lines = ['wrote %s: %d instances, %d solved by at least one run' % (out, nAll, nAny)]
    for n, *_ in series:
        lines.append('  %-20s solved %3d, has a solution %3d, gap <= 1%% on %3d'
                     % (n, T['solved'][n].sum(), T['hasSol'][n].sum(),
                        (T['pdgap'][n].astype(float).fillna(1) <= 0.01).sum()))
    return '\n'.join(lines)
