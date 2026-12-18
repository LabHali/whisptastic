#!/usr/bin/env python3
# Copyright (C) 2026 LabHali
# SPDX-License-Identifier: GPL-3.0-or-later
"""Render light and dark benchmark SVG charts (EN and DE) from tools/bench/results.json."""

import json
from pathlib import Path

BENCH_DIR = Path(__file__).resolve().parent
ASSETS_DIR = BENCH_DIR.parents[1] / 'docs' / 'assets'
RESULTS_JSON = BENCH_DIR / 'results.json'

# Rows to display in the compact README chart (6 catalog models + strongest extra candidate).
CHART_IDS = [
    'parakeet-compact',
    'parakeet-precise',
    'whisper-medium',
    'whisper-turbo',
    'whisper-large-v3-q5',
    'whisper-small',
    'whisper-base',
]

THEMES = {
    'dark': {
        'bg': '#111317',
        'border': '#2c313c',
        'track': '#1b1f26',
        'text': '#eef1f6',
        'muted': '#9ea5b3',
        'accent': '#2da4f8',
        'bar': '#313744',
    },
    'light': {
        'bg': '#f8f9fb',
        'border': '#d6dce4',
        'track': '#ebeff4',
        'text': '#141820',
        'muted': '#586170',
        'accent': '#0a66c2',
        'bar': '#c5cdd8',
    },
}

STRINGS = {
    'en': {
        'title': 'FLEURS benchmark (10 min DE + EN, 8-core laptop APU / Vulkan iGPU)',
        'col_speed': 'CPU real-time factor (4 threads, lower is faster)',
        'col_wer': 'Combined WER DE + EN (%, lower is better)',
        'default': 'Default',
        'candidate': 'Candidate',
        'gpu': 'GPU',
        'de': 'DE',
        'en': 'EN',
        'dec': '.',
    },
    'de': {
        'title': 'FLEURS-Vergleich (10 Min. DE + EN, 8-Kern-Laptop-APU / Vulkan-iGPU)',
        'col_speed': 'Echtzeitfaktor CPU (4 Threads, kleiner ist schneller)',
        'col_wer': 'Wortfehlerrate DE + EN (%, kleiner ist besser)',
        'default': 'Standard',
        'candidate': 'Kandidat',
        'gpu': 'GPU',
        'de': 'DE',
        'en': 'EN',
        'dec': ',',
    },
}


def fmt(value, decimals, dec_sep):
    s = f'{value:.{decimals}f}'
    return s.replace('.', dec_sep)


def short_label(entry):
    return entry['name'].replace(' (', ' ').replace(')', '')


def render_svg(models_by_id, lang, theme_name):
    t = THEMES[theme_name]
    s = STRINGS[lang]
    rows = [models_by_id[mid] for mid in CHART_IDS if mid in models_by_id]

    width = 920
    row_h = 46
    top_y = 92
    height = top_y + len(rows) * row_h + 18

    max_rtf = max(r['runs']['cpu']['rtf'] for r in rows)
    max_wer = max(r['runs']['gpu']['wer_combined_pct'] for r in rows)
    rtf_bar_max = 240.0
    wer_bar_max = 175.0

    lines = [
        '<?xml version="1.0" encoding="UTF-8"?>',
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}">',
        f'  <rect width="{width}" height="{height}" rx="16" fill="{t["bg"]}" stroke="{t["border"]}" stroke-width="1"/>',
        f'  <text x="28" y="36" font-family="Cantarell, Noto Sans, sans-serif" font-size="15.5" font-weight="600" fill="{t["text"]}">{s["title"]}</text>',
        f'  <text x="292" y="70" font-family="Cantarell, Noto Sans, sans-serif" font-size="12" font-weight="500" fill="{t["muted"]}">{s["col_speed"]}</text>',
        f'  <text x="644" y="70" font-family="Cantarell, Noto Sans, sans-serif" font-size="12" font-weight="500" fill="{t["muted"]}">{s["col_wer"]}</text>',
        f'  <line x1="28" y1="82" x2="892" y2="82" stroke="{t["border"]}" stroke-width="1"/>',
    ]

    for idx, r in enumerate(rows):
        y = top_y + idx * row_h
        is_def = r['id'] == 'parakeet-compact'
        fill_bar = t['accent'] if is_def else t['bar']
        weight_name = '600' if is_def else '400'
        val_fill = t['text'] if is_def else t['muted']

        cpu_rtf = r['runs']['cpu']['rtf']
        gpu_rtf = r['runs']['gpu']['rtf']
        wer_comb = r['runs']['gpu']['wer_combined_pct']
        wer_de = r['runs']['gpu']['languages']['de']['wer_pct']
        wer_en = r['runs']['gpu']['languages']['en']['wer_pct']

        sub_parts = []
        if is_def:
            sub_parts.append(s['default'])
        elif not r['in_catalog']:
            sub_parts.append(s['candidate'])
        sub_parts.append(f'{s["gpu"]} {fmt(gpu_rtf, 2, s["dec"])}x')
        sub_parts.append(f'{s["de"]} {fmt(wer_de, 1, s["dec"])}% · {s["en"]} {fmt(wer_en, 1, s["dec"])}%')
        subtitle = ' · '.join(sub_parts)

        rtf_w = max(8.0, (cpu_rtf / max_rtf) * rtf_bar_max)
        wer_w = max(8.0, (wer_comb / max_wer) * wer_bar_max)

        lines += [
            '',
            f'  <text x="28" y="{y + 18}" font-family="Cantarell, Noto Sans, sans-serif" font-size="13" font-weight="{weight_name}" fill="{t["text"]}">{short_label(r)}</text>',
            f'  <text x="28" y="{y + 34}" font-family="Cantarell, Noto Sans, sans-serif" font-size="10.8" fill="{t["muted"]}">{subtitle}</text>',
            f'  <rect x="292" y="{y + 10}" width="{int(rtf_bar_max)}" height="14" rx="4" fill="{t["track"]}"/>',
            f'  <rect x="292" y="{y + 10}" width="{rtf_w:.1f}" height="14" rx="4" fill="{fill_bar}"/>',
            f'  <text x="{292 + rtf_w + 8:.1f}" y="{y + 21}" font-family="JetBrains Mono, monospace" font-size="12" font-weight="{weight_name}" fill="{val_fill}">{fmt(cpu_rtf, 2, s["dec"])}x</text>',
            f'  <rect x="644" y="{y + 10}" width="{int(wer_bar_max)}" height="14" rx="4" fill="{t["track"]}"/>',
            f'  <rect x="644" y="{y + 10}" width="{wer_w:.1f}" height="14" rx="4" fill="{fill_bar}"/>',
            f'  <text x="{644 + wer_w + 8:.1f}" y="{y + 21}" font-family="JetBrains Mono, monospace" font-size="12" font-weight="{weight_name}" fill="{val_fill}">{fmt(wer_comb, 1, s["dec"])} %</text>',
        ]

    lines.append('</svg>')
    return '\n'.join(lines) + '\n'


def main():
    data = json.loads(RESULTS_JSON.read_text(encoding='utf-8'))
    models_by_id = {m['id']: m for m in data['models']}
    for lang in ('en', 'de'):
        for theme in ('dark', 'light'):
            out = ASSETS_DIR / f'benchmark-{lang}-{theme}.svg'
            out.write_text(render_svg(models_by_id, lang, theme), encoding='utf-8')
            print(f'Wrote {out}')


if __name__ == '__main__':
    main()
